"""Disposable HEC rehearsal: no live profile, credentials, agents or network."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('hec_capacity', ROOT / 'scripts/herdr-capacity.py')
capacity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capacity)


class HealthTests(unittest.TestCase):
    def test_powershell_uses_path_then_standard_location_on_any_mounted_drive(self):
        spec = importlib.util.spec_from_file_location(
            'hec_storage', capacity.HEC / 'mods/ixatu-health/storage_health.py')
        storage = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(storage)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / 'd/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
            exe.parent.mkdir(parents=True)
            with patch.object(storage.shutil, 'which', return_value=None):
                self.assertIsNone(storage.find_powershell(root))
                exe.touch()
                self.assertEqual(storage.find_powershell(root), str(exe))
            with patch.object(storage.shutil, 'which', return_value='/synthetic/powershell.exe'):
                self.assertEqual(storage.find_powershell(root), '/synthetic/powershell.exe')
        with patch.dict(os.environ, {'WSL_DISTRO_NAME': 'Custom distro'}):
            self.assertEqual(storage.distro_name(), 'Custom distro')
        with patch.dict(os.environ, {'WSL_DISTRO_NAME': ''}):
            with patch.object(storage, 'observe', return_value='\\\\wsl.localhost\\Other distro\\'):
                self.assertEqual(storage.distro_name(), 'Other distro')
            with patch.object(storage, 'observe', return_value='C:\\'):
                self.assertEqual(storage.distro_name(), '')


class StageTests(unittest.TestCase):
    def test_native_baseline_never_reads_private_files_and_refuses_existing_stage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline, stage = root / 'native', root / 'stage'
            (baseline / 'mods/spaces').mkdir(parents=True)
            (baseline / 'mods/spaces/main.js').write_text('native code')
            (baseline / 'mods/spaces/settings.json').write_text('private')
            (baseline / 'settings.json').write_text('private')
            (baseline / 'keys.json').write_text('private')
            (baseline / 'shared.json').write_text('private')
            original = Path.read_bytes
            def guarded(path):
                if path.name in {'settings.json', 'keys.json', 'shared.json'} and path.is_relative_to(baseline):
                    raise AssertionError('private baseline read')
                return original(path)
            with patch.object(Path, 'read_bytes', guarded):
                capacity.stage_native(stage, baseline)
            self.assertEqual(json.loads((stage / 'settings.json').read_text()), {'telemetry': False})
            self.assertFalse((stage / 'mods/spaces/settings.json').exists())
            self.assertEqual(json.loads((stage / 'shared.json').read_text()), {'layout': 'capacity'})
            self.assertEqual(json.loads((stage / 'keys.json').read_text())['global']['ctrl-shift-l'], 'mod.open:ixatu-layouts')
            self.assertEqual(stage.stat().st_mode & 0o777, 0o700)
            with self.assertRaises(ValueError):
                capacity.stage_native(stage, baseline)

    def test_rollback_preflights_all_drift_and_preserves_unmanaged_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app, backup = root / 'app', root / 'backup'
            app.mkdir()
            (app / 'old').write_bytes(b'original')
            (app / 'settings.json').write_bytes(b'private settings sentinel')
            payload = {'old': b'changed', 'mods/new/main.js': b'new'}
            capacity.converge(app, payload, True, backup)
            capacity.converge(app, payload, True)  # No second backup needed: idempotent.
            (app / 'mods/new/main.js').write_bytes(b'later edit')
            with self.assertRaises(ValueError):
                capacity.rollback(app, backup, True)
            self.assertEqual((app / 'old').read_bytes(), b'changed')
            (app / 'mods/new/main.js').write_bytes(b'new')
            capacity.rollback(app, backup)
            self.assertEqual((app / 'old').read_bytes(), b'changed')
            capacity.rollback(app, backup, True)
            self.assertEqual((app / 'old').read_bytes(), b'original')
            self.assertFalse((app / 'mods/new/main.js').exists())
            self.assertEqual((app / 'settings.json').read_bytes(), b'private settings sentinel')

    def test_convergence_refuses_traversal_before_any_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'app'
            app.mkdir()
            with self.assertRaises(ValueError):
                capacity.converge(app, {'safe': b'x', '../escape': b'y'}, True, root / 'backup')
            self.assertFalse((app / 'safe').exists())
            self.assertFalse((root / 'backup').exists())

    def test_hec_refuses_unmarked_app_home(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch('sys.argv', ['capacity', '--hec', '--app-home', tmp]), self.assertRaises(SystemExit):
                capacity.main()

    def test_live_cli_merges_only_selector_and_rolls_back_exact_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, backup = Path(tmp) / 'app', Path(tmp) / 'backup'
            app.mkdir()
            keys = app / 'keys.json'
            original = b'{"global":{"a":"keep","ctrl-shift-l":"old"},"terminal":{"b":"keep"}}\n'
            keys.write_bytes(original)
            shared = app / 'shared.json'
            shared.write_bytes(b'private preference sentinel')
            cli = ['capacity', '--hec-live', '--app-home', str(app), '--sources', tmp]
            with patch.object(capacity, 'render_hec', return_value={'layouts/capacity.json': b'{}'}):
                with patch('sys.argv', [*cli, '--apply']), self.assertRaisesRegex(ValueError, 'backup'):
                    capacity.main()
                with patch('sys.argv', [*cli, '--apply']), patch.dict(os.environ, {'DRY_RUN': '1'}):
                    capacity.main()
                self.assertEqual(keys.read_bytes(), original)
                self.assertFalse((app / 'layouts').exists())
                with patch('sys.argv', [*cli, '--apply', '--backup', str(backup)]):
                    capacity.main()
                installed = keys.read_bytes()
                self.assertEqual(json.loads(installed), {
                    'global': {'a': 'keep', 'ctrl-shift-l': 'mod.open:ixatu-layouts'},
                    'terminal': {'b': 'keep'},
                    'layout:herdr-powertools': {'ctrl-shift-l': 'mod.open:ixatu-layouts'},
                })
                with patch('sys.argv', [*cli, '--apply']):
                    capacity.main()
                self.assertEqual(keys.read_bytes(), installed)
            with patch('sys.argv', ['capacity', '--app-home', str(app), '--rollback', str(backup), '--apply']):
                capacity.main()
                capacity.main()
            self.assertEqual(keys.read_bytes(), original)
            self.assertEqual(shared.read_bytes(), b'private preference sentinel')
            self.assertFalse((app / 'layouts/capacity.json').exists())

    def test_rollback_recovers_interrupted_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, backup = Path(tmp) / 'app', Path(tmp) / 'backup'
            app.mkdir()
            (app / 'old').write_bytes(b'old')
            write = capacity.atomic_write
            def interrupted(path, data, mode=0o600):
                if path == app / 'not-yet':
                    raise OSError('simulated interruption')
                return write(path, data, mode)
            with patch.object(capacity, 'atomic_write', interrupted), self.assertRaises(OSError):
                capacity.converge(app, {'old': b'changed', 'not-yet': b'new'}, True, backup)
            self.assertEqual((app / 'old').read_bytes(), b'changed')
            capacity.rollback(app, backup, True)
            self.assertEqual((app / 'old').read_bytes(), b'old')
            self.assertFalse((app / 'not-yet').exists())


@unittest.skipUnless(os.environ.get('HEC_TEST_SOURCES'), 'set HEC_TEST_SOURCES to audited pinned public clones')
class PinnedPayloadTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'node is needed for the isolated collector fixture')
    def test_collector_uses_only_synthetic_home_without_settings_state_or_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app, fixture = root / 'app', root / 'fixture'
            fixture.mkdir()
            sessions = fixture / '.codex/sessions'
            sessions.mkdir(parents=True)
            events = [
                {'type': 'session_meta', 'payload': {'id': 'synthetic', 'cwd': '/synthetic/project'}},
                {'type': 'turn_context', 'payload': {'model': 'gpt-6.2-sol'}},
                {'type': 'event_msg', 'timestamp': '2026-12-07T09:00:00Z', 'payload': {
                    'type': 'token_count', 'info': {'last_token_usage': {
                        'input_tokens': 100, 'cached_input_tokens': 20, 'output_tokens': 30},
                        'total_token_usage': {'total_tokens': 130}}}},
                {'type': 'response_item', 'payload': {'prompt': 'SYNTHETIC_PROMPT_MUST_NOT_LEAK'}},
            ]
            (sessions / 'session.jsonl').write_text('\n'.join(json.dumps(e, separators=(',', ':')) for e in events))
            payload = capacity.render_hec(Path(os.environ['HEC_TEST_SOURCES']), app, 'alternate-distro')
            collector = root / 'collect.mjs'
            collector.write_bytes(payload['mods/agent-usage/collect.mjs'])
            # Inject the home dependency inside this child only; never repurpose HOME.
            script = """
