#!/bin/sh
# Report actual Cursor lifecycle events to Herdr Core (OSC 7501).
set -eu
[ -n "${HC_TERMINAL_ID:-}" ] || exit 0
state="${1:-}"
case "$state" in idle | working | clear) ;; *) exit 0 ;; esac
if { printf '\033]7501;state=%s:app=cursor-agent\033\134' "$state"; } 2>/dev/null >/dev/tty; then
    exit 0
fi
# Cursor CLI hooks may run without a controlling tty. Resolve only the
# terminal registered by Core, verify its owner and identity, and write OSC
# to its output PTY. Never send input or inspect screen contents.
python3 - "$state" 2>/dev/null <<'PY' || :
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

try:
    terminal = os.environ["HC_TERMINAL_ID"]
    if not re.fullmatch(r"t[0-9a-z]+", terminal):
        sys.exit(0)
    record = json.loads(subprocess.check_output(["hc", "get", terminal], timeout=2))
    pid = record.get("pid")
    if record.get("state") != "live" or record.get("address") != terminal or type(pid) is not int or pid <= 0:
        sys.exit(0)
    proc = Path(f"/proc/{pid}")
    if proc.stat().st_uid != os.getuid():
        sys.exit(0)
    identity = b"HC_TERMINAL_ID=" + terminal.encode()
    if identity not in (proc / "environ").read_bytes().split(b"\0"):
        sys.exit(0)
    tty = os.readlink(proc / "fd/1")
    if not re.fullmatch(r"/dev/pts/[0-9]+", tty):
        sys.exit(0)
    fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        if stat.S_ISCHR(os.fstat(fd).st_mode) and os.fstat(fd).st_uid == os.getuid():
            os.write(fd, f"\x1b]7501;state={sys.argv[1]}:app=cursor-agent\x1b\\".encode())
    finally:
        os.close(fd)
except (OSError, ValueError, KeyError, subprocess.SubprocessError):
    pass
PY
exit 0
