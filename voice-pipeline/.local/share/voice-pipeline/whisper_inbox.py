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


def to_blocks(result: dict) -> str:
    """WhisperX JSON -> MacWhisper block markdown. SPEAKER_00.. become
    'Speaker 1'.. in order of first appearance; unlabelled segments get
    'Unknown Speaker', which the pipeline treats as unlabelled."""
    names = {}
    out = []
    for seg in result.get("segments", []):
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        raw = seg.get("speaker")
        if raw:
            names.setdefault(raw, f"Speaker {len(names) + 1}")
            label = names[raw]
        else:
            label = "Unknown Speaker"
        out.append(f"**{label}**\n*{fmt_ts(seg.get('start', 0))}*\n{text}\n")
    return "\n".join(out)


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


def transcribe(audio: Path, args, token) -> bool:
    with tempfile.TemporaryDirectory(prefix="whisperx-") as tmp:
        cmd = [args.whisperx, str(audio), "--model", args.model,
               "--compute_type", args.compute_type, "--batch_size", str(args.batch_size),
               "--output_format", "json", "--output_dir", tmp, "--print_progress", "False"]
        if args.language:
            cmd += ["--language", args.language]
        if token:
            cmd += ["--diarize", "--hf_token", token]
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
        dest = audio.with_suffix(".md")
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
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    if not args.untranscribed or not args.untranscribed.is_dir():
        sys.exit(f"untranscribed dir not found: {args.untranscribed} (set UNTRANSCRIBED_DIR)")
    todo = list(pending(args.untranscribed, args.inbox))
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
