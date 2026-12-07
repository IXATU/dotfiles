#!/usr/bin/env bats

setup() {
	REPO_ROOT="$(cd "$BATS_TEST_DIRNAME/../../.." && pwd)"
}

@test "Windows POC locks public artifacts and every transitive npm package" {
	run python3 - "$REPO_ROOT" <<'PY'
import hashlib
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1]) / "config/dc-windows"
manifest = json.loads((root / "artifacts.json").read_text())
lock_bytes = (root / "package-lock.json").read_bytes()
assert hashlib.sha256(lock_bytes).hexdigest() == manifest["lockSha256"]
lock = json.loads(lock_bytes)
assert lock["lockfileVersion"] == 3
dc = lock["packages"]["node_modules/@wonderwhy-er/desktop-commander"]
assert dc["version"] == manifest["dc"]["version"] == "0.3.5"
assert dc["integrity"] == manifest["dc"]["integrity"]
for name, package in lock["packages"].items():
    if name:
        assert package["resolved"].startswith("https://registry.npmjs.org/")
        assert package["integrity"].startswith("sha512-")
assert manifest["tunnel"]["url"].endswith("/v0.0.21/tunnel-client-v0.0.21-windows-amd64.zip")
assert manifest["node"]["url"].endswith("/v22.22.0/node-v22.22.0-win-x64.zip")
PY
	[ "$status" -eq 0 ]
}

@test "Windows POC child preserves real user paths and strips synthetic keys" {
	command -v node >/dev/null || skip 'node unavailable'
	run node "$REPO_ROOT/tests/powershell/dc-child.test.cjs"
	[ "$status" -eq 0 ]
}

@test "Windows DC lock contains only the reviewed glob, uuid and zod and no fstream/rimraf" {
	run python3 - "$REPO_ROOT" <<'PY'
import json
import pathlib
import sys

root = pathlib.Path(sys.argv[1]) / "config/dc-windows"
packages = json.loads((root / "package-lock.json").read_text())["packages"]
for name, version in {"glob": "14.0.8", "uuid": "11.1.1", "zod": "4.6.7", "unzipper": "0.12.5"}.items():
    assert {pkg["version"] for key, pkg in packages.items() if key.endswith("/" + name)} == {version}, name
assert not any(key.endswith(("/fstream", "/rimraf")) for key in packages)
PY
	[ "$status" -eq 0 ]
}

@test "Dotfiles Windows update entrypoint previews by default and respects APPLY and DRY_RUN" {
	local stub="$BATS_TEST_TMPDIR/bin" args="$BATS_TEST_TMPDIR/argv"
	mkdir -p "$stub"
	cat >"$stub/powershell.exe" <<'SH'
#!/usr/bin/env python3
import json, os, sys
request = json.load(sys.stdin)
assert sys.argv[1:5] == ['-NoLogo', '-NoProfile', '-NonInteractive', '-Command']
assert '-ExecutionPolicy' not in sys.argv and '-File' not in sys.argv
assert 'Assert-Unmarked' in sys.argv[5] and 'Assert-Private' in sys.argv[5]
assert 'Get-FileHash' in sys.argv[5]
assert len(request['files']) == 9
assert request['source'].startswith('\\\\wsl.localhost\\Ubuntu\\')
with open(os.environ['DC_ARGV_FIXTURE'], 'w') as stream:
    json.dump(request, stream)
SH
	cat >"$stub/wslpath" <<'SH'
#!/usr/bin/env bash
printf '%s\n' '\\wsl.localhost\Ubuntu\fixture'
SH
	chmod +x "$stub/powershell.exe" "$stub/wslpath"
	run env PATH="$stub:$PATH" DC_ARGV_FIXTURE="$args" make -C "$REPO_ROOT" dc-windows-update
	[ "$status" -eq 0 ]
	run cat "$args"
	[[ "$output" == *'Update'* && "$output" == *'"apply": false'* ]]
	run env PATH="$stub:$PATH" DC_ARGV_FIXTURE="$args" make -C "$REPO_ROOT" dc-windows-update APPLY=1
	[ "$status" -eq 0 ]
	run cat "$args"
	[[ "$output" == *'"apply": true'* ]]
	run env PATH="$stub:$PATH" DC_ARGV_FIXTURE="$args" DRY_RUN=1 make -C "$REPO_ROOT" dc-windows-update APPLY=1
	[ "$status" -eq 0 ]
	run cat "$args"
	[[ "$output" == *'"apply": false'* ]]
}

@test "Windows WSL transport snapshot is bounded hash-verified and fails closed" {
	run python3 "$REPO_ROOT/tests/python/test_dc_windows_transport.py"
	[ "$status" -eq 0 ]
}

@test "Windows POC tests actual upstream config and absolute PowerShell branch" {
	run node "$REPO_ROOT/tests/powershell/dc-upstream.test.cjs"
	[ "$status" -eq 0 ]
}

@test "Windows POC PowerShell offline fixtures" {
	local engine="${PWSH_BIN:-pwsh}"
	command -v "$engine" >/dev/null || skip 'PowerShell unavailable; run tests/powershell/dc-windows.tests.ps1 on Windows 5.1'
	run env XDG_CACHE_HOME="$BATS_TEST_TMPDIR/cache" XDG_CONFIG_HOME="$BATS_TEST_TMPDIR/config" XDG_DATA_HOME="$BATS_TEST_TMPDIR/data" \
		"$engine" -NoLogo -NoProfile -File "$REPO_ROOT/tests/powershell/dc-windows.tests.ps1" -Repo "$REPO_ROOT"
	[ "$status" -eq 0 ]
	[[ "$output" == *'offline PowerShell fixture assertions'* ]]
}
