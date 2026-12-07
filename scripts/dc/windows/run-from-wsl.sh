#!/usr/bin/env bash
# Explicit Dotfiles entrypoint. No ExecutionPolicy override or daily auto-activation.
set -euo pipefail
action="${1:-Plan}"
action="${action^}"
case "$action" in
Plan | Install | Update | Status | Verify | Stop | Rollback) ;;
*)
	echo 'Use Plan, Install, Update, Status, Verify, Stop or Rollback; credentials/Run stay in a native terminal.' >&2
	exit 2
	;;
esac
command -v powershell.exe >/dev/null
command -v wslpath >/dev/null
command -v python3 >/dev/null
script="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/launch_from_wsl.py"
exec python3 "$script" "$action"
