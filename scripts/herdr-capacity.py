#!/usr/bin/env python3
"""Stage approved Capacity/HEC assets; preview by default, no App launch."""

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "config/herdr/capacity"
HEC = ASSETS / "hec"
HEC_VIEWS = ("capacity", "herdr-powertools", "metro", "mission-control", "herdr-t3",
             "board", "resource-economy", "knowledge", "operations-lab")


def git(*args):
    return subprocess.check_output(["git", *map(str, args)], timeout=120)


def selected_pins(views):
    pins = json.loads((ASSETS / "sources.json").read_text())
    return {key: pin for key, pin in pins.items() if not pin.get("hec") and (views or not pin.get("view"))}


def alternate_layout(key, stage):
    """Use upstream layouts, with native controls and the local quota widget."""
    if key == "over9k":
        return json.loads((ASSETS / "over9k.json").read_text())
    layout = json.loads((stage / "layouts" / f"{key}.json").read_text())
    layout["titlebar"] = "system"
    for prop in ("preview", "terminal_menu", "toast", "font", "ui_font"):
        layout.pop(prop, None)
    if key == "omarchy":
        layout["background"] = "canvas"
        layout["theme"] = "ixatu-omarchy-tokyo-night"
    replacements = {
        "metro-chrome": "workspace-chrome", "metro-tabs": "tabs",
        "metro-spaces": "spaces",
        "metro-pane": "pane", "metro-usage": "ixatu-quota",
        "metro-clocks": "monitor", "omarchy-bar": "workspace-chrome",
        "omarchy-ai-usage": "ixatu-quota", "omarchy-chrome": "workspace-chrome",
        "omarchy-tabs": "tabs", "omarchy-pane": "pane",
        "omarchy-files": "files", "omarchy-changes": "changes",
    }
    omit = {"prs", "overview", "projects", "bar-right", "status-clocks",
            "omarchy-dialog-controller", "omarchy-close-controller", "git-graph"}
    def adapt(node):
        if isinstance(node, dict):
            if node.get("mod") in replacements:
                node["mod"] = replacements[node["mod"]]
                if node["mod"] != "workspace-chrome" or not node.get("props", {}).get("footer"):
                    node.pop("props", None)
            if node.get("id") == "spaces":
                node["hidden"] = False
            if node.get("id") == "status" and key == "metro":
                node["size"] = {"px": 46}
            if node.get("id") == "topbar" and key == "omarchy":
                node["size"] = {"px": 46}
            if node.get("id") == "bar-left":
                node["size"] = {"px": 230}
            if "children" in node:
                node["children"] = [child for child in node["children"] if child.get("id") not in omit]
            for value in node.values():
                adapt(value)
        elif isinstance(node, list):
            for value in node:
                adapt(value)
    adapt(layout)
    return layout


