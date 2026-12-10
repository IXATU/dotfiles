// Offline gate for the actual patched, pinned Pipelines sources.
// Usage: node tests/fixtures/herdr-pipelines-pressure.mjs <applied-source-root>
import fs from 'node:fs';
import assert from 'node:assert/strict';
import path from 'node:path';
const stage = process.argv[2];
assert.ok(stage, 'Pass the root of the patched pinned source');
let active = 0, peak = 0, calls = 0;
async function measured(value) {
  active++; calls++; peak = Math.max(peak, active);
  await new Promise(resolve => setTimeout(resolve, 2));
  active--; return value;
}
const spaces = () => [...Array.from({ length: 8 }, (_, i) => ({ id: `s${i}`, machine: 'wsl', folder: `/repo${i}`, tabs: [], branch: 'feature' })), { id: 'win', machine: null, folder: 'C:\\', tabs: [] }];
const exec = async (cmd, args, opt) => {
  assert.equal(cmd, 'git'); assert.equal(opt.on, 'wsl'); assert.equal(opt.timeout, 5000);
  const n = opt.cwd.replace('/repo', '');
  return measured({ code: 0, stdout: args[0] === 'remote' ? `https://github.com/test/repo${n}.git` : args[0] === 'rev-parse' ? opt.cwd : 'origin/main' });
};
const parseRemote = url => ({ kind: 'github', host: 'github.com', path: url.replace('https://github.com/', '').replace('.git', '') });
const provider = { web: p => p.path, envs: async () => measured([{ env: 'prod', ref: 'main' }]), latest: async (p, ref) => measured({ status: 'success', ref }) };
const buildRows = () => ['main', 'feature', 'extra'].map(ref => ({ ref }));
const load = name => fs.readFileSync(path.join(stage, 'mods/pipelines', name), 'utf8').replaceAll('@WSL_MACHINE@', '"wsl"').replace(/^import .*;\n/gm, '').replace(/export default class /, 'class ').replace(/export (const|function|class) /g, '$1 ');
const Pipelines = new Function('View', 'spaces', 'panes', 'exec', 'parseRemote', 'PROVIDERS', 'buildRows', 'shared', `${load('main.js')}\nreturn Pipelines;`)(class {}, spaces, () => [], exec, parseRemote, { github: provider }, buildRows, () => undefined);
const result = await new Pipelines().collect({ projects: [] });
assert.equal(result.projects.length, 8);
assert.ok(result.projects.every(p => p.rows.length === 3 && p.rows.every(r => r.p.status === 'success')));
assert.equal(peak, 2); assert.equal(active, 0);
console.log(`PASS pipeline refresh: ${calls} simulated operations, peak ${peak}, all projects and rows retained`);
active = 0; peak = 0; calls = 0;
const github = new Function('readTextFile', 'exec', `${load('providers.js')}\nreturn github;`)(() => {}, () => {});
github.api = async (_p, endpoint) => measured(endpoint.startsWith('/deployments?') ? Array.from({ length: 6 }, (_, i) => ({ id: i + 1, environment: `env${i}`, ref: 'main', transient_environment: false, production_environment: false })) : [{ environment_url: 'https://example.test' }]);
const envs = await github.envs({});
assert.equal(peak, 1); assert.ok(envs.length > 1 && envs.every(e => e.url === 'https://example.test'));
console.log(`PASS GitHub environment lookup: ${envs.length} environments, peak ${peak}`);
