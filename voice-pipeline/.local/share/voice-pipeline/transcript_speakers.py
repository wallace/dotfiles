#!/usr/bin/env python3
"""Assign real names to diarized speakers in a processed transcript trio.

Usage:
  transcript_speakers.py [opts]                      # list transcripts with
                                                     #   unconfirmed speakers
  transcript_speakers.py [opts] STEM                 # interactive
  transcript_speakers.py [opts] STEM 1=Anthony 2=Ray # direct mapping
  transcript_speakers.py [opts] STEM --list          # show speakers + guesses
  transcript_speakers.py [opts] STEM --turns [RANGE]  # review named turns
  transcript_speakers.py [opts] STEM --fix 23:02-25:40=Alice --swap 41:10
                                                     # correct diarization slips

Given a transcript stem (e.g. 260806_1416), finds its notes (raw and Summary,
plus a "- Clean" note if an old one is left) in Transcripts/Reviewed/ or Inbox/,
then:
  1. records the Speaker N -> Name mapping in speakers.yaml `files:` (durable;
     also grows the labelled corpus the audio speaker-ID plan bootstraps from)
  2. rewrites "Speaker N" to the name across the notes
  3. adds names to `participants:` and #tags (from people.yaml) in frontmatter

--fix RANGE=NAME relabels every turn starting in RANGE; --swap RANGE trades
the two speakers' names there (two-person transcripts). RANGE is a turn's start
time (23:02) or an inclusive span (23:02-25:40). Changes are previewed and
confirmed, then applied to the raw transcript, the Summary note's transcript
section (paragraphs are split where the speaker changes) and its "Name:" key
points; prose that may describe a moved turn is listed for a manual look.

Background: name a "speaker" Background (or bg) when it isn't a person in
the conversation (a TV, a video, someone else's call). Its lines stay in the
transcript under that label, but it is never added to participants or tags
and never offered as a new person for people.yaml.

Interactive mode shows each speaker's first utterances plus the Summary's
"Unlabelled-speaker guesses" as defaults. Enter accepts the default, a name
assigns it, "-" skips the speaker, and "p" plays that speaker's utterance
from the archived audio (ffmpeg + afplay/paplay/ffplay; repeat to cycle utterances).
"""
import argparse
import re
import select
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import yaml
except ImportError:  # tolerate a bare python3; people.yaml is simple enough
    yaml = None

SUFFIXES = ["", " - Clean", " - Summary"]
SUBDIRS = ["Reviewed", "Inbox", "."]


BACKGROUND = "Background"
BACKGROUND_ALIASES = {"background", "bg"}


def canonical_reserved(name: str):
    """'bg' / 'background' -> 'Background'; anything else -> None."""
    return BACKGROUND if name.strip().lower() in BACKGROUND_ALIASES else None


def is_person(name: str) -> bool:
    return bool(name) and name != BACKGROUND and not name.startswith("Speaker ")


def find_trio(root: Path, stem: str):
    for sub in SUBDIRS:
        raw = root / sub / f"{stem}.md"
        if raw.exists():
            return {sfx: p for sfx in SUFFIXES
                    if (p := root / sub / f"{stem}{sfx}.md").exists()}
    sys.exit(f"no transcript '{stem}.md' under {root}/{{{','.join(SUBDIRS)}}}")


def load_people(path: Path):
    """(name -> tag, alias -> canonical name). Aliases: name, github, tag."""
    tags, aliases = {}, {}
    if not path.exists():
        return tags, aliases
    text = path.read_text()
    if yaml:
        data = yaml.safe_load(text) or {}
        entries = {name: (info or {}) for name, info in (data.get("people") or {}).items()}
    else:
        entries = {m.group(1): {"github": m.group(2), "tag": m.group(3)}
                   for m in re.finditer(
                       r"^\s{2}(\w[\w .-]*?):\s*\{\s*github:\s*([\w-]+),\s*tag:\s*([\w-]+)",
                       text, re.M)}
    for name, info in entries.items():
        tags[name] = info.get("tag")
        for alias in (name, info.get("github"), info.get("tag")):
            if alias:
                aliases.setdefault(alias.lower(), name)
    return tags, aliases


