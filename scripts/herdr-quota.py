#!/usr/bin/env python3
"""Bounded local Codex quota snapshot. No credentials, network or raw event output."""

import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import time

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sessions", type=Path, default=Path.home() / ".codex/sessions")
    args = parser.parse_args()
    print(json.dumps(collect(args.sessions), allow_nan=False))
