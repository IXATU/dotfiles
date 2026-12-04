#!/usr/bin/env python3
"""Bounded local quota snapshots from Codex events and Claude official statusLine."""

import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import time
import subprocess
import shlex
import sys
import tempfile

MAX_ENTRIES = 4096
MAX_FILES = 12
TAIL_BYTES = 131072
MAX_AGE = 900


def collect(root, now=None):
    now = time.time() if now is None else now
    pending = [(root, 0)]
    files = []
    budget = MAX_ENTRIES
    while pending and budget > 0:
        folder, depth = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    budget -= 1
                    if entry.is_dir(follow_symlinks=False) and depth < 4:
                        pending.append((Path(entry.path), depth + 1))
                    elif entry.name.endswith(".jsonl") and entry.is_file(follow_symlinks=False):
                        files.append((entry.stat(follow_symlinks=False).st_mtime, Path(entry.path)))
                    if budget <= 0:
                        break
        except OSError:
            continue
    newest = None
    for _, path in sorted(files, reverse=True)[:MAX_FILES]:
        try:
            # O_NOFOLLOW also closes the symlink race after directory scanning.
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, "rb") as stream:
                size = os.fstat(stream.fileno()).st_size
                stream.seek(max(0, size - TAIL_BYTES))
                if size > TAIL_BYTES:
                    stream.readline(TAIL_BYTES)
                tail = stream.read(TAIL_BYTES)
            for line in tail.splitlines():
                try:
                    event = json.loads(line)
                    payload = event.get("payload", {})
                    if event.get("type") != "event_msg" or payload.get("type") != "token_count":
                        continue
                    timestamp = datetime.fromisoformat(event["timestamp"].replace("Z", "+00:00")).timestamp()
                    rates = payload.get("rate_limits")
                    if isinstance(rates, dict) and timestamp <= now + 60 and (newest is None or timestamp > newest[0]):
                        newest = timestamp, rates
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
        except OSError:
            continue
    result = {"codex": {"status": "unavailable"}, "cursor": {"status": "unavailable"},
              "claude": {"status": "unavailable"}}
    if newest is None:
        return result
    timestamp, rates = newest
    age = max(0, int(now - timestamp))
    codex = {"status": "stale" if age > MAX_AGE else "unavailable", "age_seconds": age}
    for name in ("primary", "secondary"):
        window = rates.get(name)
        if not isinstance(window, dict):
            continue
        values = [window.get(key) for key in ("used_percent", "window_minutes", "resets_at")]
        if not all(type(v) in (float, int) and math.isfinite(v) for v in values):
            continue
        used, minutes, reset = values
        if not 0 <= used <= 100 or minutes <= 0:
            continue
        remaining = int(reset - now)
        valid = age <= MAX_AGE and remaining > 0
        codex[name] = {"status": "available" if valid else "stale", "window_minutes": minutes,
                       "resets_in_seconds": max(0, remaining)}
        if valid:
            codex[name]["used_percent"] = used
    if any(isinstance(v, dict) and v.get("status") == "available" for v in codex.values()):
        codex["status"] = "available"
    elif any(isinstance(v, dict) and v.get("status") == "stale" for v in codex.values()):
        codex["status"] = "stale"
    result["codex"] = codex
    return result



CLAUDE_CACHE = Path.home() / ".cache/ixatu-herdr/claude-quota.json"