import os from 'node:os';
import fs from 'node:fs';
import {pathToFileURL} from 'node:url';
os.homedir = () => FIXTURE;
const read = fs.readFileSync;
let forbidden = false;
process.on('beforeExit', () => { if (forbidden) process.exitCode = 2; });
fs.readFileSync = (p, ...args) => {
  if (String(p).endsWith('settings.json') || String(p).endsWith('auth.json')) { forbidden = true; throw Error('forbidden private file'); }
  return read(p, ...args);
};
process.argv = ['node', COLLECTOR, '--home', '/forbidden', '--state', '/forbidden'];
await import(pathToFileURL(COLLECTOR));
""".replace('FIXTURE', json.dumps(str(fixture))).replace('COLLECTOR', json.dumps(str(collector)))
            result = subprocess.run(['node', '--input-type=module', '-'], input=script,
                                    capture_output=True, text=True, timeout=15, check=True)
            doc = json.loads(result.stdout)
            self.assertTrue(doc['rows'])
            self.assertEqual(doc['rows'][0]['agent'], 'codex')
            self.assertEqual(doc['rows'][0]['in'], 80)
            self.assertEqual(doc['rows'][0]['out'], 30)
            self.assertTrue(doc['rows'][0]['est'])
            self.assertNotIn('SYNTHETIC_PROMPT_MUST_NOT_LEAK', result.stdout)
            self.assertFalse((fixture / '.local').exists())

    def test_nine_views_dependencies_paths_and_repeat_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'app'
            app.mkdir()
            payload = capacity.render_hec(Path(os.environ['HEC_TEST_SOURCES']), app, 'alternate-distro')
            layouts = {p.removeprefix('layouts/').removesuffix('.json') for p in payload if p.startswith('layouts/')}
            self.assertEqual(layouts, set(capacity.HEC_VIEWS))
            self.assertFalse({'settings.json', 'keys.json', 'shared.json'} & payload.keys())
            self.assertFalse(any('remote-run' in p or p.startswith(('mods/opencode-', 'mods/spotify')) for p in payload))
            self.assertFalse(any(b'@WSL_' in data for data in payload.values()))
            health = payload['mods/ixatu-health/main.js']
            self.assertIn(json.dumps(str(app)).encode(), health)
            self.assertIn(b'"alternate-distro"', health)
            storage = payload['mods/ixatu-health/storage_health.py']
            for name in (b'WSL_DISTRO_NAME', b'IXATU-DC-Windows-v1', b'ixatu-wsl-mcp.service', b'ixatu-azure-mcp-pilot.service'):
                self.assertIn(name, storage)
            collector = payload['mods/agent-usage/collect.mjs']
            self.assertNotIn(b'function dockerCommand', collector)
            self.assertNotIn(b"readJson(path.join(home, '.config'", collector)
            self.assertNotIn(b"'codex-auto-review':", collector)
            self.assertIn(b'opt.devcontainers = false; opt.state = null;', collector)
            self.assertNotIn(b'runRemote', payload['mods/agent-usage/main.js'])
            self.assertIn(b'not spend', payload['mods/agent-usage/main.js'])
            native = {'workspace-chrome', 'workspace-status', 'spaces', 'agents', 'tabs', 'pane', 'files', 'changes'}
            def nodes(value):
                if isinstance(value, dict):
                    yield value
                    for v in value.values():
                        yield from nodes(v)
                elif isinstance(value, list):
                    for v in value:
                        yield from nodes(v)
            for name in layouts:
                value = json.loads(payload[f'layouts/{name}.json'])
                ids = [n['id'] for n in nodes(value) if 'id' in n]
                self.assertEqual(len(ids), len(set(ids)), name)
                for node in nodes(value):
                    mod = node.get('mod')
                    if mod:
                        self.assertTrue(mod in native or f'mods/{mod}/main.js' in payload, (name, mod))
            cap = json.loads(payload['layouts/capacity.json'])
            sizes = {n.get('id'): n.get('size') for n in nodes(cap)}
            self.assertEqual(sizes['history-graph'], sizes['work-body'])
            power = {n['id']: n for n in nodes(json.loads(payload['layouts/herdr-powertools.json'])) if 'id' in n}
            self.assertEqual(power['panel']['size'], {'weight': 27})
            self.assertEqual(power['main']['size'], {'weight': 73})
            self.assertEqual(power['main']['content']['tab'], 'active')
            self.assertFalse(any('terminal' in n.get('content', {}) for n in power.values()))
            for relative in ('editor-links/link.js', 'file-explorer/ops.js', 'git-panel/main.js',
                             'go-to-file/main.js', 'project-search/main.js', 'tabs-names/main.js'):
                mod = payload[f'mods/{relative}']
                self.assertIn(b'direction: "down"', mod, relative)
                self.assertIn(b'run("pane.zoom", { pane: zoomed.pane })', mod, relative)
            self.assertNotIn(b'run("pane.close"', payload['mods/tabs-names/main.js'])
            self.assertIn(b'Human attention', payload['mods/ixatu-attention/main.js'])
            self.assertIn(b'Project Kanban', payload['mods/ixatu-mission/main.js'])
            selector = payload['mods/ixatu-layouts/main.js'].decode()
            for name in layouts:
                self.assertEqual(selector.count('"' + name + '"'), 1)
            (app / 'settings.json').write_bytes(b'private sentinel')
            capacity.converge(app, payload, True, root / 'backup')
            before = {p: hashlib.sha256((app / p).read_bytes()).hexdigest() for p in payload}
            capacity.converge(app, payload, True)
            self.assertEqual(before, {p: hashlib.sha256((app / p).read_bytes()).hexdigest() for p in payload})
            capacity.rollback(app, root / 'backup', True)
            self.assertFalse(any((app / p).exists() for p in payload))
            self.assertEqual((app / 'settings.json').read_bytes(), b'private sentinel')


if __name__ == '__main__':
    unittest.main()
