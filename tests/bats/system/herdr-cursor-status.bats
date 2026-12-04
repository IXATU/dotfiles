#!/usr/bin/env bats

load '../helpers/common'

setup() {
	DOTFILES_DIR="$(get_dotfiles_dir)"
	setup_temp_dir
}

teardown() {
	teardown_temp_dir
}

@test "cursor status install synthetic tests pass" {
	run python3 -m unittest "$DOTFILES_DIR/tests/python/test_herdr_cursor_status.py"
	[[ "$status" -eq 0 ]]
}

@test "cursor status wrapper preview does not write HOME cursor dir" {
	local cursor_dir="${TEST_TEMP_DIR}/cursor"
	mkdir -p "$cursor_dir"
	run env HOME="$TEST_TEMP_DIR/home" bash "$DOTFILES_DIR/scripts/install-herdr-cursor-status.sh" \
		--dry-run --cursor-dir "$cursor_dir"
	[[ "$status" -eq 0 ]]
	[[ "$output" == *CONFIG* ]]
	[[ ! -f "$cursor_dir/herdr-desktop-status.sh" ]]
}

@test "cursor status wrapper apply respects DRY_RUN" {
	local cursor_dir="${TEST_TEMP_DIR}/cursor"
	mkdir -p "$cursor_dir"
	run env HOME="$TEST_TEMP_DIR/home" DRY_RUN=1 bash "$DOTFILES_DIR/scripts/install-herdr-cursor-status.sh" \
		--apply --cursor-dir "$cursor_dir"
	[[ "$status" -eq 0 ]]
	[[ ! -f "$cursor_dir/herdr-desktop-status.sh" ]]
}

@test "cursor status wrapper refuses malformed hooks before write" {
	local cursor_dir="${TEST_TEMP_DIR}/cursor"
	local backup_dir="${TEST_TEMP_DIR}/backup"
	mkdir -p "$cursor_dir" "$backup_dir"
	printf '%s\n' '{"version":1,"hooks":{"sessionStart":"not-array"}}' >"$cursor_dir/hooks.json"
	run env HOME="$TEST_TEMP_DIR/home" bash "$DOTFILES_DIR/scripts/install-herdr-cursor-status.sh" \
		--apply --cursor-dir "$cursor_dir" --backup "$backup_dir"
	[[ "$status" -ne 0 ]]
	[[ ! -f "$cursor_dir/herdr-desktop-status.sh" ]]
}