def _secs(ts: str) -> int:
    parts = [int(p) for p in ts.split(":")]
    out = 0
    for p in parts:
        out = out * 60 + p
    return out


def raw_speakers(raw_text: str):
    """speaker number -> list of (start_seconds, utterance)."""
    samples = {}
    for t in raw_turns(raw_text):
        m = re.fullmatch(r"Speaker (\d+)", t["name"])
        if m:
            samples.setdefault(int(m.group(1)), []).append((t["secs"], t["text"]))
    return samples


def find_audio(audio_dir, stem):
    if not audio_dir:
        return None
    for ext in (".m4a", ".mp3", ".wav"):
        if (p := audio_dir / f"{stem}{ext}").exists():
            return p
    return None


def audio_corrupted(audio: Path) -> bool:
    """True when the file was once decoded as text and re-encoded as UTF-8.

    Every byte that wasn't valid UTF-8 becomes U+FFFD (EF BF BD), which wipes
    out the MP3/AAC frame headers; ffmpeg then fails with "Header missing".
    The original bytes are gone, so this can't be repaired, only detected.
    Real audio essentially never contains that 3-byte run (~1 in 16M offsets),
    so a few dozen in the first 64 KiB is decisive.
    """
    with audio.open("rb") as f:
        return f.read(1 << 16).count(b"\xef\xbf\xbd") >= 32


# First available player wins: afplay (macOS), paplay (PipeWire/Pulse), ffplay.
PLAYERS = [("afplay", []), ("paplay", []),
           ("ffplay", ["-nodisp", "-autoexit", "-loglevel", "quiet"])]


def play_snippet(audio: Path, start: int, duration: int = 10):
    player = next(([c] + args for c, args in PLAYERS if shutil.which(c)), None)
    if not (shutil.which("ffmpeg") and player):
        print("  (ffmpeg + afplay/paplay/ffplay required for playback)")
        return
    with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
        extract = subprocess.run(
            ["ffmpeg", "-loglevel", "error", "-ss", str(max(0, start - 1)),
             "-t", str(duration), "-i", str(audio), "-y", tmp.name],
            capture_output=True, text=True)
        if extract.returncode != 0:
            print(f"  (couldn't extract audio: {extract.stderr.strip()[:120]})")
            return
        proc = subprocess.Popen(player + [tmp.name])
        print("  (Enter stops playback)")
        try:
            while proc.poll() is None:
                ready, _, _ = select.select([sys.stdin], [], [], 0.2)
                if ready:
                    sys.stdin.readline()  # consume the Enter
                    proc.terminate()
                    break
        except KeyboardInterrupt:
            proc.terminate()  # Ctrl-C also stops playback, not the program
        proc.wait()


def summary_guesses(summary_text: str, raw_text: str, samples):
    """speaker number -> guessed name, by locating each guess-table clue in the raw."""
    guesses = {}
    section = re.search(r"## Unlabelled-speaker guesses\n(.*?)(?:\n## |\n---|\Z)",
                        summary_text, re.S)
    if not section:
        return guesses
    for row in re.finditer(r"^\| (.+?) \| (\S[^|#]*?)(?:#\S+)? *\| *(\w+) *\|$",
                           section.group(1), re.M):
        clue, name, confidence = row.group(1).strip(), row.group(2).strip(), row.group(3)
        if name.startswith("Speaker"):
            continue
        needle = clue[:40]
        for n, lines in samples.items():
            if any(needle in text for _, text in lines):
                rank = {"high": 3, "medium": 2, "low": 1}.get(confidence, 0)
                if rank > guesses.get(n, (None, -1))[1]:
                    guesses[n] = (name, rank)
                break
    return {n: name for n, (name, _) in guesses.items()}


def split_duplicate_guesses(guesses):
    """(usable guesses, {name: [speaker numbers]} for names guessed more than once).

    The Summary's guess table often ties several speakers to one name off weak
    clues; offering that name as every speaker's default makes Enter-Enter
    label the whole conversation as one person.
    """
    by_name = {}
    for n, name in guesses.items():
        by_name.setdefault(name, []).append(n)
    dups = {name: sorted(ns) for name, ns in by_name.items() if len(ns) > 1}
    return {n: g for n, g in guesses.items() if g not in dups}, dups