def render(sources, app_home, machine, views=False):
    pins = selected_pins(views)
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
            patch = ASSETS / "patches" / f"{key}-capacity.patch"
            if patch.is_file():
                git("-C", stage, "apply", "--", patch)
            if pin.get("view"):
                layout = alternate_layout(key, stage)
                payload[f"layouts/{key}.json"] = (json.dumps(layout, indent=2) + "\n").encode()
                if key == "omarchy":
                    payload["themes/ixatu-omarchy-tokyo-night.json"] = (stage / "themes/tokyo-night.json").read_bytes()
            mods = stage / pin["mods"]
            for path in sorted(mods.rglob("*")):
                if not path.is_file() or path.name in {"settings.json", "settings.example.json", ".gitignore"}:
                    continue
                # Optional views are visual-only: no installers, hooks or provider credential collectors.
                if pin.get("view") and path.suffix not in {".js", ".json", ".svg", ".png", ".txt"}:
                    continue
                if key == "omarchy" and "omarchy-chrome" in path.parts and path.suffix != ".svg":
                    continue
                data = path.read_bytes()
                if key == "over9k" and path.relative_to(mods).as_posix() == "over9k/main.js":
                    # No first-run setup, helper writes, remote fetches, or transcript polling.
                    text = data.decode()
                    start = text.index("    // With Superwhisper here,")
                    end = text.index("    // Pi's info,", start)
                    text = text[:start] + text[end:]
                    for line in ("    this.scanProjects(cx);", "    this.loadInfo(cx);",
                                 "    cx.timer.after(5000, (cx) => this.refreshRemote(cx));",
                                 "    cx.timer.every(REMOTE, (cx) => this.refreshRemote(cx));",
                                 "    cx.timer.every(5000, (cx) => this.loadInfo(cx));",
                                 "    cx.timer.every(RESCAN, cx => { if (this.frame?.options.keepUpToDate) this.scanProjects(cx); });",
                                 "    cx.timer.after(8000, cx => this.scanRemote(cx));",
                                 "    cx.timer.every(4000, (cx) => this.readCommands(cx));",
                                 "        await this.syncHelpers();", "        this.firstRun();"):
                        if line not in text:
                            raise ValueError(f"over9k pinned source drift: {line}")
                        text = text.replace(line, "", 1)
                    text = text.replace("openOverlay, hc,", "openOverlay as nativeOverlay, hc,", 1)
                    text = text.replace("// An agent seen in Chat view", "// Optional menus fall back to the native command palette.\nfunction openOverlay(spec) { return spec.mod === \"over9k-close\" ? nativeOverlay(spec) : run(\"app.palette\"); }\n\n// An agent seen in Chat view", 1)
                    text = text.replace('.when(!collapsed && !hasMod(layout(), "over9k-footer"),', '.when(false,', 1)
                    data = text.encode()
                if key == "over9k" and path.relative_to(mods).as_posix() == "over9k/mod.json":
                    manifest = json.loads(data)
                    manifest["place"] = "none"  # never inject the sidebar into Capacity or other views
                    data = (json.dumps(manifest, indent=2) + "\n").encode()
                if key == "omarchy" and path.relative_to(mods).as_posix() == "omarchy-spaces/ui-actions.js":
                    data = b'import { run } from "herdr";\nexport function runOmarchy(name, args = {}) { return run(name, args); }\nexport function showDialog() { return run("app.palette"); }\n'
                if key == "omarchy" and path.relative_to(mods).as_posix() == "omarchy-agents/close.js":
                    data = b'import { run } from "herdr";\nexport function requestClose() { return run("app.palette"); }\n'
                if key == "omarchy" and path.relative_to(mods).as_posix() == "omarchy-spaces/main.js":
                    data = data.replace(b'openOverlay({ frame: "none", mod: "omarchy-menu", kind: "popup", width: 200, height: 260, props: { tab: "space", target: { id: w.id } } })', b'run("app.palette")')
                if path.suffix == ".js":
                    data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode())
                    data = data.replace(b"@WSL_APP_ROOT@", json.dumps(str(app_home)).encode())
                payload["mods/" + path.relative_to(mods).as_posix()] = data
            for notice in ("LICENSE", "LICENSE-omarchy", "NOTICE.md", "THIRD_PARTY_NOTICES.md"):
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


def atomic_write(target, data, mode=0o600):
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".capacity-", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        Path(name).chmod(mode)
        Path(name).replace(target)
    finally:
        Path(name).unlink(missing_ok=True)


def hec_keys(app_home):
    """Merge only the selector shortcut; unchanged keys keep their exact bytes."""
    path = app_home / "keys.json"
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("symlink keys.json path")
    original = path.read_bytes() if path.exists() else None
    keys = json.loads(original) if original is not None else {}
    if not isinstance(keys, dict):
        raise ValueError("keys.json must be a JSON object")
    changed = False
    for scope in ("global", "layout:herdr-powertools"):
        bindings = keys.setdefault(scope, {})
        if not isinstance(bindings, dict):
            raise ValueError(f"keys.json scope {scope} must be a JSON object")
        if bindings.get("ctrl-shift-l") != "mod.open:ixatu-layouts":
            bindings["ctrl-shift-l"] = "mod.open:ixatu-layouts"
            changed = True
    return (json.dumps(keys, ensure_ascii=False, indent=2) + "\n").encode() if changed else original


