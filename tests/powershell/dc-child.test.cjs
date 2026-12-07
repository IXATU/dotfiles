// Execute the real wrapper against a synthetic DC entrypoint, never the real MCP.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'dc-child-test-'));
try {
  fs.writeFileSync(path.join(tmp, 'package.json'), '{"type":"commonjs"}');
  fs.mkdirSync(path.join(tmp, 'control'));
  fs.copyFileSync(path.join(__dirname, '../../scripts/dc/windows/dc-child.cjs'), path.join(tmp, 'control/dc-child.cjs'));
  fs.copyFileSync(path.join(__dirname, '../../config/dc-windows/environment.json'), path.join(tmp, 'control/environment.json'));
  const dc = path.join(tmp, 'runtime/dc/node_modules/@wonderwhy-er/desktop-commander/dist');
  fs.mkdirSync(dc, { recursive: true });
  fs.writeFileSync(path.join(dc, 'index.js'), `
    const assert = require('node:assert/strict');
    assert.equal(process.env.IXATU_DC_WINDOWS_KEY, undefined);
    assert.equal(process.env.CONTROL_PLANE_API_KEY, undefined);
    assert.equal(process.env.DESKTOP_COMMANDER_DISABLE_TELEMETRY, '1');
    assert.equal(process.env.USERPROFILE, 'C:/Users/Fixture');
    assert.equal(process.env.APPDATA, 'C:/Users/Fixture/AppData/Roaming');
    assert.equal(process.env.LOCALAPPDATA, 'C:/Users/Fixture/AppData/Local');
    assert.equal(process.env.HOME, 'C:/Users/Fixture');
    assert.equal(process.env.OneDriveCommercial, 'C:/Users/Fixture/OneDrive - Example');
    assert.ok(process.env.PATH.includes('fixture-installed-tools'));
    assert.equal(process.env.EXISTING_FAKE_SECRET, undefined);
    assert.ok(process.env.IXATU_DC_CONFIG_DIR.endsWith('dc-data'));
    assert.ok(process.argv.includes('--no-onboarding'));
    console.log('fixture-ok');
  `);
  const result = spawnSync(process.execPath, [path.join(tmp, 'control/dc-child.cjs')], {
    encoding: 'utf8', env: {
      PATH: process.env.PATH + path.delimiter + 'fixture-installed-tools',
      USERPROFILE: 'C:/Users/Fixture', HOME: 'C:/Users/Fixture',
      APPDATA: 'C:/Users/Fixture/AppData/Roaming', LOCALAPPDATA: 'C:/Users/Fixture/AppData/Local',
      OneDriveCommercial: 'C:/Users/Fixture/OneDrive - Example',
      IXATU_DC_WINDOWS_KEY: 'synthetic-fixture', CONTROL_PLANE_API_KEY: 'synthetic-fixture',
      EXISTING_FAKE_SECRET: 'synthetic-fixture',
    },
  });
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || 'Wrapper fixture failed before entrypoint');
  assert.equal(result.stdout.trim(), 'fixture-ok');
  assert.equal(result.stderr, '');
  console.log('PASS DC wrapper: real Windows paths/PATH, private config, no credentials, stdio');
} finally { fs.rmSync(tmp, { recursive: true, force: true }); }
