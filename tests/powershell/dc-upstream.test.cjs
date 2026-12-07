// Regression against the actual pinned upstream files, not a reimplementation.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const { pathToFileURL } = require('node:url');
const { spawnSync } = require('node:child_process');
const manifest = require('../../config/dc-windows/artifacts.json');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dc-upstream-'));
(async () => {
  fs.writeFileSync(path.join(tmp, 'package.json'), '{"type":"module"}');
  for (const key of ['startupPatch', 'shellPatch', 'configPatch']) {
    const patch = manifest.dc[key];
    const input = fs.readFileSync(path.join(__dirname, '../fixtures/dc-windows/upstream', path.basename(patch.file)));
    assert.equal(crypto.createHash('sha256').update(input).digest('hex'), patch.originalSha256);
    const output = input.toString('utf8').replace(patch.remove, patch.replace);
    assert.equal(crypto.createHash('sha256').update(output).digest('hex'), patch.patchedSha256);
    fs.writeFileSync(path.join(tmp, path.basename(patch.file)), output);
  }
  const userHome = os.homedir();
  process.env.IXATU_DC_CONFIG_DIR = path.join(tmp, 'dc-data');
  const config = await import(pathToFileURL(path.join(tmp, 'config.js')).href);
  assert.equal(config.USER_HOME, userHome);
  assert.equal(config.CONFIG_FILE, path.join(tmp, 'dc-data/config.json'));
  const shell = await import(pathToFileURL(path.join(tmp, 'shell.js')).href);
  let ps;
  if (process.platform === 'win32') {
    ps = path.join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe');
  } else {
    ps = path.join(tmp, 'powershell.exe');
    fs.writeFileSync(ps, 'fixture-only');
    fs.chmodSync(ps, 0o700);
  }
  const selected = shell.getShellSpawnArgs(ps, '[Console]::Write($PSVersionTable.PSVersion.Major)');
  assert.equal(selected.executable, ps);
  assert.equal(selected.useShellOption, false);
  assert.deepEqual(selected.args.slice(0, 3), ['-NoProfile', '-NonInteractive', '-Command']);
  if (process.platform === 'win32') {
    const result = spawnSync(selected.executable, selected.args, { encoding: 'utf8', windowsHide: true });
    assert.ifError(result.error);
    assert.equal(result.status, 0);
    assert.equal(result.stdout, '5');
    console.log('PASS native absolute PowerShell selects PS5.1 without profiles');
  }
  console.log('PASS actual upstream private config, absolute shell selection and all exact patches');
})().catch(error => { console.error(error.message); process.exitCode = 1; })
  .finally(() => fs.rmSync(tmp, { recursive: true, force: true }));
