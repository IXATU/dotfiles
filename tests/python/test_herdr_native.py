"""Native App convergence uses synthetic homes and CLI replies only."""

import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("herdr_native", ROOT / "scripts/herdr-native.py")
native = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(native)


class NativeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.spaces = [{"name": "DevX", "folder": str(self.home)}]
        self.world = {"spaces": []}
        self.commands = []

    def app(self, app, *args):
        self.commands.append(args)
        if args == ("ls",):
            return self.world
        self.assertEqual(args[:2], ("do", "space.new"))
        payload = json.loads(args[2])
        self.assertFalse(payload["focus"])
        self.assertNotIn("argv", payload)
        self.world["spaces"].append(payload)
        return {"space": "wsl/sp1", "tab": "wsl/tb1", "terminal": "wsl/t1"}

    def test_exact_seven_spaces(self):
        config = json.loads((ROOT / "config/herdr/native-spaces.json").read_text())
        self.assertEqual([s["name"] for s in config], [
            "Tools", "Dotfiles", "DevX", "Operations", "BackOffice", "Market Data", "Billing",
        ])
        self.assertEqual(config[0]["folder"], "~")

    def test_apply_twice_creates_once_without_startup_commands(self):
        with patch.object(native, "app_json", self.app):
            native.converge("app.exe", "wsl", self.spaces, True)
            native.converge("app.exe", "wsl", self.spaces, True)
        self.assertEqual(len([c for c in self.commands if c[0] == "do"]), 1)

    def test_preview_does_not_mutate(self):
        with patch.object(native, "app_json", self.app):
            native.converge("app.exe", "wsl", self.spaces, False)
        self.assertEqual(self.commands, [("ls",)])
        self.assertEqual(self.world, {"spaces": []})

    def test_foreign_machine_space_is_preserved(self):
        self.world["spaces"] = [{"name": "DevX", "folder": str(self.home), "machine": "other"}]
        with patch.object(native, "app_json", self.app):
            native.converge("app.exe", "wsl", self.spaces, True)
        self.assertEqual(len(self.world["spaces"]), 2)

    def test_folder_conflict_and_duplicates_fail_without_creation(self):
        for spaces in [
            [{"name": "DevX", "machine": "wsl", "folder": "/other"}],
            [{"name": "DevX", "machine": "wsl", "folder": str(self.home)}] * 2,
        ]:
            self.world["spaces"] = spaces
            with patch.object(native, "app_json", self.app), self.assertRaises(ValueError):
                native.converge("app.exe", "wsl", self.spaces, True)
        self.assertTrue(all(c == ("ls",) for c in self.commands))

    def test_missing_folder_not_created(self):
        missing = self.home / "absent"
        with patch.object(native, "app_json", self.app):
            native.converge("app.exe", "wsl", [{"name": "missing", "folder": str(missing)}], True)
        self.assertFalse(missing.exists())
        self.assertEqual(self.commands, [("ls",)])

    def test_config_preserves_preferences_and_mode(self):
        path = self.home / "settings.json"
        path.write_text('{"font_size":17,"private":{"value":"synthetic"}}')
        path.chmod(0o600)
        before = path.read_bytes()
        native.merge_settings(self.home, False)
        self.assertEqual(path.read_bytes(), before)
        native.merge_settings(self.home, True)
        self.assertEqual(json.loads(path.read_text()), {
            "font_size": 17, "private": {"value": "synthetic"}, "telemetry": False,
        })
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(list(self.home.glob(".settings-dotfiles-*")), [])
        before = path.read_bytes()
        native.merge_settings(self.home, True)
        self.assertEqual(path.read_bytes(), before)

    def test_invalid_settings_and_symlink_are_untouched(self):
        path = self.home / "settings.json"
        path.write_text("invalid")
        with self.assertRaises(ValueError):
            native.merge_settings(self.home, True)
        self.assertEqual(path.read_text(), "invalid")
        path.unlink()
        target = self.home / "target"
        target.write_text("{}")
        path.symlink_to(target)
        with self.assertRaises(ValueError):
            native.merge_settings(self.home, True)
        self.assertEqual(target.read_text(), "{}")

    def test_cli_error_and_timeout_propagate(self):
        with patch.object(native, "run", return_value='{"error":"offline"}'):
            with self.assertRaises(ValueError):
                native.app_json("app.exe", "ls")
        with patch.object(native.subprocess, "run", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                native.run(["app.exe", "ls"])

    def test_dry_run_env_overrides_apply_and_propagates_app_home(self):
        config = self.home / "spaces.json"
        config.write_text(json.dumps(self.spaces))
        args = ["native", "--apply", "--configure", "--app", "app.exe",
                "--app-home", str(self.home), "--spaces", str(config)]
        with patch.dict(os.environ, {"DRY_RUN": "1", "WSLENV": "OTHER/u"}), \
             patch("sys.argv", args), patch.object(native, "app_json", return_value={}), \
             patch.object(native, "converge") as converge:
            native.main()
            self.assertFalse(converge.call_args.args[-1])
            self.assertEqual(os.environ["HERDR_APP_HOME"], str(self.home))
            self.assertEqual(os.environ["WSLENV"], "OTHER/u:HERDR_APP_HOME/p")
        self.assertFalse((self.home / "settings.json").exists())


if __name__ == "__main__":
    unittest.main()
