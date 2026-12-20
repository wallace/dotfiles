#!/usr/bin/env python3
"""Send a transcribed recording back through the pipeline from scratch.

For recordings transcribed before speaker counts and word-level splitting,
or whose diarization went badly. For each STEM this:

  1. moves its notes (raw, Summary, any old Clean) out of the vault into a backup
     folder ($XDG_STATE_HOME/voice-pipeline/retranscribe-backup/), not deleting them;
  2. removes its speakers.yaml files: entry (re-diarization renumbers the
     speakers, so old "Speaker 2: Alice" mappings would mislabel the new
     transcript), keeping a copy in the backup;
  3. moves its audio from the vault archive back into untranscribed/.

The notes go first: voice-inbox puts audio back in the archive whenever a
transcript for it exists. The pipeline lock is held throughout so a run
can't start halfway. The recording then waits for a speaker count like any
new one (set-speaker-count, or --speakers N here), and the pipeline
transcribes, summarizes and archives it again.

  retranscribe STEM [STEM ...]            # asks before changing anything
  retranscribe STEM --speakers 2 --yes    # set the count too; don't ask
  retranscribe --restore STEM             # undo, if it hasn't been re-run yet
  retranscribe --list-backups
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from transcript_speakers import audio_corrupted          # noqa: E402
from whisper_inbox import has_audio, parse_speakers      # noqa: E402

SUFFIXES = ["", " - Clean", " - Summary"]
AUDIO_EXTS = (".mp3", ".m4a", ".wav")


def env_path(name, required=True):
    v = os.environ.get(name)
    if not v and required:
        sys.exit(f"{name} is not set (it comes from ~/.config/voice-pipeline/env)")
    return Path(os.path.expanduser(v)) if v else None


def backup_root() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(state) / "voice-pipeline" / "retranscribe-backup"


def find_notes(transcripts: Path, stem: str):
    for sub in ("Inbox", "Reviewed", "."):
        d = transcripts / sub
        if (d / f"{stem}.md").exists():
            return d, [d / f"{stem}{sfx}.md" for sfx in SUFFIXES if (d / f"{stem}{sfx}.md").exists()]
    return None, []


def find_audio(archive: Path, stem: str):
    return next((archive / f"{stem}{ext}" for ext in AUDIO_EXTS
                 if (archive / f"{stem}{ext}").exists()), None)


def entry_re(stem):
    return re.compile(rf'^  "?{re.escape(stem)}"?:\n(?:    .*\n)*', re.M)


def take_speakers_entry(path: Path, stem: str, dry_run: bool):
    """Remove the stem's files: entry; return the removed text ('' if none)."""
    if not path.exists():
        return ""
    text = path.read_text()
    m = entry_re(stem).search(text)
    if not m:
        return ""
    new = text[:m.start()] + text[m.end():]
    # An emptied block mapping must still parse: "files:" alone means null.
    new = re.sub(r"^files:\n(?![ \t])", "files: {}\n", new, flags=re.M)
    if not dry_run:
        path.write_text(new)
    return m.group(0)


def put_speakers_entry(path: Path, entry: str):
    if not entry or not path.exists():
        return
    text = path.read_text()
    stem = re.match(r'^  "?([^":]+)"?:', entry).group(1)
    if entry_re(stem).search(text):
        return                                   # already there: leave it
    if re.search(r"^files:[ \t]*\{\s*\}[ \t]*$", text, re.M):
        text = re.sub(r"^files:[ \t]*\{\s*\}[ \t]*\n", f"files:\n{entry}", text, count=1, flags=re.M)
    elif re.search(r"^files:[ \t]*\n", text, re.M):
        text = re.sub(r"^files:[ \t]*\n", f"files:\n{entry}", text, count=1, flags=re.M)
    else:
        text += f"\nfiles:\n{entry}"
    path.write_text(text)


class PipelineLock:
    """Hold voice-pipeline-run's lock so no run starts while files move."""
    def __init__(self, wait=900):
        self.path = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / "voice-pipeline.lock"
        self.wait = wait

    def __enter__(self):
        self.f = open(self.path, "w")
        deadline = time.time() + self.wait
        while True:
            try:
                fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self
            except BlockingIOError:
                if time.time() > deadline:
                    sys.exit("a pipeline run has held the lock for 15 minutes; try again later")
                if not getattr(self, "said", False):
                    print("waiting for the running pipeline pass to finish...")
                    self.said = True
                time.sleep(5)

    def __exit__(self, *exc):
        fcntl.flock(self.f, fcntl.LOCK_UN)
        self.f.close()


def plan(stem, dirs):
    """Check one stem; return its plan dict or exit with the reason."""
    if any((dirs["untranscribed"] / f"{stem}{e}").exists() for e in AUDIO_EXTS):
        sys.exit(f"{stem}: already queued in untranscribed/ (retranscribe --restore {stem} undoes it)")
    notes_dir, notes = find_notes(dirs["transcripts"], stem)
    if not notes:
        sys.exit(f"{stem}: no transcript in {dirs['transcripts']}/{{Inbox,Reviewed}}")
    audio = find_audio(dirs["archive"], stem)
    if audio is None:
        sys.exit(f"{stem}: no archived audio in {dirs['archive']}, so nothing to re-transcribe from")
    if audio_corrupted(audio) or not has_audio(audio):
        sys.exit(f"{stem}: {audio.name} is corrupted (no decodable audio), so it can't be re-transcribed")
    dest = dirs["untranscribed"] / audio.name
    if dest.exists():
        sys.exit(f"{stem}: {dest} already exists")
    return {"stem": stem, "notes_dir": notes_dir, "notes": notes, "audio": audio, "dest": dest}


