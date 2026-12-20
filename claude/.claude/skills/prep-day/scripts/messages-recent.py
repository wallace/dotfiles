#!/usr/bin/env python3
"""Print recent Signal and iPhone (Tether) messages for prep-day.

Usage: messages-recent.py [HOURS]   (default 24)

Each source is optional: if its tool, socket or log is missing the section
says "unavailable" and the script carries on. Output is plain text grouped by
source and conversation, oldest first. It only reads; it never sends,
marks read, or restarts anything.
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import time

HOURS = float(sys.argv[1]) if len(sys.argv) > 1 else 24.0
CUTOFF = time.time() - HOURS * 3600
TETHER_SOCK = os.path.join(
    os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"),
    "tether", "tetherd.sock")
MAX_PER_THREAD = 40


def fmt(ts):
    return time.strftime("%a %m-%d %H:%M", time.localtime(ts))


def signal():
    print(f"## Signal (last {HOURS:g}h)")
    exe = shutil.which("sig-recv")
    if not exe:
        print("_(unavailable: sig-recv not found)_\n")
        return
    window = f"{max(1, round(HOURS))}h"
    try:
        out = subprocess.run([exe, window], capture_output=True, text=True,
                             timeout=60)
    except subprocess.TimeoutExpired:
        print("_(unavailable: sig-recv timed out)_\n")
        return
    lines = [l for l in out.stdout.splitlines() if l.strip()]
    if out.returncode != 0 and not lines:
        print(f"_(unavailable: {out.stderr.strip() or 'sig-recv failed'})_\n")
        return
    print("\n".join(lines) if lines else "_(no messages)_")
    print()


def tether_call(cmd, timeout=10):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    s.connect(TETHER_SOCK)
    s.sendall((json.dumps(cmd) + "\n").encode())
    s.shutdown(socket.SHUT_WR)
    buf = b""
    while True:
        try:
            chunk = s.recv(65536)
        except socket.timeout:
            break
        if not chunk:
            break
        buf += chunk
        # replies are one JSON object per line; stop at the first complete one
        if b"\n" in buf:
            try:
                return json.loads(buf.split(b"\n", 1)[0])
            except ValueError:
                pass
    s.close()
    return json.loads(buf.decode() or "{}")


def tether():
    print(f"## iPhone messages via Tether (last {HOURS:g}h)")
    if not os.path.exists(TETHER_SOCK):
        print("_(unavailable: tetherd socket not found)_\n")
        return
    try:
        threads = tether_call({"command": "bt_list_threads"}).get("threads", [])
    except (OSError, ValueError) as e:
        print(f"_(unavailable: tetherd not answering ({e}); "
              "fix: systemctl --user restart tetherd)_\n")
        return
    recent = [t for t in threads if t.get("timestamp", 0) >= CUTOFF]
    if not recent:
        print("_(no messages)_\n")
        return
    for t in sorted(recent, key=lambda t: t.get("timestamp", 0)):
        name = t.get("name") or t.get("thread")
        tag = " [group]" if t.get("group") else ""
        unread = f" ({t['unread']} unread)" if t.get("unread") else ""
        print(f"### {name}{tag}{unread}")
        try:
            msgs = tether_call({"command": "bt_list_messages",
                                "thread": t["thread"]}).get("messages", [])
        except (OSError, ValueError) as e:
            print(f"_(could not read thread: {e})_\n")
            continue
        msgs = sorted((m for m in msgs if m.get("timestamp", 0) >= CUTOFF),
                      key=lambda m: m["timestamp"])
        if len(msgs) > MAX_PER_THREAD:
            print(f"_({len(msgs) - MAX_PER_THREAD} older messages omitted)_")
            msgs = msgs[-MAX_PER_THREAD:]
        for m in msgs:
            who = "Me" if m.get("outgoing") else (m.get("name") or
                                                  m.get("address") or "?")
            body = " ".join((m.get("body") or "").split())
            print(f"{fmt(m['timestamp'])}  {who}: {body}")
        print()


if __name__ == "__main__":
    signal()
    tether()
