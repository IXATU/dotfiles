#!/usr/bin/env bash
# Opt-in Cursor OSC 7501 hooks for Herdr desktop visibility; preview by default.
set -euo pipefail

apply=0
backup=""
cursor_dir=""
while [[ $# -gt 0 ]]; do
	case "$1" in
	--apply) apply=1 ;;
	--dry-run) ;;
	--backup)
		shift
		backup="${1:?--backup requires a directory}"
		;;
	--cursor-dir)
		shift
		cursor_dir="${1:?--cursor-dir requires a path}"
		;;
	-h | --help)
		printf 'Usage: %s [--dry-run|--apply] [--backup DIR] [--cursor-dir DIR]\n' "$0" >&2
		exit 0
		;;
	*)
		printf 'Usage: %s [--dry-run|--apply] [--backup DIR] [--cursor-dir DIR]\n' "$0" >&2
		exit 2
		;;
	esac
	shift
done
case "${DRY_RUN:-}" in 1 | true | yes | on) apply=0 ;; esac

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
argv=(python3 "${root}/scripts/herdr-cursor-status.py")
[[ -n "$cursor_dir" ]] && argv+=(--cursor-dir "$cursor_dir")
[[ -n "$backup" ]] && argv+=(--backup "$backup")
[[ "$apply" -eq 1 ]] && argv+=(--apply)
"${argv[@]}"