def converge(app_home, payload, apply, backup=None):
    pending = []
    # Refuse every conflicting/symlinked asset before the first write.
    # Only live HEC includes keys, and only through the targeted merge above.
    for relative, data in payload.items():
        part = PurePosixPath(relative)
        if part.is_absolute() or ".." in part.parts or "\\" in relative:
            raise ValueError("unsafe destination")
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
            old = target.read_bytes() if target.exists() else None
            mode = target.stat().st_mode & 0o777 if old is not None else 0o600
            if old is not None:
                saved = backup / relative
                saved.parent.mkdir(parents=True, exist_ok=True)
                saved.write_bytes(old)
                saved.chmod(0o600)
            record["files"][relative] = {
                "existed": old is not None, "mode": mode,
                "original_sha256": hashlib.sha256(old).hexdigest() if old is not None else None,
                "installed_sha256": hashlib.sha256(data).hexdigest(),
            }
        manifest = backup / "manifest.json"
        atomic_write(manifest, (json.dumps(record, indent=2) + "\n").encode())
        for target, data in pending:
            atomic_write(target, data, record["files"][target.relative_to(app_home).as_posix()]["mode"])


def render_hec(sources, app_home, machine):
    """Nine views, using the existing Capacity payload and convergence contract."""
    payload = render(sources, app_home, machine)
    pins = json.loads((ASSETS / "sources.json").read_text())
    with tempfile.TemporaryDirectory(prefix="herdr-hec-") as temporary:
        for key in ("power", "t3", "board"):
            pin = pins[key]
            data = git("-C", sources / key, "archive", pin["revision"], *pin["paths"])
            stage = Path(temporary) / key
            stage.mkdir()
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
            license = (stage / "LICENSE").read_text()
            if not ((pin["license"] == "MIT" and "MIT License" in license)
                    or (pin["license"] == "Apache-2.0" and "Apache License" in license)):
                raise ValueError(f"unverified license: {key}")
            patches = {
                "board": ("board-hec.patch",),
                "power": ("power-hec.patch", "power-collector.patch", "power-local.patch",
                          "power-wsl-save.patch", "power-approved.patch"),
            }
            for name in patches.get(key, ()):
                git("-C", stage, "apply", "--", HEC / "patches" / name)
            directories = pin.get("mods", "mods")
            if isinstance(directories, str):
                directories = [directories]
            for directory in directories:
                mods = stage / directory
                for path in sorted(mods.rglob("*")):
                    if not path.is_file() or path.name in {"settings.json", "settings.example.json", ".gitignore"} or ".test." in path.name:
                        continue
                    relative = path.relative_to(mods)
                    if path.name in {"remote-run.js", "glance.js"}:
                        continue
                    data = path.read_bytes()
                    if path.suffix in {".js", ".mjs"}:
                        data = data.replace(b"@WSL_MACHINE@", json.dumps(machine).encode()).replace(b"@WSL_APP_ROOT@", json.dumps(str(app_home)).encode())
                    if path.name == "mod.json":
                        manifest = json.loads(data)
                        manifest["place"] = "none"
                        manifest.pop("palette", None)
                        data = (json.dumps(manifest, indent=2) + "\n").encode()
                    payload["mods/" + relative.as_posix()] = data
            for name in ("LICENSE", "NOTICE", "NOTICE.md"):
                if (stage / name).is_file():
                    payload[f"ixatu-capacity-licenses/{key}/{name}"] = (stage / name).read_bytes()
    # Existing core mods keep their runtime behavior; native checks never poll WSL.
    with tempfile.TemporaryDirectory(prefix="herdr-hec-check-") as temporary:
        stage = Path(temporary)
        for relative, data in payload.items():
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        for patch in sorted((HEC / "patches").glob("*-check.patch")):
            git("-C", stage, "apply", "--", patch)
        for patch in sorted((HEC / "patches").glob("*-check.patch")):
            key = patch.name.removesuffix("-check.patch")
            payload[f"mods/{key}/main.js"] = (stage / f"mods/{key}/main.js").read_bytes()
    for path in (HEC / "mods").rglob("*"):
        if path.is_file():
            data = path.read_bytes().replace(b"@WSL_MACHINE@", json.dumps(machine).encode()).replace(
                b"@WSL_APP_ROOT@", json.dumps(str(app_home)).encode())
            payload[path.relative_to(HEC).as_posix()] = data
    for path in (HEC / "layouts").glob("*.json"):
        payload["layouts/" + path.name] = path.read_bytes()
    for name in ("LICENSE-WSK", "NOTICE-WSK", "NOTICE.md", "reference.json"):
        payload["ixatu-capacity-licenses/hec/" + name] = (HEC / name).read_bytes()
    payload["ixatu-capacity-licenses/hec/sources.json"] = (ASSETS / "sources.json").read_bytes()
    return payload


