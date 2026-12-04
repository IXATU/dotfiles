#!/usr/bin/env python3
"""Bounded quota snapshots from Codex events, Claude statusLine and Cursor CLI."""

import argparse
from datetime import datetime
import fcntl
import hashlib
import json
import math
import os
import pty
import re
import select
import signal
import stat
import struct
import termios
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
        # Preserve the last observation until its own quota window ends.
        if remaining > 0:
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
            if remaining > 0:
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



CURSOR_CACHE = Path.home() / ".cache/ixatu-herdr/cursor-quota.json"
CURSOR_INTERVAL = 600
CURSOR_MAX_OUTPUT = 65536


def terminal_text(raw):
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"\x1b\][^\x07]*?(?:\x07|\x1b\\)", "", text)
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    return re.sub(r"[\x00-\x08\x0b-\x1f]", "", text)


def parse_cursor_usage(text):
    # Only accept a real usage panel, not context or conversation statistics.
    panel = re.search(r"(?m)^\s*Usage [\u2022] [^\n]+?\s+Resets ([A-Z][a-z]{2} [0-9]{1,2})\s*$", text)
    if not panel:
        return None
    date = panel.group(1)
    try:
        datetime.strptime(date + " 2000", "%b %d %Y")
    except ValueError:
        return None
    body = text[panel.end():]
    cycle = re.search(r"(?m)^\s*(Monthly|Weekly) plan and on-demand usage\s*$", body)
    if not cycle:
        return None
    included = re.search(r"(?m)^\s*Included[ \t]+([0-9]{1,3}(?:\.[0-9]+)?)% used[ \t]+[^\n]*$", body[cycle.end():])
    if not included:
        return None
    used = float(included.group(1))
    if not 0 <= used <= 100:
        return None
    return {"status": "available", "used_percent": used,
            "cycle_label": {"Monthly": "month", "Weekly": "week"}[cycle.group(1)],
            "reset_label": date}


def cursor_usage(workspace):
    # Only the private, empty scratch directory is trusted, never a project.
    workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (any(p.is_symlink() for p in (workspace, *workspace.parents))
            or workspace.stat().st_uid != os.getuid()
            or workspace.stat().st_mode & 0o077 or any(workspace.iterdir())):
        raise ValueError("unsafe Cursor quota workspace")
    master, slave = pty.openpty()
    process = None
    raw = bytearray()
    deadline = time.monotonic() + 16
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 140, 0, 0))
        process = subprocess.Popen(["cursor-agent", "--mode", "ask", "--trust"],
                                   cwd=workspace, stdin=slave, stdout=slave, stderr=slave,
                                   start_new_session=True, env={**os.environ, "TERM": "xterm-256color"})
        os.close(slave)
        slave = None
        def wait_for(predicate):
            while time.monotonic() < deadline and len(raw) < CURSOR_MAX_OUTPUT:
                current = terminal_text(raw)
                if predicate(current):
                    return current
                if process.poll() is not None:
                    break
                if select.select([master], [], [], 0.2)[0]:
                    chunk = os.read(master, min(8192, CURSOR_MAX_OUTPUT - len(raw)))
                    if not chunk:
                        break
                    raw.extend(chunk)
            return None
        # Never submit a prompt to a model if the expected built-in menu is absent.
        ready = wait_for(lambda t: "Cursor Agent" in t and "Plan, search, build anything" in t
                         and "Ask (shift+tab to cycle)" in t)
        if ready is None or "Workspace Trust Required" in ready:
            return None
        raw.clear()
        os.write(master, b"/usage")
        menu = wait_for(lambda t: re.search(r"(?m)^\s*[^\w\s]?\s*/usage\s+Show plan and on-demand usage\s*$", t) is not None)
        if menu is None:
            return None
        raw.clear()
        os.write(master, b"\r")
        panel = wait_for(lambda t: parse_cursor_usage(t) is not None and "Esc to close" in t)
        return parse_cursor_usage(panel) if panel is not None else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    finally:
        if process is not None:
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait(timeout=2)
        if slave is not None:
            os.close(slave)
        os.close(master)


