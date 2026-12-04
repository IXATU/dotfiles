"""Synthetic quota metadata and profile convergence tests; no auth or network."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest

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


if __name__ == '__main__':
    unittest.main()
