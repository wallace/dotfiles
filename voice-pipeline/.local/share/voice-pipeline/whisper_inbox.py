#!/usr/bin/env python3
"""Transcribe new audio in the untranscribed/ folder with WhisperX.

Replaces MacWhisper's watch folder on Linux. For every audio file in
$UNTRANSCRIBED_DIR with no transcript anywhere yet, this runs WhisperX
(faster-whisper + pyannote speaker labels) on the GPU and writes <stem>.md
NEXT TO the audio, in the block format MacWhisper used:

    **Speaker 1**
    *00:02*
    text

voice-inbox then moves it into the vault Inbox exactly as before, so nothing
downstream changes.

Speaker count: diarization guesses how many people are talking unless told,
and on a two-person call that guess is what makes it trade voices mid-call.
So nothing is transcribed until its count is known: put the count (2) or a
range (2-4) in a <stem>.speakers file next to the audio (set-speaker-count
writes it, and can play clips to help you count). Until that file
exists the recording waits in untranscribed/. --speakers (for --file runs)
gives the count on the command line instead.

Speaker labels need a Hugging Face token (pyannote models are gated): put it in
$HF_TOKEN or ~/.config/voice-pipeline/hf_token. Without one, transcripts are
written unlabelled and pass 1 of transcript_pipeline.py infers speakers.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

AUDIO_EXTS = {".mp3", ".m4a", ".wav"}
SETTLE_SECS = 60          # skip files modified in the last minute (still syncing)


def log(msg):
    print(f"[whisper-inbox] {msg}", flush=True)


def fmt_ts(secs: float) -> str:
    s = int(secs)
    h, rem = divmod(s, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


MIN_RUN_WORDS = 3   # shorter speaker runs inside a segment are treated as noise
MIN_SWITCH_GAP = 0.15   # seconds of silence a real speaker change sits on


def split_by_word_speaker(seg: dict, min_words: int = MIN_RUN_WORDS,
                          min_gap: float = MIN_SWITCH_GAP):
    """Split one WhisperX segment where its per-word speaker changes.

    Whisper segments are cut on pauses, not on speaker changes, so in quick
    back-and-forth one segment can hold both voices; labelling it with a
    single speaker then puts one person's words in the other's mouth. The
    diarizer also tags each word, so split there. Runs shorter than
    min_words are folded into a neighbour, since a word or two flipping
    speaker is usually diarization noise rather than a real interjection,
    and a switch with less than min_gap seconds of silence before it is
    dropped: people pause, however briefly, when the talker changes, while
    the diarizer's mid-sentence flips sit between words spoken without one
    (tuned on a 54-minute two-person call: real changes 0.18-2.8 s, false
    ones 0.02-0.08 s).
    Returns [(speaker, start_seconds, text), ...].
    """
    words = [w for w in seg.get("words") or [] if (w.get("word") or "").strip()]
    if not words or not any(w.get("speaker") for w in words):
        return [(seg.get("speaker"), seg.get("start", 0), (seg.get("text") or "").strip())]
    runs = []   # [speaker, [words]]
    current = seg.get("speaker")
    for w in words:
        current = w.get("speaker") or current      # unaligned words keep the run going
        if runs and runs[-1][0] == current:
            runs[-1][1].append(w)
        else:
            runs.append([current, [w]])
    # Undo switches with no pause before them: join the two runs under the
    # longer one's speaker, repeating until every remaining switch has a gap.
    def gap(i):   # silence between run i and run i+1, None if unknown
        a, b = runs[i][1][-1], runs[i + 1][1][0]
        return b["start"] - a["end"] if "start" in b and "end" in a else None
    i = 0
    while i < len(runs) - 1:
        g = gap(i)
        if g is not None and g < min_gap:
            keep = runs[i][0] if len(runs[i][1]) >= len(runs[i + 1][1]) else runs[i + 1][0]
            runs[i] = [keep, runs[i][1] + runs[i + 1][1]]
            del runs[i + 1]
            i = max(i - 1, 0)   # the joined run may now match its left neighbour
            if i + 1 < len(runs) and runs[i][0] == runs[i + 1][0]:
                runs[i][1].extend(runs.pop(i + 1)[1])
        else:
            i += 1
    # Too short to split with any confidence: keep the segment's own label.
    if max(len(r[1]) for r in runs) < min_words:
        return [(seg.get("speaker") or runs[0][0], seg.get("start", 0),
                 " ".join(w["word"].strip() for w in words))]
    # Fold the shortest run into its longer neighbour, again and again, until
    # every run is long enough or only one is left. Shortest-first matters:
    # in A A | B | A A it's the lone B word that is noise, not the A pairs.
    while len(runs) > 1:
        short = min(range(len(runs)), key=lambda i: len(runs[i][1]))
        if len(runs[short][1]) >= min_words:
            break
        prev_len = len(runs[short - 1][1]) if short > 0 else -1
        next_len = len(runs[short + 1][1]) if short + 1 < len(runs) else -1
        target = short - 1 if prev_len >= next_len else short + 1
        if target < short:
            runs[target][1].extend(runs[short][1])
        else:
            runs[target][1][:0] = runs[short][1]
        del runs[short]
        # merging can leave neighbours with the same speaker: join them
        i = 0
        while i < len(runs) - 1:
            if runs[i][0] == runs[i + 1][0]:
                runs[i][1].extend(runs.pop(i + 1)[1])
            else:
                i += 1
    out = []
    for spk, ws in runs:
        start = next((w["start"] for w in ws if "start" in w), seg.get("start", 0))
        out.append((spk, start, " ".join(w["word"].strip() for w in ws)))
    return out


def to_blocks(result: dict, split_words: bool = True) -> str:
    """WhisperX JSON -> MacWhisper block markdown. SPEAKER_00.. become
    'Speaker 1'.. in order of first appearance; unlabelled segments get
    'Unknown Speaker', which the pipeline treats as unlabelled. With
    split_words, a segment is split where its per-word speaker changes."""
    names = {}
    out = []
    for seg in result.get("segments", []):
        if not (seg.get("text") or "").strip():
            continue
        pieces = (split_by_word_speaker(seg) if split_words else
                  [(seg.get("speaker"), seg.get("start", 0), seg["text"].strip())])
        for raw, start, text in pieces:
            if not text:
                continue
            if raw:
                names.setdefault(raw, f"Speaker {len(names) + 1}")
                label = names[raw]
            else:
                label = "Unknown Speaker"
            out.append(f"**{label}**\n*{fmt_ts(start)}*\n{text}\n")
    return "\n".join(out)


def parse_speakers(spec):
    """'2' -> (2, 2); '2-4' -> (2, 4); '' or None -> (None, None)."""
    spec = (spec or "").strip()
    if not spec:
        return None, None
    lo, _, hi = spec.partition("-")
    try:
        lo, hi = int(lo), int(hi or lo)
    except ValueError:
        raise ValueError(f"speaker count must be N or N-M, got {spec!r}")
    if not 1 <= lo <= hi:
        raise ValueError(f"speaker count must be N or N-M with 1 <= N <= M, got {spec!r}")
    return lo, hi


def speakers_for(audio: Path, default_spec):
    """Per-recording <stem>.speakers sidecar wins over the default."""
    sidecar = audio.with_suffix(".speakers")
    spec = sidecar.read_text() if sidecar.exists() else default_spec
    return parse_speakers(spec)


def has_count(audio: Path) -> bool:
    return audio.with_suffix(".speakers").exists()


def hf_token():
    if tok := os.environ.get("HF_TOKEN"):
        return tok.strip()
    p = Path.home() / ".config/voice-pipeline/hf_token"
    return p.read_text().strip() if p.exists() else None


def free_gpu(ollama_url):
    """Unload any Ollama models so WhisperX has the whole 12 GB."""
    try:
        with urllib.request.urlopen(f"{ollama_url}/api/ps", timeout=5) as r:
            models = [m["name"] for m in json.load(r).get("models", [])]
        for name in models:
            req = urllib.request.Request(
                f"{ollama_url}/api/generate",
                data=json.dumps({"model": name, "keep_alive": 0}).encode(),
                headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=30).read()
            log(f"unloaded ollama model {name}")
    except Exception as e:   # Ollama down is fine: nothing to unload
        log(f"(ollama not reachable, skipping unload: {e})")


def already_done(stem, untranscribed, inbox):
    candidates = [untranscribed / f"{stem}.md"]
    if inbox:
        candidates += [inbox / f"{stem}.md", inbox.parent / f"{stem}.md",
                       inbox.parent / "Reviewed" / f"{stem}.md"]
    return any(p.exists() for p in candidates)


def pending(untranscribed, inbox):
    now = time.time()
    for p in sorted(untranscribed.iterdir()):
        if (p.is_file() and p.suffix.lower() in AUDIO_EXTS
                and now - p.stat().st_mtime > SETTLE_SECS
                and not already_done(p.stem, untranscribed, inbox)):
            yield p


def has_audio(audio: Path) -> bool:
    """True if ffprobe finds a decodable stream with a duration. A file that
    fails this (e.g. a 334-byte ID3 header from a broken recorder copy) will
    never transcribe, so it is quarantined instead of retried every run."""
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(audio)], capture_output=True, text=True)
    try:
        return probe.returncode == 0 and float(probe.stdout.strip()) > 0
    except ValueError:
        return False


def quarantine(audio: Path):
    dest_dir = audio.parent.parent / "unreadable"
    dest_dir.mkdir(exist_ok=True)
    dest = dest_dir / audio.name
    if dest.exists():
        dest = dest_dir / f"{audio.stem}.{int(time.time())}{audio.suffix}"
    size = audio.stat().st_size
    audio.rename(dest)
    log(f"UNREADABLE {audio.name} ({size} bytes, no decodable audio) -> {dest}")


def transcribe(audio: Path, args, token, out_dir: Path = None) -> bool:
    try:
        lo, hi = speakers_for(audio, args.speakers)
    except ValueError as e:
        log(f"FAILED {audio.name}: {e}")
        return False
    with tempfile.TemporaryDirectory(prefix="whisperx-") as tmp:
        cmd = [args.whisperx, str(audio), "--model", args.model,
               "--compute_type", args.compute_type, "--batch_size", str(args.batch_size),
               "--output_format", "json", "--output_dir", tmp, "--print_progress", "False"]
        if args.language:
            cmd += ["--language", args.language]
        if token:
            cmd += ["--diarize", "--hf_token", token]
            if lo:
                cmd += ["--min_speakers", str(lo), "--max_speakers", str(hi)]
                log(f"{audio.name}: diarizing for {lo if lo == hi else f'{lo}-{hi}'} speakers")
        t0 = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            log(f"FAILED {audio.name} (exit {proc.returncode}):\n{proc.stderr[-2000:]}")
            return False
        js = Path(tmp) / f"{audio.stem}.json"
        if not js.exists():
            log(f"FAILED {audio.name}: no JSON output in {tmp}")
            return False
        md = to_blocks(json.loads(js.read_text()))
        if not md.strip():
            log(f"WARN {audio.name}: empty transcript (silence?) - writing it anyway")
        dest = (out_dir / f"{audio.stem}.md") if out_dir else audio.with_suffix(".md")
        part = dest.with_name(dest.name + ".partial")
        part.write_text(md)
        part.rename(dest)   # atomic: voice-inbox never sees half a file
        # Backdate the mtime so voice-inbox's 1-min settle guard picks it up
        # on this same run instead of waiting for the next timer tick.
        old = time.time() - 120
        os.utime(dest, (old, old))
        log(f"wrote {dest.name} ({md.count('**') // 2} segments, {time.time() - t0:.0f}s)")
        return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--untranscribed", type=Path,
                    default=os.environ.get("UNTRANSCRIBED_DIR"))
    ap.add_argument("--inbox", type=Path, default=os.environ.get("VAULT_INBOX"))
    ap.add_argument("--model", default=os.environ.get("WHISPER_MODEL", "large-v3"))
    ap.add_argument("--language", default=os.environ.get("WHISPER_LANGUAGE", "en"),
                    help="'' to auto-detect")
    ap.add_argument("--compute-type", default="float16")
    ap.add_argument("--batch-size", type=int, default=8)
    ap.add_argument("--whisperx", default=shutil.which("whisperx")
                    or str(Path(sys.executable).with_name("whisperx")))
    ap.add_argument("--ollama-url", default="http://localhost:11434")
    ap.add_argument("--speakers", default="",
                    help="speaker count for a --file run, N or N-M "
                         "(watch-folder runs read each recording's <stem>.speakers)")
    ap.add_argument("--file", type=Path,
                    help="transcribe just this audio file, even if it has a transcript")
    ap.add_argument("--out", type=Path,
                    help="with --file: write <stem>.md here instead of next to the audio")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    try:
        parse_speakers(args.speakers)
    except ValueError as e:
        sys.exit(f"--speakers: {e}")

    if args.file:
        # One-off (re)transcription, e.g. to retry diarization with a known
        # speaker count. Never touches the vault unless --out points there.
        if not args.out and already_done(args.file.stem, args.file.parent, args.inbox):
            sys.exit(f"{args.file.stem} already has a transcript; pass --out DIR "
                     "to write the new one somewhere else")
        if not has_audio(args.file):
            sys.exit(f"{args.file}: no decodable audio")
        token = hf_token()
        if not token:
            log("WARN: no HF token - transcribing WITHOUT speaker labels")
        if args.dry_run:
            log(f"would transcribe {args.file} -> {args.out or args.file.parent}")
            return 0
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
        free_gpu(args.ollama_url)
        return 0 if transcribe(args.file, args, token, args.out) else 1

    if not args.untranscribed or not args.untranscribed.is_dir():
        sys.exit(f"untranscribed dir not found: {args.untranscribed} (set UNTRANSCRIBED_DIR)")
    todo = list(pending(args.untranscribed, args.inbox))
    waiting = [p for p in todo if not has_count(p)]
    todo = [p for p in todo if has_count(p)]
    if waiting:
        log(f"{len(waiting)} waiting for a speaker count (run set-speaker-count): "
            + ", ".join(p.name for p in waiting))
    if args.limit:
        todo = todo[:args.limit]
    if not todo:
        log("nothing to transcribe.")
        return 0
    log(f"{len(todo)} to transcribe: {', '.join(p.name for p in todo)}")
    if args.dry_run:
        return 0
    token = hf_token()
    if not token:
        log("WARN: no HF token - transcribing WITHOUT speaker labels "
            "(see ~/.config/voice-pipeline/hf_token)")
    unreadable = [p for p in todo if not has_audio(p)]
    for p in unreadable:
        quarantine(p)
    todo = [p for p in todo if p not in unreadable]
    if not todo:
        return 0
    free_gpu(args.ollama_url)
    failed = sum(not transcribe(p, args, token) for p in todo)
    log(f"done: {len(todo) - failed} ok, {failed} failed"
        + (f", {len(unreadable)} unreadable" if unreadable else "") + ".")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