def cursor_identity():
    # Public status command, no credential-store access. Scope the cache to the
    # active account/team without storing the raw identifiers or account info.
    try:
        result = subprocess.run(["cursor-agent", "status", "--format", "json"],
                                capture_output=True, text=True, timeout=5, check=False)
        data = json.loads(result.stdout)
        auth = data.get("isAuthenticated")
        if auth is not True:
            return (False if auth is False else None), None
        info = data.get("userInfo", {})
        user, team = info.get("userId"), info.get("teamId")
        if type(user) is not int or (team is not None and type(team) is not int):
            return True, None
        return True, hashlib.sha256(f"{user}:{team}".encode()).hexdigest()
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None, None


def cursor_cache_read(cache, scope, now):
    try:
        fd = os.open(cache, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return {}
            data = json.loads(stream.read(4096))
        if data.get("scope") != scope:
            return {}
        attempt = data.get("attempt")
        if type(attempt) not in (int, float) or not math.isfinite(attempt) or not 0 <= attempt <= now + 60:
            return {}
        return data
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def cursor_cache_result(data, now):
    timestamp = data.get("timestamp")
    window = data.get("window")
    if not isinstance(window, dict) or type(timestamp) not in (int, float) or not math.isfinite(timestamp) or not 0 <= timestamp <= now + 60:
        return {"status": "unavailable"}
    used, cycle, reset = window.get("used_percent"), window.get("cycle_label"), window.get("reset_label")
    if (type(used) not in (float, int) or not math.isfinite(used) or not 0 <= used <= 100
            or cycle not in ("month", "week") or not isinstance(reset, str)
            or not re.fullmatch(r"[A-Z][a-z]{2} [0-9]{1,2}", reset)):
        return {"status": "unavailable"}
    try:
        date = datetime.strptime(reset + " 2000", "%b %d %Y")
    except ValueError:
        return {"status": "unavailable"}
    age = max(0, int(now - timestamp))
    # Do not keep a cached percentage across the reported renewal day boundary.
    observed = datetime.fromtimestamp(timestamp)
    current = datetime.fromtimestamp(now)
    crossed_reset = current.date() != observed.date() and (current.month, current.day) == (date.month, date.day)
    if age > MAX_AGE or crossed_reset:
        return {"status": "stale", "age_seconds": age}
    return {"status": "available", "age_seconds": age,
            "primary": {"status": "available", "used_percent": used, "cycle_label": cycle, "reset_label": reset}}


def read_cursor(scope, cache=CURSOR_CACHE, now=None, refresh=False):
    now = time.time() if now is None else now
    if not scope:
        return {"status": "unavailable"}
    data = cursor_cache_read(cache, scope, now)
    if not refresh and data and now - data["attempt"] < CURSOR_INTERVAL:
        return cursor_cache_result(data, now)
    try:
        cache.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(p.is_symlink() for p in (cache.parent, *cache.parent.parents)) or cache.parent.stat().st_mode & 0o077:
            return {"status": "unavailable"}
        lock = os.open(cache.parent / "cursor-quota.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        with os.fdopen(lock, "rb+") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return {"status": "unavailable"}
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return cursor_cache_result(data, now)
            data = cursor_cache_read(cache, scope, now)
            if not refresh and data and now - data["attempt"] < CURSOR_INTERVAL:
                return cursor_cache_result(data, now)
            data = {**data, "scope": scope, "attempt": now}
            # Persist the attempt first to throttle even a failed or interrupted CLI.
            atomic_json(cache, data)
            window = cursor_usage(cache.parent / "cursor-usage-workspace")
            if window is not None:
                data.update(timestamp=now, window=window)
                atomic_json(cache, data)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return cursor_cache_result(data, now)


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
    parser.add_argument("--refresh-cursor", action="store_true", help="refresh the official Cursor usage panel now")
    args = parser.parse_args()
    if args.claude_statusline:
        statusline()
        sys.exit(0)
    if args.configure_claude:
        configure_claude(Path.home() / ".claude/settings.json", args.apply)
        sys.exit(0)
    snapshot = collect(args.sessions)
    snapshot["claude"]["authenticated"] = provider_auth(["claude", "auth", "status", "--json"], "loggedIn")
    authenticated, scope = cursor_identity()
    snapshot["cursor"]["authenticated"] = authenticated
    if authenticated is True:
        snapshot["cursor"].update(read_cursor(scope, refresh=args.refresh_cursor))
    if snapshot["claude"]["authenticated"] is True:
        snapshot["claude"].update(read_claude())
    print(json.dumps(snapshot, allow_nan=False))