def stage_native(app_home, baseline):
    """Copy only shipped code/types, never personal settings, state, keys or hooks."""
    if app_home.exists():
        raise ValueError("--stage-native needs a NEW disposable App Home")
    if app_home.is_relative_to(baseline) or baseline.is_relative_to(app_home):
        raise ValueError("stage must be separate from the native baseline")
    app_home.mkdir(mode=0o700, parents=True)
    native = ("agents", "changes", "confirm", "files", "help", "machine-add", "menu",
              "new-menu", "pane", "peek", "picker", "prompt", "sheet-pane", "sheet-side",
              "sheet-tabs", "spaces", "tabs", "terminals-bar", "terminals-pane", "toast",
              "win98", "workspace-chrome", "workspace-status", "worktree")
    for name in ("AGENTS.md", "herdr.d.ts", "gpui-kit.d.ts", "gpui-base.d.ts"):
        source = baseline / name
        if source.is_file() and not source.is_symlink():
            shutil.copyfile(source, app_home / name)
    for name in native:
        source = baseline / "mods" / name
        if not source.is_dir() or source.is_symlink():
            continue
        for path in source.rglob("*"):
            if path.is_file() and not path.is_symlink() and path.name not in {"settings.json", "settings.example.json"} and path.suffix in {".js", ".json", ".svg", ".png"}:
                target = app_home / path.relative_to(baseline)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    for name in ("claude.svg", "codex.svg", "cursor.svg", "terminal.svg"):
        source = baseline / "icons" / name
        if source.is_file() and not source.is_symlink():
            (app_home / "icons").mkdir(exist_ok=True)
            shutil.copyfile(source, app_home / "icons" / name)
    native_hashes = {path.relative_to(app_home).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in app_home.rglob("*") if path.is_file()}
    (app_home / ".native-baseline.json").write_text(json.dumps(native_hashes, indent=2) + "\n")
    (app_home / ".ixatu-hec-stage").write_text("disposable native App 0.1.20 baseline\n")
    (app_home / "settings.json").write_text('{"telemetry":false}\n')
    (app_home / "shared.json").write_text('{"layout":"capacity"}\n')
    (app_home / "keys.json").write_bytes((HEC / "stage-keys.json").read_bytes())