def warn_duplicate_guesses(dups):
    for name, ns in dups.items():
        who = " and ".join(f"Speaker {n}" for n in ns)
        print(f"(the Summary guesses {name} for {who}, so no default is offered "
              f"for them: name them yourself)")
    if dups:
        print()


def parse_cli_mappings(args, known_speakers):
    mappings = {}
    for a in args:
        m = re.fullmatch(r"(?:[Ss]peaker ?)?(\d+)=(.+)", a)
        if not m:
            sys.exit(f"bad mapping '{a}' (expected N=Name)")
        n = int(m.group(1))
        if n not in known_speakers:
            sys.exit(f"Speaker {n} does not appear in the raw transcript "
                     f"(has: {sorted(known_speakers)})")
        mappings[n] = m.group(2).strip()
    return mappings


def prompt_mappings(samples, guesses, audio):
    mappings = {}
    if audio and audio_corrupted(audio):
        print(f"(audio file is corrupted, so playback is off: {audio.name} was "
              "saved as text and its audio frames are unrecoverable)\n")
        audio = None
    hints = "Enter = accept guess, '-' = skip" + (", 'p' = play audio" if audio else "")
    print(f"Assign names ({hints}):\n")
    for n in sorted(samples):
        for secs, text in samples[n][:2]:
            print(f"    Speaker {n} [{secs // 60:02d}:{secs % 60:02d}]: {text[:110]}")
        default = guesses.get(n)
        cursor = 0  # cycles through this speaker's utterances on repeated 'p'
        while True:
            answer = input(f"  Speaker {n} = [{default or 'skip'}]: ").strip()
            if answer.lower() == "p":
                if not audio:
                    print("  (no archived audio for this transcript)")
                    continue
                secs, text = samples[n][cursor % len(samples[n])]
                cursor += 1
                print(f"  ▶ {secs // 60:02d}:{secs % 60:02d} \"{text[:80]}\"")
                play_snippet(audio, secs)
                continue
            break
        print()
        if answer == "-" or (not answer and not default):
            continue
        mappings[n] = answer or default
    return mappings


def maybe_add_person(path: Path, name: str, dry_run: bool):
    """Offer to add an unknown speaker to people.yaml. Returns their tag or None."""
    if not sys.stdin.isatty() or not path.exists():
        return None
    github = input(
        f"  '{name}' is new — GitHub handle to add to people.yaml [Enter=don't add]: "
    ).strip()
    if not github:
        return None
    tag = input(f"  Obsidian tag for #-references [{github}]: ").strip() or github
    text = path.read_text()
    line = f"  {name}: {{github: {github}, tag: {tag}}}\n"
    if re.search(r"^people:", text, re.M):
        text = re.sub(r"^people:\n", f"people:\n{line}", text, count=1, flags=re.M)
    else:
        text = text.rstrip("\n") + f"\npeople:\n{line}"
    if not dry_run:
        path.write_text(text)
    print(f"  added: {line.strip()}")
    return tag


def update_speakers_yaml(path: Path, stem: str, mappings, dry_run):
    """Insert/merge a files: entry without disturbing comments elsewhere."""
    text = path.read_text()
    block_re = re.compile(rf'^  "?{re.escape(stem)}"?:\n((?:    .*\n)*)', re.M)
    existing = {}
    if (m := block_re.search(text)):
        existing = dict(re.findall(r"^    (Speaker \d+): (.+)$", m.group(1), re.M))
    existing.update({f"Speaker {n}": name for n, name in mappings.items()})
    entry = f'  "{stem}":\n' + "".join(
        f"    {spk}: {name}\n"
        for spk, name in sorted(existing.items(), key=lambda kv: int(kv[0].split()[1])))
    if m:
        text = block_re.sub(entry, text, count=1)
    elif re.search(r"^files:", text, re.M):
        # "files:" may be written as an empty flow mapping ("files: {}"); a
        # pattern that only matched a bare "files:\n" silently saved nothing.
        text, n = re.subn(r"^files:[ \t]*(?:\{\s*\})?[ \t]*\n", f"files:\n{entry}",
                          text, count=1, flags=re.M)
        if not n:
            sys.exit(f"{path}: can't add to its 'files:' key (not a block mapping); "
                     f"add this entry by hand:\n{entry}")
    else:
        text += f"\nfiles:\n{entry}"
    if entry not in text:
        sys.exit(f"{path}: failed to record the mapping; add this entry by hand:\n{entry}")
    if not dry_run:
        path.write_text(text)
    return entry


