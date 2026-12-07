// Offline capability gate: no DC server import, network, credentials or host writes.
const path = require('node:path');
const fs = require('node:fs');
const { pathToFileURL } = require('node:url');
const { spawnSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');
const dc = path.join(root, 'runtime', 'dc', 'node_modules');
const expected = require('./artifacts.json');
let phase = 'NODE_VERSION';
(async () => {
  if (process.versions.node !== expected.node.version) throw Error();
  phase = 'PRIVATE_DC_CONFIG';
  process.env.IXATU_DC_CONFIG_DIR = path.join(root, 'dc-data');
  const config = await import(pathToFileURL(path.join(dc, '@wonderwhy-er/desktop-commander/dist/config.js')).href);
  if (config.USER_HOME !== require('node:os').homedir() || path.dirname(config.CONFIG_FILE) !== process.env.IXATU_DC_CONFIG_DIR) throw Error();
  phase = 'RIPGREP_OPTIONAL_PACKAGE';
  const { rgPath } = await import(pathToFileURL(path.join(dc, '@vscode/ripgrep/lib/index.js')).href);
  if (!fs.existsSync(rgPath)) throw Error();
  const search = spawnSync(rgPath, ['--fixed-strings', 'ixatu-search-fixture'], {
    input: 'before\nixatu-search-fixture\nafter\n', encoding: 'utf8', windowsHide: true,
  });
  if (search.error || search.status !== 0 || search.stdout.trim() !== 'ixatu-search-fixture') throw Error();
  phase = 'ABSOLUTE_POWERSHELL_SELECTION';
  const shell = await import(pathToFileURL(path.join(dc, '@wonderwhy-er/desktop-commander/dist/utils/shell.js')).href);
  const ps = path.join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe');
  const selected = shell.getShellSpawnArgs(ps, 'if ($PSVersionTable.PSVersion.Major -ne 5) {exit 17}; [Console]::Write("PS51_OK")');
  if (selected.executable !== ps || selected.useShellOption !== false || !selected.args.includes('-NoProfile')) throw Error();
  const result = spawnSync(selected.executable, selected.args, { encoding: 'utf8', windowsHide: true });
  if (result.error || result.status !== 0 || result.stdout !== 'PS51_OK') throw Error();
  console.log('DC_VERIFY_OK_NODE_CONFIG_RIPGREP_PS51');
})().catch(() => {
  // Only a fixed phase label, never an exception or subprocess output.
  console.error('DC_VERIFY_FAILED_' + phase);
  process.exitCode = 1;
});
