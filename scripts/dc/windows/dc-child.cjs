// Invoked only by tunnel-client's stdio supervisor. No installer/setup command.
const path = require('node:path');
const { pathToFileURL } = require('node:url');
const root = path.resolve(__dirname, '..');
// Keep real Windows metadata and PATH. Never load DC with the tunnel key or
// unrelated inherited auth/config variables. Names are inspected; values of
// rejected variables are never read. The parent applies the same allowlist.
const allowed = new Set(require('./environment.json').map(name => name.toUpperCase()));
for (const name of Object.keys(process.env)) {
  if (!allowed.has(name.toUpperCase())) delete process.env[name];
}
// This is our explicit, hash-pinned config.js extension, not an upstream option.
process.env.IXATU_DC_CONFIG_DIR = path.join(root, 'dc-data');
process.env.DESKTOP_COMMANDER_DISABLE_TELEMETRY = '1';
process.env.PATH = path.dirname(process.execPath) + path.delimiter + (process.env.PATH || '');
process.argv = [process.execPath, path.join(root, 'runtime', 'dc', 'node_modules', '@wonderwhy-er', 'desktop-commander', 'dist', 'index.js'), '--no-onboarding'];
import(pathToFileURL(process.argv[1]).href).catch(error => {
  const code = ['ERR_MODULE_NOT_FOUND', 'MODULE_NOT_FOUND', 'ERR_INVALID_PACKAGE_CONFIG', 'EACCES', 'EPERM', 'ERR_ASSERTION'].includes(error.code)
    ? error.code : 'IMPORT_FAILED';
  console.error('DC_CHILD_' + code); // Fixed enum only; never exception text/stack.
  process.exitCode = 1;
});