def do_retranscribe(args, dirs):
    speakers_spec = None
    if args.speakers:
        try:
            parse_speakers(args.speakers)
        except ValueError as e:
            sys.exit(f"--speakers: {e}")
        speakers_spec = args.speakers.strip()
    plans = [plan(s, dirs) for s in dict.fromkeys(args.stems)]

    for p in plans:
        rel = p["notes_dir"].name
        print(f"{p['stem']}:")
        print(f"  move to backup: {', '.join(f'{rel}/{n.name}' for n in p['notes'])}")
        print(f"  audio back to untranscribed: {p['audio'].name}")
        print(f"  speaker count: {speakers_spec + ' (set now)' if speakers_spec else 'set later with set-speaker-count'}")
    if args.dry_run:
        print("DRY RUN: nothing changed")
        return
    if not args.yes:
        if not sys.stdin.isatty():
            sys.exit("not a terminal: pass --yes to go ahead")
        if input(f"Re-transcribe {len(plans)} recording(s)? [y/N] ").strip().lower() not in ("y", "yes"):
            sys.exit("nothing changed")

    with PipelineLock():
        for p in plans:
            stem = p["stem"]
            bdir = backup_root() / f"{stem}-{time.strftime('%Y%m%d-%H%M%S')}"
            bdir.mkdir(parents=True)
            entry = take_speakers_entry(dirs["speakers"], stem, dry_run=False)
            meta = {"stem": stem, "notes_dir": str(p["notes_dir"]),
                    "notes": [n.name for n in p["notes"]],
                    "audio_archive": str(p["audio"]), "audio_untranscribed": str(p["dest"]),
                    "speakers_entry": entry, "when": time.strftime("%Y-%m-%d %H:%M:%S")}
            (bdir / "retranscribe.json").write_text(json.dumps(meta, indent=2) + "\n")
            for n in p["notes"]:                 # notes first (see module docstring)
                shutil.move(str(n), str(bdir / n.name))
            shutil.move(str(p["audio"]), str(p["dest"]))
            if speakers_spec:
                tmp = p["dest"].with_suffix(".speakers.tmp")
                tmp.write_text(speakers_spec + "\n")
                tmp.rename(p["dest"].with_suffix(".speakers"))
            print(f"{stem}: queued for re-transcription"
                  + (f" ({speakers_spec} speakers)" if speakers_spec else
                     "; run set-speaker-count to release it")
                  + f"; old notes in {bdir}")


def latest_backup(stem):
    root = backup_root()
    cands = sorted(root.glob(f"{stem}-*/retranscribe.json")) if root.exists() else []
    return cands[-1].parent if cands else None


def do_restore(args, dirs):
    for stem in args.stems:
        bdir = latest_backup(stem)
        if not bdir:
            sys.exit(f"{stem}: no retranscribe backup in {backup_root()}")
        meta = json.loads((bdir / "retranscribe.json").read_text())
        notes_dir = Path(meta["notes_dir"])
        audio_u, audio_a = Path(meta["audio_untranscribed"]), Path(meta["audio_archive"])
        new_notes = [p for p in find_notes(dirs["transcripts"], stem)[1]]
        if new_notes or (audio_u.with_suffix(".md")).exists():
            sys.exit(f"{stem}: it has already been re-transcribed ({', '.join(n.name for n in new_notes) or audio_u.with_suffix('.md').name}); "
                     f"the old notes are still in {bdir} if you want them")
        if not audio_u.exists():
            sys.exit(f"{stem}: {audio_u} is gone, so there's nothing to put back")
        with PipelineLock():
            shutil.move(str(audio_u), str(audio_a))
            audio_u.with_suffix(".speakers").unlink(missing_ok=True)
            for name in meta["notes"]:
                shutil.move(str(bdir / name), str(notes_dir / name))
            put_speakers_entry(dirs["speakers"], meta["speakers_entry"])
            (bdir / "retranscribe.json").unlink()
            try:
                bdir.rmdir()
            except OSError:
                pass
        print(f"{stem}: restored its notes to {notes_dir.name}/ and its audio to the archive")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("stems", nargs="*", metavar="STEM")
    ap.add_argument("--speakers", help="set the speaker count now (N or N-M)")
    ap.add_argument("--restore", action="store_true",
                    help="undo: put the notes and audio back (before it has been re-run)")
    ap.add_argument("--list-backups", action="store_true")
    ap.add_argument("--yes", action="store_true", help="don't ask for confirmation")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.list_backups:
        root = backup_root()
        for meta in sorted(root.glob("*/retranscribe.json")) if root.exists() else []:
            m = json.loads(meta.read_text())
            print(f"{m['stem']}  {m['when']}  {meta.parent}")
        return
    if not args.stems:
        ap.error("give at least one STEM")
    inbox = env_path("VAULT_INBOX")
    dirs = {"transcripts": inbox.parent,
            "archive": env_path("VOICE_PIPELINE_AUDIO_ARCHIVE"),
            "untranscribed": env_path("UNTRANSCRIBED_DIR"),
            "speakers": env_path("TRANSCRIPT_ROSTER_DIR") / "speakers.yaml"}
    (do_restore if args.restore else do_retranscribe)(args, dirs)


if __name__ == "__main__":
    main()
