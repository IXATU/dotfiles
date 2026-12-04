#!/usr/bin/env bats

setup() {
	bats_require_minimum_version 1.5.0
	umask 077
	REPO="$(cd "$BATS_TEST_DIRNAME/../../.." && pwd)"
	export HOME="$BATS_TEST_TMPDIR/home"
	export DC_TEST="$BATS_TEST_TMPDIR/state"
	mkdir -p "$HOME/.local/bin" "$HOME/.local/share" "$DC_TEST" "$BATS_TEST_TMPDIR/bin"
	export PATH="$BATS_TEST_TMPDIR/bin:$PATH"
	CLI="$REPO/bin/dotfiles-tunnel-activate"
	ACTIVE="$HOME/.local/bin/tunnel-client"
	STAGE="$HOME/.local/share/tunnel-client-staged/0.0.22"
	cat >"$ACTIVE" <<'EOF'
#!/usr/bin/env bash
printf '0.0.21+abc (git sha: abc)\n'
EOF
	chmod +x "$ACTIVE"
	mkdir -p "$STAGE"
	cat >"$STAGE/tunnel-client" <<'EOF'
#!/usr/bin/env bash
printf '0.0.22+abc (git sha: def)\n'
EOF
	chmod +x "$STAGE/tunnel-client"
	awk '{print $1}' >"$STAGE/sha256" < <(sha256sum "$STAGE/tunnel-client")
	printf 'ignored-archive-checksum\n' >"$STAGE/archive.sha256"
	printf active >"$DC_TEST/dc-service"
	printf active >"$DC_TEST/azure-service"
	cat >"$BATS_TEST_TMPDIR/bin/systemctl" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$DC_TEST/systemctl"
case "$*" in
  *ixatu-wsl-mcp.service*LoadState*) echo loaded ;;
  *ixatu-azure-mcp-pilot.service*LoadState*) echo loaded ;;
  *ixatu-wsl-mcp.service*MainPID*) echo 100 ;;
  *ixatu-azure-mcp-pilot.service*MainPID*) echo 200 ;;
  *is-active*ixatu-wsl-mcp.service*)
    [[ "$(cat "$DC_TEST/dc-service")" == active ]]
    ;;
  *is-active*ixatu-azure-mcp-pilot.service*)
    [[ "$(cat "$DC_TEST/azure-service")" == active ]]
    ;;
  *stop*)
    echo inactive >"$DC_TEST/dc-service"
    echo inactive >"$DC_TEST/azure-service"
    ;;
  *start*)
    if [[ -f "$DC_TEST/fail-start" ]]; then rm "$DC_TEST/fail-start"; exit 1; fi
    echo active >"$DC_TEST/dc-service"
    echo active >"$DC_TEST/azure-service"
    ;;
  *) exit 1 ;;
esac
MOCK
	cat >"$BATS_TEST_TMPDIR/bin/curl" <<'MOCK'
#!/usr/bin/env bash
printf '%s\n' "$*" >> "$DC_TEST/curl"
if [[ -f "$DC_TEST/fail-curl" ]]; then exit 1; fi
[[ "$*" == *49187/readyz* || "$*" == *49188/readyz* ]] || exit 1
printf 200
MOCK
	cat >"$BATS_TEST_TMPDIR/bin/stat" <<'MOCK'
#!/usr/bin/env bash
if [[ "${*: -1}" == /proc/100/exe ]]; then
  exec /usr/bin/stat -Lc '%d:%i' "$HOME/.local/bin/tunnel-client"
elif [[ "${*: -1}" == /proc/200/exe ]]; then
  exec /usr/bin/stat -Lc '%d:%i' "$HOME/.local/bin/tunnel-client"
else
  exec /usr/bin/stat "$@"
fi
MOCK
	# The director's MCP runs inside a service cgroup. Only this fixture mocks
	# the cgroup read; systemctl, curl, and PID identity are already isolated.
	cat >"$BATS_TEST_TMPDIR/bin/grep" <<'MOCK'
#!/usr/bin/env bash
if [[ "${*: -1}" == /proc/self/cgroup ]]; then
  [[ -f "$DC_TEST/in-service-cgroup" ]]
  exit $?
fi
exec /usr/bin/grep "$@"
MOCK
	chmod +x "$BATS_TEST_TMPDIR/bin/"* "$ACTIVE" "$STAGE/tunnel-client"
}

@test "tunnel activate dry-run validates staged checksum and version without service mutation" {
	run bash "$CLI" 0.0.22 --dry-run
	[ "$status" -eq 0 ]
	[[ "$output" == *"DRY-RUN: validated STAGED 0.0.22"* ]]
	[ ! -e "$DC_TEST/systemctl" ]
}

@test "tunnel activate status lists active and staged versions without mutation" {
	run bash "$CLI" --status
	[ "$status" -eq 0 ]
	[[ "$output" == *"INSTALLED 0.0.21"* ]]
	[[ "$output" == *"STAGED 0.0.22"* ]]
	run ! grep -Eq "stop|start" "$DC_TEST/systemctl"
}

@test "tunnel activate apply swaps binary and verifies both readyz endpoints and services" {
	run bash "$CLI" 0.0.22 --apply
	[ "$status" -eq 0 ]
	[[ "$output" == *"ACTIVE 0.0.22"* ]]
	run "$ACTIVE" --version
	[[ "$output" == *"0.0.22"* ]]
	grep -Fq 'http://127.0.0.1:49187/readyz' "$DC_TEST/curl"
	grep -Fq 'http://127.0.0.1:49188/readyz' "$DC_TEST/curl"
	grep -Fq 'stop' "$DC_TEST/systemctl"
	grep -Fq 'start' "$DC_TEST/systemctl"
	backup="$(find "$HOME/.local/bin" -name '.tunnel-client-previous-0.0.21-*' -print -quit)"
	[[ -n "$backup" && -f "$backup" ]]
}

@test "tunnel activate rolls back when readyz fails and keeps backup" {
	touch "$DC_TEST/fail-start"
	run bash "$CLI" 0.0.22 --apply
	[ "$status" -eq 1 ]
	run "$ACTIVE" --version
	[[ "$output" == *"0.0.21"* ]]
	backup="$(find "$HOME/.local/bin" -name '.tunnel-client-previous-0.0.21-*' -print -quit)"
	[[ -n "$backup" && -f "$backup" ]]
}

@test "tunnel activate rejects unsupported updater and health-url options" {
	run ! bash "$CLI" 0.0.22 --updater-apply
	[ "$status" -eq 1 ]
	run bash "$CLI" 0.0.22 --apply --health-url http://127.0.0.1:49187/readyz
	[ "$status" -eq 1 ]
}

@test "tunnel activate refuses callers inside either MCP service cgroup" {
	touch "$DC_TEST/in-service-cgroup"
	run bash "$CLI" 0.0.22 --apply
	[ "$status" -eq 1 ]
	[[ "$output" == *"separate WSL terminal"* ]]
	run ! grep -Eq "stop|start" "$DC_TEST/systemctl"
}
