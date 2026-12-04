#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

@test "native convergence passes synthetic App tests" {
	run python3 -m unittest discover -s "$DOTFILES_DIR/tests/python" -p "test_herdr_*.py"
	[[ "$status" -eq 0 ]]
}

@test "Core bootstrap preview writes nothing and invokes no downloader" {
	mkdir -p "$TEST_TEMP_DIR/bin"
	printf '#!/bin/sh\nexit 91\n' >"$TEST_TEMP_DIR/bin/curl"
	chmod +x "$TEST_TEMP_DIR/bin/curl"
	run env HOME="$TEST_TEMP_DIR/home" HC_INSTALL_DIR="$TEST_TEMP_DIR/target" PATH="$TEST_TEMP_DIR/bin:/usr/bin:/bin" bash "$DOTFILES_DIR/scripts/install-herdr-native.sh" --dry-run
	[[ "$status" -eq 0 ]]
	[[ "$output" == *'HC_VERSION=0.1.23'* ]]
	[[ ! -e "$TEST_TEMP_DIR/target" ]]
}

@test "Core bootstrap preserves pinned runtime and refuses version drift" {
	mkdir -p "$TEST_TEMP_DIR/bin"
	printf '#!/bin/sh\necho "hc 0.1.23"\n' >"$TEST_TEMP_DIR/bin/herdr-core"
	chmod +x "$TEST_TEMP_DIR/bin/herdr-core"
	run env HC_INSTALL_DIR="$TEST_TEMP_DIR/bin" bash "$DOTFILES_DIR/scripts/install-herdr-native.sh" --apply
	[[ "$status" -eq 0 ]]
	[[ "$output" == *KEEP* ]]
	printf '#!/bin/sh\necho "hc 0.1.24"\n' >"$TEST_TEMP_DIR/bin/herdr-core"
	run env HC_INSTALL_DIR="$TEST_TEMP_DIR/bin" bash "$DOTFILES_DIR/scripts/install-herdr-native.sh" --apply
	[[ "$status" -ne 0 ]]
}