def add_frontmatter_items(text: str, key: str, values):
    """Append '- value' items under a frontmatter list key, skipping duplicates."""
    fm = re.match(r"\A---\n(.*?\n)---\n", text, re.S)
    if not fm or not values:
        return text, 0
    body, added = fm.group(1), 0
    # Obsidian writes an empty or short list inline ("participants: []",
    # "tags: [a, b]"). Turn that into the block form the code below edits.
    flow = re.search(rf"^{key}:[ \t]*\[(.*)\][ \t]*\n", body, re.M)
    if flow:
        items = [v.strip() for v in flow.group(1).split(",") if v.strip()]
        block = f"{key}:\n" + "".join(f"  - {v}\n" for v in items)
        body = body[:flow.start()] + block + body[flow.end():]
    # Items may be indented ("  - x", as the pipeline writes them) or not;
    # match either and reuse the list's own indent, or the YAML breaks.
    key_m = re.search(rf"^{key}:[ \t]*\n((?:[ \t]*- .*\n)*)", body, re.M)
    if not key_m:
        return text, 0
    items = re.findall(r"^([ \t]*)- (.+)$", key_m.group(1), re.M)
    indent = items[0][0] if items else "  "
    present = {v.strip().strip("'\"") for _, v in items}
    new = [v for v in dict.fromkeys(values) if v and v not in present]
    if new:
        insert_at = key_m.end(1)
        body = body[:insert_at] + "".join(f"{indent}- {v}\n" for v in new) + body[insert_at:]
        added = len(new)
    return text[:fm.end()].replace(fm.group(1), body) + text[fm.end():], added


