#!/usr/bin/env python3
"""Stage only the approved Capacity profile; preview by default, no App launch."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "config/herdr/capacity"


def git(*args):
    return subprocess.check_output(["git", *map(str, args)], timeout=120)


def render(sources, app_home, machine):
    pins = json.loads((ASSETS / "sources.json").read_text())
    payload = {}
    with tempfile.TemporaryDirectory(prefix="herdr-capacity-") as temporary:
        for key, pin in pins.items():
            repo = sources / key
            data = git("-C", repo, "archive", pin["revision"], *pin["paths"])
            stage = Path(temporary) / key
            stage.mkdir()
            # Archive the pinned tree, never the clone's working files or hooks.
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                for entry in archive:
                    relative = PurePosixPath(entry.name)
                    if relative.is_absolute() or ".." in relative.parts or "\\" in entry.name:
                        raise ValueError("unsafe source path")
                    if entry.isdir():
                        continue
                    if not entry.isfile():
                        raise ValueError("non-regular source file")
                    target = stage / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(archive.extractfile(entry).read())
            git("-C", stage, "apply", "--", ASSETS / "patches" / f"{key}-capacity.patch")
            mods = stage / pin["mods"]
            for path in sorted(mods.rglob("*")):
                if not path.is_file() or path.name in {"settings.json", "settings.example.json", ".gitignore"}:
                    continue
                data = path.read_bytes()
                if path.suffix == ".js":
                    data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())
                    data = data.replace(b"@WSL_APP_ROOT@", json.dumps(str(app_home)).encode())
                payload["mods/" + path.relative_to(mods).as_posix()] = data
            for notice in ("LICENSE", "NOTICE.md", "THIRD_PARTY_NOTICES.md"):
                path = stage / notice
                if path.is_file():
                    payload[f"ixatu-capacity-licenses/{key}/{notice}"] = path.read_bytes()
        for name in ("LICENSE-WSK", "NOTICE-WSK", "patches/NOTICE.md"):
            payload[f"ixatu-capacity-licenses/{name}"] = (ASSETS / name).read_bytes()
        payload["layouts/capacity.json"] = (ASSETS / "capacity.json").read_bytes()
        payload["mods/ixatu-quota/main.js"] = (ASSETS / "quota.js").read_bytes().replace(
            b"@WSL_MACHINE@", json.dumps(machine).encode()).replace(
            b"@COLLECTOR@", json.dumps(str(app_home / "mods/ixatu-quota/collect.py")).encode())
        payload["mods/ixatu-quota/collect.py"] = (ROOT / "scripts/herdr-quota.py").read_bytes()
        payload["mods/ixatu-quota/mod.json"] = b'{"place":"none","title":"IXATU local quota"}\n'
    return payload


def converge(app_home, payload, apply, backup=None):
    pending = []
    # Refuse every conflicting/symlinked asset before the first write. Settings,
    # keys, runtime state and user mod settings never enter this payload.
    for relative, data in payload.items():
        target = app_home / relative
        if not target.is_relative_to(app_home):
            raise ValueError("unsafe destination")
        if any(p.is_symlink() for p in (target, *target.parents)):
            raise ValueError(f"symlink destination: {relative}")
        if target.exists():
            if target.read_bytes() != data:
                pending.append((target, data))
        else:
            pending.append((target, data))
    print(f"Capacity: {len(pending)} changed/new assets; {len(payload) - len(pending)} unchanged")
    if apply and pending:
        if backup is None:
            raise ValueError("--backup NEW_PRIVATE_DIRECTORY is required before writing profile assets")
        backup = backup.expanduser().absolute()
        if backup.is_relative_to(app_home) or app_home.is_relative_to(backup):
            raise ValueError("backup must be outside App Home")
        if any(p.is_symlink() for p in (backup, *backup.parents)):
            raise ValueError("symlink backup path")
        backup.mkdir(mode=0o700)
        record = {"app_home": str(app_home), "files": {}}
        for target, data in pending:
            relative = target.relative_to(app_home).as_posix()
            existed = target.exists()
            if existed:
                saved = backup / relative
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(target.read_bytes())
                saved.chmod(0o600)
            record["files"][relative] = {"existed": existed, "installed_sha256": hashlib.sha256(data).hexdigest()}
        manifest = backup / "manifest.json"
        manifest.write_text(json.dumps(record, indent=2) + "\n")
        manifest.chmod(0o600)
        for target, data in pending:
            target.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=".capacity-", dir=target.parent)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(data)
                Path(name).replace(target)
            finally:
                Path(name).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="existing directory of the four pinned Git clones; otherwise fetch pinned commits into temporary storage")
    parser.add_argument("--app-home", type=Path, required=True, help="Windows App Home as a WSL path")
    parser.add_argument("--machine", default="wsl")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path, help="new private backup directory, required on changed apply")
    parser.add_argument("--quota", action="store_true", help="enable bounded local Codex session quota collector")
    args = parser.parse_args()
    app_home = args.app_home.expanduser().resolve()
    if not app_home.is_dir():
        parser.error("App Home must exist; use a disposable directory for rehearsal")
    if args.sources is not None:
        payload = render(args.sources, app_home, args.machine)
    else:
        with tempfile.TemporaryDirectory(prefix="herdr-capacity-sources-") as temporary:
            sources = Path(temporary)
            for key, pin in json.loads((ASSETS / "sources.json").read_text()).items():
                repo = sources / key
                repo.mkdir()
                git("-C", repo, "init", "--bare", "--quiet")
                git("-C", repo, "fetch", "--quiet", "--depth=1", pin["url"], pin["revision"])
            payload = render(sources, app_home, args.machine)
    if not args.quota:
        payload["mods/ixatu-quota/main.js"] = (ASSETS / "quota-disabled.js").read_bytes()
        del payload["mods/ixatu-quota/collect.py"]
    apply = args.apply and os.environ.get("DRY_RUN", "0").lower() not in {"1", "true", "yes", "on"}
    converge(app_home, payload, apply, args.backup)
    print("Select Capacity manually after checking the staged mods; existing layout stays selected")


if __name__ == "__main__":
    main()
