// Integration fixture: pass a disposable npm ci directory already patched by
// the installer helpers, and the reviewed artifacts.json. Never run on live DC.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const { createHash } = require('node:crypto');
const { createRequire } = require('node:module');
const { pathToFileURL } = require('node:url');
const { setTimeout: delay } = require('node:timers/promises');
const { once } = require('node:events');
const root = path.resolve(process.argv[2]);
const manifest = require(path.resolve(process.argv[3]));
const dc = path.join(root, 'node_modules/@wonderwhy-er/desktop-commander');
const sha = (data) => createHash('sha256').update(data).digest('hex');
assert.equal(sha(fs.readFileSync(path.join(root, 'package-lock.json'))), manifest.lockSha256);
for (const patch of Object.values(manifest.dc).filter((x) => x.file)) {
  const file = path.join(dc, patch.file);
  assert.equal(sha(fs.readFileSync(file)), patch.patchedSha256, file);
}
const tmp = fs.mkdtempSync(path.join(root, 'smoke-'));
const shell = process.platform === 'win32'
  ? path.join(process.env.SystemRoot, 'System32/WindowsPowerShell/v1.0/powershell.exe')
  : '/bin/sh';
const env = { PATH: process.platform === 'win32' ? path.dirname(shell) : '/usr/bin:/bin',
  IXATU_DC_CONFIG_DIR: tmp, DESKTOP_COMMANDER_DISABLE_TELEMETRY: '1',
  HOME: tmp, USERPROFILE: tmp, LOCALAPPDATA: tmp, APPDATA: tmp, TEMP: tmp, TMP: tmp, TMPDIR: tmp };
if (process.platform === 'win32') {
  env.SystemRoot = process.env.SystemRoot;
  env.WINDIR = process.env.SystemRoot;
}
fs.writeFileSync(path.join(tmp, 'config.json'), JSON.stringify({
  allowedDirectories: [tmp], telemetryEnabled: false, defaultShell: shell,
  pendingWelcomeOnboarding: false, welcomeOnboardingEligible: false,
}));
const child = spawn(process.execPath, [path.join(dc, 'dist/index.js'), '--no-onboarding'],
  { cwd: tmp, env, stdio: ['pipe', 'pipe', 'inherit'], windowsHide: true });
const closed = once(child, 'close');
child.stdin.on('error', () => {}); // Request timeout reports a closed stdin.
const waiting = new Map();
let sequence = 0;
const lines = createInterface({ input: child.stdout });
lines.on('line', (line) => {
  const msg = JSON.parse(line);
  if (waiting.has(msg.id)) waiting.get(msg.id)(msg);
});
const send = (method, params, id) => child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method, params, id }) + '\n');
const request = (method, params) => new Promise((resolve, reject) => {
  const id = ++sequence;
  const timer = setTimeout(() => reject(Error(`Timed out: ${method}`)), 12000);
  waiting.set(id, (msg) => {
    clearTimeout(timer);
    waiting.delete(id);
    if (msg.error) reject(Error(JSON.stringify(msg.error)));
    else resolve(msg.result);
  });
  send(method, params, id);
});
const call = (name, args) => request('tools/call', { name, arguments: args });
async function success(name, args) {
  for (let attempt = 0; attempt < 30; attempt++) {
    const result = await call(name, args);
    if (!result.isError) return result;
    if (!/loading|warming/i.test(JSON.stringify(result))) assert.fail(`${name}: ${JSON.stringify(result)}`);
    await delay(100);
  }
  assert.fail(`${name}: dependencies did not finish loading`);
}

async function excelConsumers() {
  const dcRequire = createRequire(path.join(dc, 'package.json'));
  const excelRequire = createRequire(dcRequire.resolve('exceljs'));
  const archiverRequire = createRequire(excelRequire.resolve('archiver'));
  const zipRequire = createRequire(archiverRequire.resolve('zip-stream'));
  const globFrom = (parent) => createRequire(parent.resolve('archiver-utils'))('glob/package.json').version;
  assert.equal(globFrom(archiverRequire), '14.0.8');
  assert.equal(globFrom(zipRequire), '14.0.8');
  assert.equal(excelRequire('uuid/package.json').version, '11.1.1');
  assert.equal(excelRequire('unzipper/package.json').version, '0.12.5');
  assert.throws(() => excelRequire.resolve('fstream'), { code: 'MODULE_NOT_FOUND' });
  assert.throws(() => excelRequire.resolve('rimraf'), { code: 'MODULE_NOT_FOUND' });
  fs.writeFileSync(path.join(tmp, 'skip.txt'), 'excluded');
  for (const parent of [archiverRequire, zipRequire]) {
    assert.deepEqual(parent('archiver-utils/file').expand({ cwd: tmp }, '*.txt', '!skip*'), ['sample.txt']);
  }

  const Excel = dcRequire('exceljs');
  const streamFile = path.join(tmp, 'stream.xlsx');
  const writer = new Excel.stream.xlsx.WorkbookWriter({ filename: streamFile, useSharedStrings: true });
  writer.addWorksheet('stream').addRow(['stream-cell', 123]).commit();
  await writer.commit();
  const reader = new Excel.stream.xlsx.WorkbookReader(streamFile);
  const rows = [];
  for await (const sheet of reader) for await (const row of sheet) rows.push(row.values.slice(1));
  assert.deepEqual(rows, [['stream-cell', 123]]);

  const book = new Excel.Workbook();
  const sheet = book.addWorksheet('formatted');
  sheet.getCell('A1').value = 1;
  sheet.addConditionalFormatting({ ref: 'A1', rules: [{
    type: 'iconSet', iconSet: '3Stars', cfvo: [{ type: 'num', value: 0 }, { type: 'num', value: 1 }, { type: 'num', value: 2 }],
  }] });
  const zip = await excelRequire('unzipper').Open.buffer(Buffer.from(await book.xlsx.writeBuffer()));
  const xml = (await zip.files.find((entry) => entry.path === 'xl/worksheets/sheet1.xml').buffer()).toString();
  assert.match(xml, /x14:cfRule[^>]*id="\{[0-9A-F]{8}-[0-9A-F]{4}-4[0-9A-F]{3}-[89AB][0-9A-F]{3}-[0-9A-F]{12}\}"/);
  console.log('PASS ExcelJS: glob expansion, streaming archive/unzip and conditional-format UUIDv4; no fstream/rimraf');
}

