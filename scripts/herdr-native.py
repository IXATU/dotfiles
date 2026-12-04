#!/usr/bin/env python3
"""Converge native spaces through the running Windows App; preview by default."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def run(argv):
    result = subprocess.run(argv, check=True, capture_output=True, text=True, timeout=30)
    return result.stdout.strip()


def windows_path(expression):
    value = run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", expression])
    if not value:
        raise ValueError("Windows path discovery returned no path")
    return Path(run(["wslpath", "-u", value]))


def discover(args):
    app_home = args.app_home or os.environ.get("HERDR_APP_HOME_WSL")
    if app_home is None:
        app_home = windows_path("[IO.Path]::Combine($env:USERPROFILE, '.config', 'herdr-app')")
    app = args.app or shutil.which("herdr-app.exe")
    if app is None:
        app = windows_path("[IO.Path]::Combine($env:LOCALAPPDATA, 'Programs', 'herdr-app', 'herdr-app.exe')")
    return Path(app_home), str(app)


def app_json(app, *argv):
    value = json.loads(run([app, *argv]))
    if not isinstance(value, dict) or value.get("error"):
        raise ValueError("App returned an error or unsupported response")
    return value


def merge_settings(app_home, apply):
    path = app_home / "settings.json"
    if path.is_symlink():
        raise ValueError("refusing settings.json symlink")
    settings = json.loads(path.read_text()) if path.exists() else {}
    if not isinstance(settings, dict):
        raise ValueError("settings.json must be an object")
    if settings.get("telemetry") is False:
        return
    print("CONFIG telemetry=false (other settings preserved)")
    if apply:
        # Exclusive temp creation; retain the private file's permissions.
        fd, name = tempfile.mkstemp(prefix=".settings-dotfiles-", dir=app_home)
        temp = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                os.chmod(temp, path.stat().st_mode & 0o777 if path.exists() else 0o600)
                settings["telemetry"] = False
                json.dump(settings, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            temp.replace(path)
        finally:
            if temp.exists():
                temp.unlink()


def converge(app, machine, specs, apply):
    # A missing/unreachable app fails here. Never launch another window or a TUI.
    spaces = app_json(app, "ls")["spaces"]
    if not isinstance(spaces, list):
        raise ValueError("unsupported App spaces response")
    pending = []
    for spec in specs:
        folder = Path(spec["folder"]).expanduser()
        if not folder.is_dir():
            print(f"SKIP {spec['name']}: missing directory {folder}")
            continue
        matches = [s for s in spaces if s["name"] == spec["name"] and s.get("machine") == machine]
        if len(matches) > 1:
            raise ValueError(f"ambiguous existing space: {spec['name']}")
        if matches:
            if matches[0].get("folder") != str(folder):
                raise ValueError(f"existing space has a different folder: {spec['name']}")
            print(f"KEEP {spec['name']}")
            continue
        pending.append((spec, folder))
    for spec, folder in pending:
        print(f"CREATE {spec['name']} on {machine}: {folder}")
        if apply:
            app_json(app, "do", "space.new", json.dumps({
                "name": spec["name"], "folder": str(folder), "machine": machine,
                "tab": "Shell", "focus": False,
            }))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="create missing spaces (human opt-in)")
    parser.add_argument("--dry-run", action="store_true", help="preview; overrides --apply")
    parser.add_argument("--configure", action="store_true", help="merge telemetry=false into App settings")
    parser.add_argument("--app-home", help="Windows App Home as a WSL path")
    parser.add_argument("--app", help="Windows herdr-app.exe path")
    parser.add_argument("--machine", default="wsl", help="existing Windows Core machine registration")
    parser.add_argument("--spaces", type=Path, default=ROOT / "config/herdr/native-spaces.json")
    args = parser.parse_args()
    apply = args.apply and not args.dry_run and os.environ.get("DRY_RUN", "0").lower() not in {"1", "true", "yes", "on"}
    app_home, app = discover(args)
    app_home = app_home.expanduser().resolve()
    if not app_home.is_dir():
        raise ValueError("App Home missing; start the Windows App manually first")
    # Pass the same App Home to the Windows process, including custom homes.
    os.environ["HERDR_APP_HOME"] = str(app_home)
    exports = [item for item in os.environ.get("WSLENV", "").split(":")
               if item and item.split("/")[0] != "HERDR_APP_HOME"]
    os.environ["WSLENV"] = ":".join([*exports, "HERDR_APP_HOME/p"])
    specs = json.loads(args.spaces.read_text())
    if len({s["name"] for s in specs}) != len(specs):
        raise ValueError("duplicate names in spaces configuration")
    # Inspect before mutating config. Registration must already be connected.
    if app_json(app, "status").get("errors"):
        raise ValueError("App reports configuration/mod errors; inspect status manually")
    if args.configure:
        merge_settings(app_home, apply)
    converge(app, args.machine, specs, apply)
    print("Native convergence complete" if apply else "PREVIEW only; use --apply after review")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
