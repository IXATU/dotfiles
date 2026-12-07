// Optional read-only native test. Supply the verified npm resolver from /tmp.
const assert = require('node:assert/strict');
const { pathToFileURL } = require('node:url');
const { spawnSync } = require('node:child_process');
(async () => {
  const { rgPath } = await import(pathToFileURL(process.argv[2]).href);
  const result = spawnSync(rgPath, ['--fixed-strings', 'ixatu-search-fixture'], {
    input: 'before\nixatu-search-fixture\nafter\n', encoding: 'utf8', windowsHide: true,
  });
  assert.ifError(result.error);
  assert.equal(result.status, 0);
  assert.equal(result.stdout.trim(), 'ixatu-search-fixture');
  console.log('PASS actual optional ripgrep artifact resolves and searches stdin without postinstall');
})().catch(() => { console.error('RIPGREP_ARTIFACT_TEST_FAILED'); process.exitCode = 1; });