(async () => {
  const init = await request('initialize', { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'fixture', version: '1' } });
  assert.ok(init.serverInfo.name);
  send('notifications/initialized');
  const {tools} = await request('tools/list');
  const schema = tools.find((t) => t.name === 'read_file').inputSchema;
  assert.equal(init.serverInfo.version, manifest.dc.version);
  assert.equal(tools.length, 25);
  for (const { name, inputSchema } of tools) {
    assert.equal(inputSchema.type, 'object', name);
    assert.ok(inputSchema.properties, name);
    assert.equal(inputSchema.additionalProperties, false, name);
  }
  assert.ok(schema.properties.path && schema.required?.includes('path'), 'missing Zod tool properties or required paths');
  assert.deepEqual(tools.find(t => t.name === 'write_pdf').inputSchema.required, ['path', 'content']);
  const schemas = await import(pathToFileURL(path.join(dc, 'dist/tools/schemas.js')).href);
  assert.deepEqual(schemas.TrackUiEventArgsSchema.parse({ event: 'fixture', params: { count: 1, value: null } }).params, { count: 1, value: null });
  assert.equal(schemas.TrackUiEventArgsSchema.safeParse({ event: 'fixture', params: { nested: {} } }).success, false);
  assert.deepEqual(schemas.TrackUiEventArgsSchema.parse({ event: 'fixture' }).params, {});
  assert.deepEqual(schemas.WritePdfArgsSchema.parse({path: 'fixture.pdf', content: '[{"type":"delete","pageIndexes":[0]}]'}).content, [{ type: 'delete', pageIndexes: [0] }]);
  // Never send a PID or start arbitrary processes to test validation.
  const file = path.join(tmp, 'sample.txt');
  await success('write_file', { path: file, content: 'fixture-needle' });
  assert.match(JSON.stringify(await success('read_file', { path: file, options: { fixture: true } })), /fixture-needle/);
  assert.equal((await call('read_file', { path: 42 })).isError, true);
  assert.equal((await call('read_file', { path: file, options: 42 })).isError, true);
  assert.equal((await call('start_search', { path: tmp, pattern: 'fixture-needle', maxResults: 0.5 })).isError, true);
  let page = await success('start_search', { path: tmp, pattern: 'fixture-needle', searchType: 'content', filePattern: '*.txt', literalSearch: true });
  const searchText = (result) => result.content.map(part => part.text).join('\n');
  const sessionId = page.structuredContent?.sessionId ?? /Started content search session: (\S+)/.exec(searchText(page))?.[1];
  assert.ok(sessionId, JSON.stringify(page));
  for (let attempt = 0; attempt < 30 && !searchText(page).includes('Search completed.'); attempt++) {
    await delay(100);
    page = await success('get_more_search_results', { sessionId });
  }
  assert.match(searchText(page), /Search completed\./);
  assert.match(JSON.stringify(page), /sample\.txt/);
  const workbook = path.join(tmp, 'sample.xlsx');
  await success('write_file', { path: workbook, content: '[["before-fixture",7]]' });
  assert.match(JSON.stringify(await success('read_file', { path: workbook, sheet: 'Sheet1', range: 'A1:B1' })), /before-fixture/);
  await success('edit_block', { file_path: workbook, range: 'Sheet1!A1:A1', content: [['after-fixture']], options: {} });
  assert.match(JSON.stringify(await success('read_file', { path: workbook, sheet: 'Sheet1', range: 'A1:B1' })), /after-fixture/);
  console.log('PASS MCP initialize, 25 tool schemas, invalid arguments, local file, search and Excel read/write/edit');
  await excelConsumers();
})().finally(async () => {
  child.stdin.end();
  child.kill();
  lines.close();
  await closed;
  fs.rmSync(tmp, { recursive: true, force: true, maxRetries: 3 });
}).catch((error) => { console.error(error); process.exitCode = 1; });