def rollback(app_home, backup, apply=False):
    """Refuse drift in the entire manifest before restoring any profile bytes."""
    manifest = backup / "manifest.json"
    if any(p.is_symlink() for p in (manifest, *manifest.parents)):
        raise ValueError("symlink backup manifest")
    record = json.loads(manifest.read_text())
    if record["app_home"] != str(app_home):
        raise ValueError("backup belongs to another App Home")
    pending = []
    for relative, item in record["files"].items():
        part = PurePosixPath(relative)
        if part.is_absolute() or ".." in part.parts or "\\" in relative:
            raise ValueError("unsafe backup entry")
        target = app_home / relative
        saved = backup / relative
        if any(p.is_symlink() for p in (target, *target.parents, saved, *saved.parents)):
            raise ValueError("symlink rollback path")
        data = saved.read_bytes() if item["existed"] else None
        old_hash = hashlib.sha256(data).hexdigest() if data is not None else None
        if item.get("original_sha256", old_hash) != old_hash:
            raise ValueError(f"backup drift: {relative}")
        current_hash = hashlib.sha256(target.read_bytes()).hexdigest() if target.exists() else None
        if current_hash == old_hash:
            continue  # Not yet applied, or already restored on a previous attempt.
        if current_hash != item["installed_sha256"]:
            raise ValueError(f"rollback drift: {relative}")
        pending.append((target, data, item.get("mode", 0o600)))
    print(f"Rollback: {len(pending)} assets; {'apply' if apply else 'preview'}")
    if apply:
        for target, data, mode in pending:
            if data is None:
                target.unlink()
            else:
                atomic_write(target, data, mode)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, help="directory of pinned public Git clones; otherwise fetch selected commits into temporary storage")
    parser.add_argument("--app-home", type=Path, required=True, help="Windows App Home as a WSL path")
    parser.add_argument("--machine", default="wsl")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path, help="new private backup directory, required on changed apply")
    parser.add_argument("--quota", action="store_true", help="enable bounded local quota snapshots for all three providers")
    parser.add_argument("--views", action="store_true", help="add adapted Metro, Omarchy and Over9k views")
    parser.add_argument("--hec", action="store_true", help="nine approved views in a disposable stage")
    parser.add_argument("--hec-live", action="store_true", help="opt in to managing the nine views and selector binding in an existing App Home")
    parser.add_argument("--stage-native", type=Path, help="copy allowlisted shipped code/types into a NEW stage; never copies private state")
    parser.add_argument("--rollback", type=Path, help="preview rollback from this backup; --apply restores after drift checks")
    args = parser.parse_args()
    app_home = args.app_home.expanduser().absolute()
    if any(p.is_symlink() for p in (app_home, *app_home.parents)):
        parser.error("symlink App Home path")
    app_home = app_home.resolve()
    apply = args.apply and os.environ.get("DRY_RUN", "0").lower() not in {"1", "true", "yes", "on"}
    if args.rollback:
        if args.stage_native or args.hec_live:
            parser.error("--rollback is separate from stage creation and --hec-live")
        rollback(app_home, args.rollback.expanduser().absolute(), apply)
        return
    if args.hec_live and (args.hec or args.views or args.stage_native):
        parser.error("--hec-live is separate from --hec, --views and --stage-native")
    if args.stage_native:
        if not args.hec or not apply or not args.backup or app_home.exists():
            parser.error("--stage-native requires --hec --apply --backup and a NEW disposable App Home")
    marker = app_home / ".ixatu-hec-stage"
    if args.hec and (args.views or (not args.stage_native and (marker.is_symlink() or not marker.is_file()))):
        parser.error("--hec needs a disposable stage; --views is separate")
    if args.hec_live and (marker.exists() or marker.is_symlink()):
        parser.error("use --hec for a disposable stage")
    if not args.stage_native and not app_home.is_dir():
        parser.error("App Home must exist; use a disposable directory for rehearsal")
    hec = args.hec or args.hec_live
    renderer = (lambda sources: render_hec(sources, app_home, args.machine)) if hec else (lambda sources: render(sources, app_home, args.machine, args.views))
    if args.sources is not None:
        payload = renderer(args.sources)
    else:
        with tempfile.TemporaryDirectory(prefix="herdr-capacity-sources-") as temporary:
            sources = Path(temporary)
            pins = selected_pins(args.views)
            if hec:
                all_pins = json.loads((ASSETS / "sources.json").read_text())
                pins.update({key: all_pins[key] for key in ("power", "t3", "board")})
            for key, pin in pins.items():
                repo = sources / key
                repo.mkdir()
                git("-C", repo, "init", "--bare", "--quiet")
                git("-C", repo, "fetch", "--quiet", "--depth=1", pin["url"], pin["revision"])
            payload = renderer(sources)
    if not args.quota and not hec:
        payload["mods/ixatu-quota/main.js"] = (ASSETS / "quota-disabled.js").read_bytes()
        del payload["mods/ixatu-quota/collect.py"]
    if args.stage_native:
        stage_native(app_home, args.stage_native.expanduser().resolve())
    if args.hec_live:
        payload["keys.json"] = hec_keys(app_home)
    converge(app_home, payload, apply, args.backup)
    if args.hec:
        print("HEC disposable stage; Capacity initial layout")
    else:
        print("Existing preferences retained. Select Capacity once using the native layout.switch command.")


if __name__ == "__main__":
    main()
