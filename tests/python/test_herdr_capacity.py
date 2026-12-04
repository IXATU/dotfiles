"""Synthetic quota metadata and profile convergence tests; no auth or network."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


def load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'herdr-{name}.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


quota = load('quota')
capacity = load('capacity')


class QuotaTests(unittest.TestCase):
    def test_available_then_stale_without_leaking_event_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            now = 1796379000
            event = {'type': 'event_msg', 'timestamp': datetime.fromtimestamp(now - 30, timezone.utc).isoformat(), 'payload': {'type': 'token_count', 'rate_limits': {'primary': {'used_percent': 16, 'window_minutes': 300, 'resets_at': now + 1000}}, 'synthetic_private': 'must-not-leak'}}
            (root / 'session.jsonl').write_text('invalid\n' + json.dumps(event) + '\n')
            result = quota.collect(root, now)
            self.assertEqual(result['codex']['primary']['used_percent'], 16)
            self.assertEqual(result['codex']['primary']['resets_in_seconds'], 1000)
            self.assertEqual(result['cursor']['status'], 'unavailable')
            self.assertEqual(result['claude']['status'], 'unavailable')
            self.assertNotIn('must-not-leak', json.dumps(result))
            last = quota.collect(root, now + 901)
            self.assertEqual(last['codex']['primary']['status'], 'stale')
            self.assertEqual(last['codex']['primary']['used_percent'], 16)
            expired = quota.collect(root, now + 1001)
            self.assertEqual(expired['codex']['primary']['status'], 'stale')
            self.assertNotIn('used_percent', expired['codex']['primary'])

    def test_missing_and_invalid_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'bad.jsonl').write_text('{bad}\n')
            self.assertEqual(quota.collect(root)['codex']['status'], 'unavailable')


class ProfileTests(unittest.TestCase):
    def test_preview_backup_and_repeat_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'app'
            app.mkdir()
            (app / 'layout.json').write_bytes(b'old')
            (app / 'settings.json').write_bytes(b'private')
            payload = {'layout.json': b'new', 'mods/test/main.js': b'safe'}
            backup = root / 'backup'
            capacity.converge(app, payload, False, backup)
            self.assertFalse(backup.exists())
            self.assertEqual((app / 'layout.json').read_bytes(), b'old')
            capacity.converge(app, payload, True, backup)
            self.assertEqual((backup / 'layout.json').read_bytes(), b'old')
            self.assertEqual((app / 'settings.json').read_bytes(), b'private')
            self.assertEqual((app / 'mods/test/main.js').read_bytes(), b'safe')
            self.assertTrue((backup / 'manifest.json').exists())
            capacity.converge(app, payload, True)

    def test_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'app'
            app.mkdir()
            (app / 'link').symlink_to(root)
            with self.assertRaises(ValueError):
                capacity.converge(app, {'link/file': b'no'}, True, root / 'backup')
            self.assertFalse((root / 'file').exists())


class PolishTests(unittest.TestCase):
    def test_views_are_opt_in(self):
        self.assertEqual(set(capacity.selected_pins(False)), {"git-graph", "ci-dash", "pipelines", "monitor"})
        self.assertEqual(set(capacity.selected_pins(True)) - set(capacity.selected_pins(False)), {"metro", "omarchy", "over9k"})

    def test_auth_status_only_returns_boolean(self):
        from subprocess import CompletedProcess
        with patch.object(quota.subprocess, "run", return_value=CompletedProcess([], 0, '{"loggedIn":true,"private":"synthetic"}', '')):
            self.assertIs(quota.provider_auth(["claude", "auth", "status"], "loggedIn"), True)
        with patch.object(quota.subprocess, "run", return_value=CompletedProcess([], 0, '{"loggedIn":"yes"}', '')):
            self.assertIsNone(quota.provider_auth(["claude"], "loggedIn"))


class ClaudeQuotaTests(unittest.TestCase):
    def test_only_documented_windows_are_cached_and_expire(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'quota.json'
            now = 1796379000
            payload = {"rate_limits": {"five_hour": {"used_percentage": 0, "resets_at": now + 300}, "seven_day": {"used_percentage": 23.5, "resets_at": now + 2000}, "spend_limit": {"used_percentage": 12}}, "session_id": "synthetic-private", "prompt": "do not persist"}
            quota.capture_claude(payload, cache, now)
            self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('synthetic-private', cache.read_text())
            self.assertNotIn('spend_limit', cache.read_text())
            snapshot = quota.read_claude(cache, now)
            self.assertEqual(snapshot['primary']['used_percent'], 0)
            self.assertEqual(snapshot['secondary']['used_percent'], 23.5)
            self.assertEqual(quota.read_claude(cache, now + 301)['primary']['status'], 'stale')
            last = quota.read_claude(cache, now + 901)
            self.assertEqual(last['status'], 'stale')
            self.assertNotIn('used_percent', last['primary'])
            self.assertEqual(last['secondary']['used_percent'], 23.5)
            self.assertNotIn('used_percent', quota.read_claude(cache, now + 2001)['secondary'])

    def test_missing_and_invalid_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'quota.json'
            self.assertEqual(quota.capture_claude({"rate_limits": {"five_hour": {"used_percentage": -1, "resets_at": 10}}}, cache), {})
            self.assertFalse(cache.exists())
            self.assertEqual(quota.read_claude(cache), {"status": "unavailable"})

    def test_statusline_preview_apply_repeat_and_custom_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            settings = Path(tmp) / 'settings.json'
            script = Path(tmp) / 'collect script.py'
            settings.write_text('{"other": true}')
            quota.configure_claude(settings, False, script)
            self.assertNotIn('statusLine', json.loads(settings.read_text()))
            quota.configure_claude(settings, True, script)
            installed = settings.read_bytes()
            self.assertTrue(json.loads(installed)['other'])
            self.assertIn('--claude-statusline', json.loads(installed)['statusLine']['command'])
            quota.configure_claude(settings, True, script)
            self.assertEqual(settings.read_bytes(), installed)
            settings.write_text('{"statusLine": {"type": "command", "command": "custom"}}')
            with self.assertRaises(ValueError):
                quota.configure_claude(settings, True, script)
            self.assertEqual(json.loads(settings.read_text())['statusLine']['command'], 'custom')


class CursorQuotaTests(unittest.TestCase):
    panel = ("Usage \u2022 Team                                     Resets Dec 6\n"
             " Monthly plan and on-demand usage\n"
             " Category        Current             Usage\n"
             " Included        9% used             █████░░░\n"
             "   Auto          0% used             ░░░░░░░░\n"
             "   API           9% used             █████░░░\n"
             " On-Demand       $0                  ━━━━━━━━━\n"
             " No personal limit\n Esc to close\n")

    def test_parse_official_panel_and_ansi(self):
        raw = ("\x1b[32m" + self.panel + "\x1b[0m").encode()
        w = quota.parse_cursor_usage(quota.terminal_text(raw))
        self.assertEqual(w, {"status": "available", "used_percent": 9.0, "cycle_label": "month", "reset_label": "Dec 6"})
        self.assertEqual(quota.parse_cursor_usage(self.panel.replace("Monthly", "Weekly"))["cycle_label"], "week")
        self.assertEqual(quota.parse_cursor_usage(self.panel.replace("9% used", "0% used"))["used_percent"], 0)
        for invalid in (self.panel.replace("Included", "Unknown"), self.panel.replace("9% used", "101% used"), self.panel.replace("Dec 6", "Feb 31"), "context usage 9% used", self.panel.replace("Monthly plan and on-demand usage", "Usage stats")):
            self.assertIsNone(quota.parse_cursor_usage(invalid))

    def test_scope_and_refresh_interval_and_stale(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'quota.json'
            now = datetime(2026, 12, 4, 12).timestamp()
            with patch.object(quota, 'cursor_usage', return_value=quota.parse_cursor_usage(self.panel)) as get:
                self.assertEqual(quota.read_cursor('scope-a', cache, now)['primary']['used_percent'], 9)
                self.assertEqual(quota.read_cursor('scope-a', cache, now + 60)['status'], 'available')
                self.assertEqual(get.call_count, 1)
                self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
                get.return_value = None
                self.assertEqual(quota.read_cursor('scope-a', cache, now + 601)['status'], 'available')
                self.assertEqual(quota.read_cursor('scope-a', cache, now + 901)['status'], 'stale')
                self.assertEqual(get.call_count, 2)
                self.assertEqual(quota.read_cursor('scope-b', cache, now + 902)['status'], 'unavailable')
                self.assertEqual(get.call_count, 3)
                self.assertEqual(quota.read_cursor('scope-b', cache, now + 903)['status'], 'unavailable')
                self.assertEqual(get.call_count, 3)
                self.assertNotIn('used_percent', cache.read_text())

    def test_refresh_failure_and_reset_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp) / 'quota.json'
            now = datetime(2026, 12, 5, 23, 59).timestamp()
            with patch.object(quota, 'cursor_usage', return_value=quota.parse_cursor_usage(self.panel)) as get:
                self.assertEqual(quota.read_cursor('scope-a', cache, now)['status'], 'available')
                self.assertEqual(quota.read_cursor('scope-a', cache, now + 120)['status'], 'stale')
                self.assertEqual(get.call_count, 1)
                self.assertEqual(quota.read_cursor('scope-a', cache, now + 120, refresh=True)['status'], 'available')
                self.assertEqual(get.call_count, 2)

    def test_identity_discards_private_status_fields(self):
        from subprocess import CompletedProcess
        raw = json.dumps({'isAuthenticated': True, 'userInfo': {'userId': 12, 'teamId': 34, 'email': 'private@example.test'}, 'accessToken': 'synthetic'})
        with patch.object(quota.subprocess, 'run', return_value=CompletedProcess([], 0, raw, '')):
            auth, scope = quota.cursor_identity()
            self.assertIs(auth, True)
            self.assertEqual(len(scope), 64)
            self.assertNotIn('private', scope)
            self.assertNotIn('synthetic', scope)
        with patch.object(quota.subprocess, 'run', return_value=CompletedProcess([], 0, '{"isAuthenticated":false}', '')):
            self.assertEqual(quota.cursor_identity(), (False, None))

    def test_workspace_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp) / 'scratch'
            workspace.mkdir(mode=0o700)
            (workspace / 'not-empty').write_text('synthetic')
            with patch.object(quota.subprocess, 'Popen') as process:
                with self.assertRaises(ValueError):
                    quota.cursor_usage(workspace)
                process.assert_not_called()


if __name__ == '__main__':
    unittest.main()
