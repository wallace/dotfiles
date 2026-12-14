#!/usr/bin/env python3
"""Assign real names to diarized speakers in a processed transcript trio.

Usage:
  transcript_speakers.py [opts]                      # list transcripts with
                                                     #   unconfirmed speakers
  transcript_speakers.py [opts] STEM                 # interactive
  transcript_speakers.py [opts] STEM 1=Anthony 2=Ray # direct mapping
  transcript_speakers.py [opts] STEM --list          # show speakers + guesses

Given a transcript stem (e.g. 260806_1416), finds the trio (raw, Clean,
Summary) in Transcripts/Reviewed/ or Inbox/, then:
  1. records the Speaker N -> Name mapping in speakers.yaml `files:` (durable;
     also grows the labelled corpus the audio speaker-ID plan bootstraps from)
  2. rewrites "Speaker N" to the name across the trio
  3. adds names to `participants:` and #tags (from people.yaml) in frontmatter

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
    for m in re.finditer(r"\*\*Speaker (\d+)\*\*\n\*([\d:]+)\*\n(.+)", raw_text):
        samples.setdefault(int(m.group(1)), []).append(
            (_secs(m.group(2)), m.group(3).strip()))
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
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.stem is None:
        pending_report(args.transcripts_dir, args.audio_dir)
        return

    trio = find_trio(args.transcripts_dir, args.stem)
    raw_text = trio[""].read_text()
    samples = raw_speakers(raw_text)
    if not samples:
        sys.exit("no '**Speaker N**' labels found in the raw transcript")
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
            text, a1 = add_frontmatter_items(text, "participants", list(mappings.values()))
            text, a2 = add_frontmatter_items(
                text, "tags", [people.get(v) for v in mappings.values()])
            added = a1 + a2
        if not args.dry_run:
            path.write_text(text)
        label = "raw" if sfx == "" else sfx.strip(" -")
        print(f"{'DRY RUN ' if args.dry_run else ''}{label}: "
              f"{total} speaker labels replaced"
              + (f", {added} frontmatter items added" if added else ""))


if __name__ == "__main__":
    main()
