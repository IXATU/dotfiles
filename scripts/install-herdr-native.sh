#!/usr/bin/env bash
# Official WSL Core bootstrap only; Windows install/registration is a separate step.
set -euo pipefail

apply=0
case "${1:-}" in
--apply) apply=1 ;;
"" | --dry-run) ;;
*)
	printf 'Usage: %s [--dry-run|--apply]\n' "$0" >&2
	exit 2
	;;
esac
case "${DRY_RUN:-0}" in 1 | true | yes | on) apply=0 ;; esac

target="${HC_INSTALL_DIR:-$HOME/.local/bin}"
core="$target/herdr-core"
if [[ -x "$core" ]]; then
	version="$("$core" --version)"
	if [[ "$version" != 'hc 0.1.23' && "$version" != 'herdr-core 0.1.23' ]]; then
		printf 'ERROR: existing Core differs from 0.1.23; review manually: %s\n' "$version" >&2
		exit 1
	fi
	printf 'KEEP Core 0.1.23; no update, server start or agent hook changes\n'
	exit 0
fi
printf 'PLAN official Core installer: HC_VERSION=0.1.23 HC_INSTALL_DIR=%s\n' "$target"
if [[ "$apply" -eq 1 ]]; then
	tmp="$(mktemp -t herdr-core-install.XXXXXX)"
	trap 'rm -f "$tmp"' EXIT
	curl -fsSL https://releases.herdr.dev/core/install.sh -o "$tmp"
	HC_VERSION=0.1.23 HC_INSTALL_DIR="$target" sh "$tmp"
	"$core" --version | grep -Ex '(hc|herdr-core) 0\.1\.23'
fi