def pending_report(root: Path, audio_dir):
    rows = []
    for sub in ("Inbox", "Reviewed"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md")):
            if p.name == "README.md" or p.name.endswith((" - Clean.md", " - Summary.md")):
                continue
            text = p.read_text(errors="replace")
            samples = raw_speakers(text)
            if not samples:
                continue
            summary = d / f"{p.stem} - Summary.md"
            guesses, _ = split_duplicate_guesses(
                summary_guesses(summary.read_text(), text, samples)
                if summary.exists() else {})
            audio = find_audio(audio_dir, p.stem)
            status = ("no audio" if not audio else
                      "audio ✗ corrupt" if audio_corrupted(audio) else "audio ✓")
            rows.append((sub, p.stem, len(samples), len(guesses), status))
    if not rows:
        print("no transcripts with unconfirmed speakers 🎉")
        return
    rows.sort(key=lambda r: (r[0] != "Inbox", r[1]), reverse=False)
    for sub, stem, n, g, status in rows:
        print(f"{sub + '/' + stem:<42} {n:>2} unnamed  {g:>2} guessed  {status}")
    print(f"\n{len(rows)} transcripts pending — "
          f"run: transcript-speakers <stem>")


# --------------------------------------------------------------------------- #
# --fix / --swap: correct turns that diarization gave to the wrong person
# --------------------------------------------------------------------------- #
# Raw layouts: the current one ("**Name**" / "*ts*" / text, one per line) and
# an older export ("**Name**: text" then "*ts*" on the next line).
RAW_TURN_RE = re.compile(r"^\*\*(?P<name>[^*\n]+)\*\*\n\*(?P<ts>\d+(?::\d+)+)\*\n(?P<text>[^\n]*)",
                         re.M)
RAW_TURN_OLD_RE = re.compile(r"^\*\*(?P<name>[^*\n]+)\*\*: (?P<text>[^\n]*)\n\*(?P<ts>\d+(?::\d+)+)\*",
                             re.M)
CLEAN_PARA_RE = re.compile(
    r"^\*\*(?P<label>[^*\n]+?):\*\* "
    r"(?:(?P<link>\[(?P<ts>\d+(?::\d+)+)\]\((?P<href>[^)#]*)#t=\d+\)|`(?P<code_ts>\d+(?::\d+)+)`) )?"
    r"(?P<text>.*)$", re.M)
UNKNOWN = "Unknown Speaker"


def fmt_secs(secs: int) -> str:
    h, rem = divmod(secs, 3600)
    m, s_ = divmod(rem, 60)
    return f"{h}:{m:02d}:{s_:02d}" if h else f"{m:02d}:{s_:02d}"


def raw_turns(raw_text: str):
    found = list(RAW_TURN_RE.finditer(raw_text)) or list(RAW_TURN_OLD_RE.finditer(raw_text))
    return [{"name": m.group("name").strip(), "ts": m.group("ts"), "secs": _secs(m.group("ts")),
             "text": m.group("text").strip(), "span": m.span("name")}
            for m in found]


def parse_range(spec: str):
    """'23:02' -> (1382, 1382); '23:02-25:40' -> (1382, 1540)."""
    lo, sep, hi = spec.strip().partition("-")
    try:
        lo_s = _secs(lo.strip())
        hi_s = _secs(hi.strip()) if sep else lo_s
    except ValueError:
        sys.exit(f"bad time range {spec!r}: use MM:SS or MM:SS-MM:SS")
    if hi_s < lo_s:
        sys.exit(f"bad time range {spec!r}: end is before start")
    return lo_s, hi_s


def plan_fixes(turns, fixes, swaps, aliases):
    """new name per turn index, after applying --fix and --swap in order."""
    new = [t["name"] for t in turns]
    named = list(dict.fromkeys(t["name"] for t in turns
                               if t["name"] != UNKNOWN and is_person(t["name"])))
    ops = [("fix", f) for f in fixes] + [("swap", s_) for s_ in swaps]
    for kind, spec in ops:
        if kind == "fix":
            rng, eq, name = spec.partition("=")
            if not eq or not name.strip():
                sys.exit(f"--fix needs RANGE=NAME, got {spec!r}")
            name = canonical_reserved(name) or aliases.get(name.strip().lower(), name.strip())
            lo, hi = parse_range(rng)
        else:
            if len(named) != 2:
                sys.exit(f"--swap needs exactly two named speakers; this transcript has "
                         f"{len(named)} ({', '.join(named) or 'none'}). Use --fix instead.")
            lo, hi = parse_range(spec)
        hit = [i for i, t in enumerate(turns) if lo <= t["secs"] <= hi]
        if not hit:
            sys.exit(f"no turn starts in {fmt_secs(lo)}"
                     + (f"-{fmt_secs(hi)}" if hi != lo else "")
                     + " (see --turns for the exact start times)")
        for i in hit:
            if kind == "fix":
                new[i] = name
            elif new[i] in named:
                new[i] = named[1 - named.index(new[i])]
    return new


def align_clean(clean_text: str, turns):
    """Map each Clean transcript paragraph to the raw turns it is made of.

    The Clean note joins consecutive raw turns (and drops noise turns), so each
    paragraph's text is matched turn by turn, in order, at the current offset.
    Returns [(match, [(turn_index, start, end), ...])] or None if it doesn't line up.
    """
    section = clean_text.find("\n## Transcript\n")
    if section < 0:
        return None
    paras, ri = [], 0
    for m in CLEAN_PARA_RE.finditer(clean_text, section):
        text, pos, pieces = m.group("text"), 0, []
        while True:
            while pos < len(text) and text[pos].isspace():
                pos += 1
            if pos >= len(text):
                break
            for k in range(ri, min(ri + 8, len(turns))):   # skip dropped noise turns
                t = turns[k]["text"]
                if t and text.startswith(t, pos):
                    pieces.append((k, pos, pos + len(t)))
                    ri, pos = k + 1, pos + len(t)
                    break
            else:
                return None
        paras.append((m, pieces))
    return paras


def name_of(label):
    """'Alice #alice (inferred)' -> 'Alice'."""
    return re.sub(r"\s+(#\S+|\(inferred\))", "", label).strip()


INLINE_MARKER_RE = re.compile(r"\*\*([^*\n:]+?)\*\*")


def align_clean_inline(clean_text: str, turns):
    """Older Clean layout: '**Unlabeled:** [ts](..) **Name** text **Name** text'.

    Turns are matched in order across the whole transcript section; each
    turn's speaker is the last inline **Name** marker seen before its text
    (a chunk often ends with the marker for the turn that opens the next
    chunk). Returns {turn_index: (start, end) of that marker's name} or None.
    """
    section = clean_text.find("\n## Transcript\n")
    if section < 0:
        return None
    markers, ri, found_marker = {}, 0, False
    last = None
    for m in CLEAN_PARA_RE.finditer(clean_text, section):
        base, text, pos = m.start("text"), m.group("text"), 0
        while True:
            while pos < len(text) and text[pos].isspace():
                pos += 1
            if pos >= len(text):
                break
            mk = INLINE_MARKER_RE.match(text, pos)
            if mk:
                last, found_marker = (base + mk.start(1), base + mk.end(1)), True
                pos = mk.end()
                continue
            for k in range(ri, min(ri + 8, len(turns))):   # skip dropped noise turns
                t = turns[k]["text"]
                if t and text.startswith(t, pos):
                    if last is not None:
                        markers[k] = last
                    last = None
                    ri, pos = k + 1, pos + len(t)
                    break
            else:
                return None
    return markers if found_marker else None


def fix_clean_inline(clean_text, turns, new):
    markers = align_clean_inline(clean_text, turns)
    if markers is None:
        return None
    changed = [i for i, t in enumerate(turns) if new[i] != t["name"]]
    if any(i not in markers for i in changed):
        return None                      # a moved turn has no marker to change
    out = clean_text
    for i in sorted(changed, key=lambda i: markers[i][0], reverse=True):
        a, b = markers[i]
        out = out[:a] + new[i] + out[b:]
    return out


def label_for(name, people):
    tag = people.get(name) if is_person(name) else None
    return f"{name} #{tag}" if tag else name


def fix_clean(clean_text, turns, new, people):
    """Rewrite the Clean transcript section for the relabelled turns.

    Paragraphs holding a changed turn are split where the speaker changes, and
    a piece that now sits next to a paragraph with the same label is merged
    into it (as the pipeline would have), so a fix followed by its reverse
    gives back the original note. Untouched paragraphs are copied verbatim.
    """
    aligned = align_clean(clean_text, turns)
    if aligned is None:
        # Not the per-turn paragraph layout: try the older inline-marker one.
        return fix_clean_inline(clean_text, turns, new)
    if not aligned:
        return clean_text
    changed = {i for i, t in enumerate(turns) if new[i] != t["name"]}
    # Follow the note's own style: only add #tags if its labels already carry them.
    tagged = any("#" in m.group("label") for m, _ in aligned)
    style = people if tagged else {}
    blocks = []   # dict(label, link, text, touched, line, gap)
    prev_end = aligned[0][0].start()
    for m, pieces in aligned:
        gap = clean_text[prev_end:m.start()]
        prev_end = m.end()
        if not any(k in changed for k, _, _ in pieces):
            blocks.append({"label": m.group("label"), "link": (f"{m.group('link')} " if m.group("link") else
                                    f"`{m.group('code_ts')}` " if m.group("code_ts") else ""),
                           "text": m.group("text"), "touched": False, "line": m.group(0), "gap": gap})
            continue
        text, href = m.group("text"), m.group("href")
        groups = []   # [key, first turn index, start, end]
        for k, a, b in pieces:
            key = new[k] if k in changed else None     # None = keep this paragraph's label
            if groups and groups[-1][0] == key:
                groups[-1][3] = b
            else:
                groups.append([key, k, a, b])
        for gi, (key, k, a, b) in enumerate(groups):
            t = turns[k]
            link = (f"[{t['ts']}]({href}#t={t['secs']}) " if href is not None else
                    f"`{t['ts']}` " if m.group("code_ts") else "")
            blocks.append({"label": m.group("label") if key is None else label_for(key, style),
                           "link": link, "text": text[a:b], "touched": True, "line": None,
                           "gap": gap if gi == 0 else "\n\n"})
    merged = []
    for b in blocks:
        prev = merged[-1] if merged else None
        if (prev and name_of(prev["label"]) == name_of(b["label"])
                and (prev["touched"] or b["touched"])
                and not b["gap"].strip()):
            prev["text"] += " " + b["text"]
            prev["touched"], prev["line"] = True, None
        else:
            merged.append(dict(b))
    body = "".join(b["gap"] + (b["line"] if b["line"] is not None
                               else f"**{b['label']}:** {b['link']}{b['text']}")
                   for b in merged)
    first, last = aligned[0][0].start(), aligned[-1][0].end()
    return clean_text[:first] + body + clean_text[last:]


def fix_summary(summary_text, turns, new):
    """Relabel 'Name:' key-point lines at a moved turn; list prose lines to check."""
    moved = {t["secs"]: (t["name"], new[i]) for i, t in enumerate(turns) if new[i] != t["name"]}
    review = []

    def sub(m):
        secs = int(m.group("secs"))
        if secs not in moved:
            return m.group(0)
        old, new_name = moved[secs]
        rest = m.group("rest")
        if rest.startswith(f"{old}: "):
            return m.group("lead") + new_name + rest[len(old):]
        review.append(m.group(0).strip()[:140])
        return m.group(0)

    text = re.sub(r"^(?P<lead>- \[[\d:]+\]\([^)]*#t=(?P<secs>\d+)\) )(?P<rest>.*)$",
                  sub, summary_text, flags=re.M)
    return text, review


def show_turns(turns, spec):
    lo, hi = parse_range(spec) if spec else (0, float("inf"))
    for t in turns:
        if lo <= t["secs"] <= hi:
            print(f"[{t['ts']:>7}] {t['name']}: {t['text'][:100]}")


def run_fixes(args, trio, people, aliases):
    raw_path = trio[""]
    raw_text = raw_path.read_text()
    turns = raw_turns(raw_text)
    if not turns:
        sys.exit("this transcript has no speaker labels (a single-voice memo, or an "
                 "older export without them), so there's nothing to relabel")
    new = plan_fixes(turns, args.fix or [], args.swap or [], aliases)
    changed = [i for i, t in enumerate(turns) if new[i] != t["name"]]
    if not changed:
        sys.exit("nothing to change: those turns already have those names")
    for i in changed:
        t = turns[i]
        print(f"[{t['ts']:>7}] {t['name']} -> {new[i]}: {t['text'][:80]}")
    print(f"\n{len(changed)} turn(s) to relabel.")

    # Compute every new text before writing any, so a mismatch writes nothing.
    out = {}
    text = raw_text
    for i in reversed(changed):
        a, b = turns[i]["span"]
        text = text[:a] + new[i] + text[b:]
    out[""] = text
    new_names = list(dict.fromkeys(new[i] for i in changed if new[i] != UNKNOWN and is_person(new[i])))
    review = []
    # The Summary note carries the transcript (older notes kept it in a
    # separate "- Clean" note, handled the same way if one is still around).
    for sfx in (" - Clean", " - Summary"):
        if sfx not in trio:
            continue
        note = trio[sfx].read_text()
        if "\n## Transcript\n" in note:
            note = fix_clean(note, turns, new, people)
            if note is None:
                sys.exit(f"the transcript in {trio[sfx].name} doesn't line up with the "
                         "raw turns (edited by hand?), so nothing was changed")
        note, note_review = fix_summary(note, turns, new)
        review += [l for l in note_review if l not in review]
        note, _ = add_frontmatter_items(note, "participants", new_names)
        out[sfx] = note

    if args.dry_run:
        print("DRY RUN: nothing written")
        return
    if not args.yes:
        if not sys.stdin.isatty():
            sys.exit("not a terminal: pass --yes to apply")
        if input("Apply? [y/N] ").strip().lower() not in ("y", "yes"):
            sys.exit("nothing changed")
    for sfx, text in out.items():
        trio[sfx].write_text(text)
        print(f"wrote {trio[sfx].name}")
    if review:
        print("\nSummary lines at moved turns that aren't 'Name:' lines; check them by hand:")
        for line in review:
            print(f"  {line}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("stem", nargs="?", default=None,
                    help="transcript stem; omit to list all pending transcripts")
    ap.add_argument("mappings", nargs="*", help="N=Name pairs; omit for interactive")
    ap.add_argument("--speakers", type=Path, required=True)
    ap.add_argument("--people", type=Path, required=True)
    ap.add_argument("--transcripts-dir", type=Path, required=True)
    ap.add_argument("--audio-dir", type=Path, default=None,
                    help="archived audio folder; enables 'p' playback in interactive mode")
    ap.add_argument("--list", action="store_true", help="show speakers and exit")
    ap.add_argument("--turns", nargs="?", const="", metavar="RANGE",
                    help="list named turns (optionally only those starting in RANGE)")
    ap.add_argument("--fix", action="append", metavar="RANGE=NAME",
                    help="relabel turns starting in RANGE (MM:SS or MM:SS-MM:SS); repeatable")
    ap.add_argument("--swap", action="append", metavar="RANGE",
                    help="swap the two speakers' names in RANGE; repeatable")
    ap.add_argument("--yes", action="store_true", help="apply --fix/--swap without asking")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.stem is None:
        pending_report(args.transcripts_dir, args.audio_dir)
        return

    trio = find_trio(args.transcripts_dir, args.stem)
    raw_text = trio[""].read_text()
    if args.turns is not None:
        show_turns(raw_turns(raw_text), args.turns)
        return
    if args.fix or args.swap:
        people, aliases = load_people(args.people)
        run_fixes(args, trio, people, aliases)
        return
    samples = raw_speakers(raw_text)
    if not samples:
        sys.exit("every speaker already has a name. To correct turns diarization gave "
                 "to the wrong person:\n"
                 f"  transcript-speakers {args.stem} --turns [MM:SS-MM:SS]   # review\n"
                 f"  transcript-speakers {args.stem} --fix MM:SS-MM:SS=Name  # or --swap MM:SS-MM:SS")
    summary_text = trio[" - Summary"].read_text() if " - Summary" in trio else ""
    guesses, dups = split_duplicate_guesses(
        summary_guesses(summary_text, raw_text, samples))
    warn_duplicate_guesses(dups)

    if args.list:
        for n in sorted(samples):
            shared = next((name for name, ns in dups.items() if n in ns), None)
            g = (f"  (guess: {guesses[n]})" if n in guesses else
                 f"  (guess: {shared}? shared with another speaker)" if shared else "")
            print(f"Speaker {n}{g}")
            for secs, text in samples[n][:2]:
                print(f"    [{secs // 60:02d}:{secs % 60:02d}] {text[:110]}")
        return

    audio = find_audio(args.audio_dir, args.stem)
    mappings = (parse_cli_mappings(args.mappings, samples) if args.mappings
                else prompt_mappings(samples, guesses, audio))
    if not mappings:
        sys.exit("nothing to do")

    people, aliases = load_people(args.people)
    for n, name in mappings.items():
        if (reserved := canonical_reserved(name)):
            mappings[n] = reserved               # not a person: no people.yaml entry
            continue
        canonical = aliases.get(name.lower())
        if canonical and canonical != name:
            print(f"'{name}' -> {canonical} (people.yaml)")
            mappings[n] = canonical
        elif not canonical:
            tag = maybe_add_person(args.people, name, args.dry_run)
            if tag:
                people[name] = tag
            else:
                print(f"note: '{name}' not in people.yaml — applied without a #tag")

    entry = update_speakers_yaml(args.speakers, args.stem, mappings, args.dry_run)
    print(f"speakers.yaml files entry:\n{entry.rstrip()}")

    for sfx, path in trio.items():
        text = path.read_text()
        total = 0
        for n, name in mappings.items():
            pattern = (rf"\*\*Speaker {n}\*\*" if sfx == "" else rf"\bSpeaker {n}\b")
            replacement = f"**{name}**" if sfx == "" else name
            text, count = re.subn(pattern, replacement, text)
            total += count
        added = 0
        if sfx in (" - Clean", " - Summary"):
            persons = [v for v in mappings.values() if is_person(v)]
            text, a1 = add_frontmatter_items(text, "participants", persons)
            text, a2 = add_frontmatter_items(text, "tags", [people.get(v) for v in persons])
            added = a1 + a2
        if not args.dry_run:
            path.write_text(text)
        label = "raw" if sfx == "" else sfx.strip(" -")
        print(f"{'DRY RUN ' if args.dry_run else ''}{label}: "
              f"{total} speaker labels replaced"
              + (f", {added} frontmatter items added" if added else ""))


if __name__ == "__main__":
    main()
