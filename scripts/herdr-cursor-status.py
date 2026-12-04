#!/usr/bin/env python3
"""Install Cursor lifecycle hooks that emit Herdr Core OSC 7501 (preview by default)."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SCRIPT = ROOT / "config/herdr/cursor-status/herdr-desktop-status.sh"
MANAGED_NAME = "herdr-desktop-status.sh"
HOOK_STATES = {
    "sessionStart": "idle",
    "beforeSubmitPrompt": "working",
    "stop": "idle",
    "sessionEnd": "clear",
}


def refuse_symlink_ancestors(path: Path) -> None:
    current = path.expanduser()
    while True:
        if current.is_symlink():
            raise ValueError(f"refusing symlink path: {current}")
        parent = current.parent
        if parent == current:
            break
        current = parent


def atomic_json(path: Path, data: dict) -> None:
    refuse_symlink_ancestors(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    refuse_symlink_ancestors(path.parent)
    mode = path.stat().st_mode if path.exists() else 0o600
    fd, name = tempfile.mkstemp(prefix=".ixatu-cursor-hooks-", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2)
            stream.write("\n")
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def atomic_bytes(path: Path, payload: bytes, mode: int) -> None:
    refuse_symlink_ancestors(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    refuse_symlink_ancestors(path.parent)
    fd, name = tempfile.mkstemp(prefix=".ixatu-cursor-status-", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def load_hooks(path: Path) -> dict:
    if not path.exists():
        return {"version": 1, "hooks": {}}
    if path.is_symlink():
        raise ValueError("refusing linked hooks.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("hooks.json must be an object")
    return data


def validate_hooks_structure(data: dict) -> None:
    if "hooks" not in data:
        return
    hooks = data["hooks"]
    if not isinstance(hooks, dict):
        raise ValueError("hooks.json hooks must be an object")
    for key, value in hooks.items():
        if not isinstance(value, list):
            raise ValueError(f"hooks.json hooks.{key} must be an array")


def managed_command(script: Path, state: str) -> str:
    return f"sh {shlex.quote(str(script))} {state}"


def is_managed_entry(entry: object, script: Path) -> bool:
    if not isinstance(entry, dict):
        return False
    command = entry.get("command")
    if not isinstance(command, str):
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    return len(argv) == 3 and argv[:2] == ["sh", str(script)] and argv[2] in HOOK_STATES.values()


def merge_hook_list(existing: object, desired: dict, script: Path) -> tuple[list, bool]:
    if existing is None:
        existing = []
    if not isinstance(existing, list):
        raise ValueError("hook event must be an array")
    kept = [item for item in existing if not is_managed_entry(item, script)]
    desired_command = desired["command"]
    if any(
        isinstance(item, dict) and item.get("command") == desired_command for item in kept
    ):
        merged = kept
    else:
        merged = [*kept, desired]
    return merged, merged != existing


def plan_merge(data: dict, script: Path) -> tuple[dict, bool]:
    validate_hooks_structure(data)
    hooks = data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError("hooks.json hooks must be an object")
    original_hooks = json.loads(json.dumps(hooks))
    any_change = False
    for event, state in HOOK_STATES.items():
        desired = {"command": managed_command(script, state), "timeout": 5}
        merged, changed = merge_hook_list(hooks.get(event), desired, script)
        hooks[event] = merged
        any_change = any_change or changed
    for key, value in original_hooks.items():
        if key not in HOOK_STATES:
            hooks[key] = value
    return data, any_change


def default_backup_root() -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return Path.home() / ".local/state/ixatu-herdr" / f"cursor-status-{stamp}"


def resolve_backup_dir(explicit: Path | None, apply: bool) -> Path | None:
    if not apply:
        return None
    if explicit is not None:
        return explicit
    return default_backup_root()


def backup_file(path: Path, backup_dir: Path) -> None:
    if not path.exists():
        return
    refuse_symlink_ancestors(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(backup_dir, 0o700)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S%f")
    dest = backup_dir / f"{path.name}.{stamp}"
    shutil.copy2(path, dest)
    os.chmod(dest, path.stat().st_mode & 0o777)
    print(f"BACKUP {path} -> {dest}")


def script_needs_update(dest: Path) -> bool:
    source_bytes = SOURCE_SCRIPT.read_bytes()
    return not dest.exists() or dest.read_bytes() != source_bytes


def converge(cursor_dir: Path, apply: bool, backup_dir: Path | None) -> None:
    if not SOURCE_SCRIPT.is_file():
        raise FileNotFoundError(SOURCE_SCRIPT)
    refuse_symlink_ancestors(cursor_dir)
    hooks_path = cursor_dir / "hooks.json"
    script_path = cursor_dir / MANAGED_NAME
    for target in (hooks_path, script_path):
        refuse_symlink_ancestors(target)

    data = load_hooks(hooks_path)
    merged, hooks_changed = plan_merge(data, script_path)
    script_changed = script_needs_update(script_path)
    if not hooks_changed and not script_changed:
        print("KEEP hooks.json and managed script (other hooks preserved)")
        return

    if not apply:
        if script_changed:
            print(f"CONFIG {script_path}")
        if hooks_changed:
            print("CONFIG hooks.json (append managed lifecycle hooks; existing entries preserved)")
        return

    backup_root = resolve_backup_dir(backup_dir, True)
    assert backup_root is not None
    refuse_symlink_ancestors(backup_root)

    if script_changed:
        backup_file(script_path, backup_root)
        print(f"CONFIG {script_path}")
        atomic_bytes(script_path, SOURCE_SCRIPT.read_bytes(), 0o755)
    else:
        print(f"KEEP {script_path}")

    if hooks_changed:
        backup_file(hooks_path, backup_root)
        print("CONFIG hooks.json (append managed lifecycle hooks; existing entries preserved)")
        atomic_json(hooks_path, merged)
    else:
        print("KEEP hooks.json (managed entries current; other hooks preserved)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cursor-dir",
        type=Path,
        help="Cursor config directory (default: ~/.cursor)",
    )
    parser.add_argument(
        "--backup",
        type=Path,
        help="Private backup directory for apply (default: ~/.local/state/ixatu-herdr/cursor-status-<ts>)",
    )
    parser.add_argument("--apply", action="store_true", help="write changes (default: preview)")
    args = parser.parse_args(argv)
    cursor_dir = args.cursor_dir or Path.home() / ".cursor"
    try:
        converge(cursor_dir, args.apply, args.backup)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())