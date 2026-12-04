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


def selected_pins(views):
    pins = json.loads((ASSETS / "sources.json").read_text())
    return {key: pin for key, pin in pins.items() if views or not pin.get("view")}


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
    parser.add_argument("--quota", action="store_true", help="enable bounded local quota snapshots for all three providers")
    parser.add_argument("--views", action="store_true", help="add adapted Metro, Omarchy and Over9k views")
    args = parser.parse_args()
    app_home = args.app_home.expanduser().resolve()
    if not app_home.is_dir():
        parser.error("App Home must exist; use a disposable directory for rehearsal")
    if args.sources is not None:
        payload = render(args.sources, app_home, args.machine, args.views)
    else:
        with tempfile.TemporaryDirectory(prefix="herdr-capacity-sources-") as temporary:
            sources = Path(temporary)
            for key, pin in selected_pins(args.views).items():
                repo = sources / key
                repo.mkdir()
                git("-C", repo, "init", "--bare", "--quiet")
                git("-C", repo, "fetch", "--quiet", "--depth=1", pin["url"], pin["revision"])
            payload = render(sources, app_home, args.machine, args.views)
    if not args.quota:
        payload["mods/ixatu-quota/main.js"] = (ASSETS / "quota-disabled.js").read_bytes()
        del payload["mods/ixatu-quota/collect.py"]
    apply = args.apply and os.environ.get("DRY_RUN", "0").lower() not in {"1", "true", "yes", "on"}
    converge(app_home, payload, apply, args.backup)
    print("Select Capacity manually after checking the staged mods; existing layout stays selected")


if __name__ == "__main__":
    main()