def atomic_json(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or any(parent.is_symlink() for parent in path.parents):
        raise ValueError("refusing linked destination")
    fd, name = tempfile.mkstemp(prefix=".ixatu-quota-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(data, stream, allow_nan=False, indent=2)
            stream.write("\n")
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def claude_windows(payload):
    windows = {}
    rates = payload.get("rate_limits")
    if not isinstance(rates, dict):
        return windows
    for source, target, minutes in (("five_hour", "primary", 300), ("seven_day", "secondary", 10080)):
        window = rates.get(source)
        if not isinstance(window, dict):
            continue
        used, reset = window.get("used_percentage"), window.get("resets_at")
        if (type(used) in (float, int) and math.isfinite(used) and 0 <= used <= 100
                and type(reset) in (float, int) and math.isfinite(reset) and reset > 0):
            windows[target] = {"used_percent": used, "window_minutes": minutes, "resets_at": reset}
    return windows


def capture_claude(payload, cache=CLAUDE_CACHE, now=None):
    now = time.time() if now is None else now
    windows = claude_windows(payload)
    if windows:
        atomic_json(cache, {"timestamp": now, "windows": windows})
    return windows


def read_claude(cache=CLAUDE_CACHE, now=None):
    now = time.time() if now is None else now
    result = {"status": "unavailable"}
    try:
        fd = os.open(cache, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            raw = json.loads(stream.read(4096))
        timestamp = raw["timestamp"]
        if type(timestamp) not in (int, float) or not math.isfinite(timestamp) or timestamp > now + 60:
            return result
        age = max(0, int(now - timestamp))
        result["age_seconds"] = age
        for name, minutes in (("primary", 300), ("secondary", 10080)):
            w = raw["windows"].get(name)
            if not isinstance(w, dict):
                continue
            used, reset = w.get("used_percent"), w.get("resets_at")
            if not all(type(v) in (int, float) and math.isfinite(v) for v in (used, reset)) or not 0 <= used <= 100:
                continue
            remaining = max(0, int(reset - now))
            valid = age <= MAX_AGE and remaining > 0
            result[name] = {"status": "available" if valid else "stale", "window_minutes": minutes, "resets_in_seconds": remaining}
            if valid:
                result[name]["used_percent"] = used
        states = [w.get("status") for w in result.values() if isinstance(w, dict)]
        result["status"] = "available" if "available" in states else "stale" if "stale" in states else "unavailable"
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return result


def configure_claude(settings, apply=False, script=None):
    script = Path(__file__).resolve() if script is None else script
    if settings.is_symlink():
        raise ValueError("refusing linked Claude settings")
    data = json.loads(settings.read_text()) if settings.exists() else {}
    if not isinstance(data, dict):
        raise ValueError("invalid Claude settings")
    desired = {"type": "command", "command": "python3 " + shlex.quote(str(script)) + " --claude-statusline"}
    if data.get("statusLine") == desired:
        print("KEEP IXATU Claude statusLine")
        return
    if "statusLine" in data:
        raise ValueError("existing Claude statusLine preserved; merge manually")
    print("CONFIG Claude statusLine (other settings preserved)")
    if apply:
        data["statusLine"] = desired
        atomic_json(settings, data)


def statusline():
    try:
        payload = json.loads(sys.stdin.read(1024 * 1024))
        windows = capture_claude(payload)
        parts = [f"{label}: {100 - windows[key]['used_percent']:.0f}% left" for key, label in (("primary", "5h"), ("secondary", "7d")) if key in windows]
        print("Claude | " + " | ".join(parts) if parts else "Claude | quota pending")
    except (OSError, ValueError, AttributeError, TypeError):
        print("Claude | quota unavailable")


def provider_auth(command, field):
    """Use the CLI's public status command; retain only a boolean, never raw output."""
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        data = json.loads(result.stdout)
        value = data.get(field)
        return value if isinstance(value, bool) else None
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".codex/sessions")
    parser.add_argument("--claude-statusline", action="store_true", help="receive Claude's official statusLine JSON on stdin")
    parser.add_argument("--configure-claude", action="store_true", help="preview opt-in Claude statusLine configuration")
    parser.add_argument("--apply", action="store_true", help="apply statusLine configuration; never replace an existing custom statusLine")
    args = parser.parse_args()
    if args.claude_statusline:
        statusline()
        sys.exit(0)
    if args.configure_claude:
        configure_claude(Path.home() / ".claude/settings.json", args.apply)
        sys.exit(0)
    snapshot = collect(args.sessions)
    for name, command, field in (("claude", ["claude", "auth", "status", "--json"], "loggedIn"), ("cursor", ["cursor-agent", "status", "--format", "json"], "isAuthenticated")):
        snapshot[name]["authenticated"] = provider_auth(command, field)
    if snapshot["claude"]["authenticated"] is True:
        snapshot["claude"].update(read_claude())
    print(json.dumps(snapshot, allow_nan=False))
