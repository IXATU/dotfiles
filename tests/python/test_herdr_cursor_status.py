"""Synthetic HOME only: Cursor Herdr OSC hook install and hooks.json merge."""

import importlib.util
import json
import os
import pty
import select
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "herdr_cursor_status", ROOT / "scripts/herdr-cursor-status.py"
)
status = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(status)


class CursorStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.cursor_dir = self.home / ".cursor"
        self.cursor_dir.mkdir()
        self.backup_dir = Path(self.temp.name) / "backup"
        self.script_path = self.cursor_dir / status.MANAGED_NAME

    def test_emit_script_noops_without_terminal_id(self):
        script = ROOT / "config/herdr/cursor-status/herdr-desktop-status.sh"
        proc = subprocess.run(
            ["sh", str(script), "idle"],
            env={},
            check=False,
            capture_output=True,
        )
        self.assertEqual(proc.returncode, 0)

    def test_detached_hook_reports_only_to_verified_core_pty(self):
        script = ROOT / "config/herdr/cursor-status/herdr-desktop-status.sh"
        master, slave = pty.openpty()
        worker = subprocess.Popen(["sleep", "10"], stdout=slave, env={**os.environ, "HC_TERMINAL_ID": "t123"})
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        def stop_worker():
            worker.terminate()
            worker.wait(timeout=3)
        self.addCleanup(stop_worker)
        bin_dir = self.home / "bin"
        bin_dir.mkdir()
        stub = bin_dir / "hc"
        record = {"address": "t123", "state": "live", "pid": worker.pid}
        stub.write_text("#!/bin/sh\nprintf '%s' '" + json.dumps(record) + "'\n")
        stub.chmod(0o700)
        env = {**os.environ, "PATH": str(bin_dir) + ":" + os.environ["PATH"], "HC_TERMINAL_ID": "t123"}
        subprocess.run(["sh", str(script), "working"], env=env, start_new_session=True, capture_output=True, check=True, timeout=5)
        self.assertTrue(select.select([master], [], [], 1)[0])
        self.assertEqual(os.read(master, 4096), b"\x1b]7501;state=working:app=cursor-agent\x1b\\")
        record["address"] = "t999"
        stub.write_text("#!/bin/sh\nprintf '%s' '" + json.dumps(record) + "'\n")
        subprocess.run(["sh", str(script), "idle"], env=env, start_new_session=True, capture_output=True, check=True, timeout=5)
        self.assertFalse(select.select([master], [], [], 0.1)[0])

    def test_preview_does_not_write(self):
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text(
            json.dumps(
                {
                    "version": 1,
                    "hooks": {
                        "sessionStart": [{"command": "echo legacy-start", "timeout": 2}],
                    },
                }
            )
        )
        status.converge(self.cursor_dir, False, None)
        self.assertFalse(self.script_path.exists())
        payload = json.loads(hooks.read_text())
        self.assertEqual(payload["hooks"]["sessionStart"][0]["command"], "echo legacy-start")

    def test_apply_appends_hooks_and_preserves_existing(self):
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text(
            json.dumps(
                {
                    "version": 1,
                    "custom": {"x": 1},
                    "hooks": {
                        "sessionStart": [{"command": "echo legacy-start", "timeout": 2}],
                        "beforeSubmitPrompt": [{"command": "echo user-prompt", "timeout": 2}],
                        "afterFileEdit": [{"command": "echo unrelated", "timeout": 2}],
                    },
                }
            )
        )
        status.converge(self.cursor_dir, True, self.backup_dir)
        self.assertTrue(self.script_path.exists())
        self.assertEqual(oct(self.script_path.stat().st_mode & 0o777), "0o755")
        payload = json.loads(hooks.read_text())
        self.assertEqual(payload["custom"], {"x": 1})
        self.assertEqual(payload["hooks"]["afterFileEdit"][0]["command"], "echo unrelated")
        self.assertEqual(payload["hooks"]["sessionStart"][0]["command"], "echo legacy-start")
        self.assertEqual(len(payload["hooks"]["sessionStart"]), 2)
        self.assertEqual(len(payload["hooks"]["beforeSubmitPrompt"]), 2)
        self.assertEqual(payload["hooks"]["beforeSubmitPrompt"][0]["command"], "echo user-prompt")

    def test_idempotent_apply(self):
        status.converge(self.cursor_dir, True, self.backup_dir)
        before_hooks = (self.cursor_dir / "hooks.json").read_bytes()
        before_script = self.script_path.read_bytes()
        status.converge(self.cursor_dir, True, self.backup_dir)
        self.assertEqual((self.cursor_dir / "hooks.json").read_bytes(), before_hooks)
        self.assertEqual(self.script_path.read_bytes(), before_script)

    def test_replaces_stale_managed_command(self):
        stale = f"sh {self.script_path} idle"
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text(
            json.dumps(
                {
                    "version": 1,
                    "hooks": {
                        "sessionStart": [{"command": stale, "timeout": 5}],
                    },
                }
            )
        )
        self.script_path.write_text("# stale\n")
        status.converge(self.cursor_dir, True, self.backup_dir)
        payload = json.loads(hooks.read_text())
        self.assertEqual(len(payload["hooks"]["sessionStart"]), 1)
        self.assertIn("idle", payload["hooks"]["sessionStart"][0]["command"])

    def test_backup_on_apply(self):
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text('{"version":1,"hooks":{}}')
        status.converge(self.cursor_dir, True, self.backup_dir)
        backups = list(self.backup_dir.glob("hooks.json.*"))
        self.assertGreaterEqual(len(backups), 1)

    def test_default_private_backup_on_apply(self):
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text('{"version":1,"hooks":{}}')
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}):
            status.converge(self.cursor_dir, True, None)
        state_dir = self.home / ".local/state/ixatu-herdr"
        backups = list(state_dir.glob("cursor-status-*/*"))
        self.assertTrue(backups)

    def test_malformed_hook_array_blocks_apply(self):
        hooks = self.cursor_dir / "hooks.json"
        hooks.write_text('{"version":1,"hooks":{"sessionStart":{"command":"bad"}}}')
        with self.assertRaises(ValueError):
            status.converge(self.cursor_dir, True, self.backup_dir)
        self.assertFalse(self.script_path.exists())

    def test_symlink_cursor_dir_refused(self):
        link = Path(self.temp.name) / "cursor-link"
        link.symlink_to(self.cursor_dir, target_is_directory=True)
        with self.assertRaises(ValueError):
            status.converge(link, True, self.backup_dir)


if __name__ == "__main__":
    unittest.main()