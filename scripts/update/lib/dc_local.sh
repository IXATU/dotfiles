#!/usr/bin/env bash
# Local IXATU MCP staging and conservative verified activation.
dc_local_version() {
	local file="$HOME/.local/share/ixatu-mcp/node_modules/@wonderwhy-er/desktop-commander/package.json"
	[[ -f "$file" ]] || return 0
	node -p "require(process.argv[1]).version" "$file" 2>/dev/null || true
}

dc_tunnel_version() {
	local binary="$HOME/.local/bin/tunnel-client"
	[[ -x "$binary" ]] || return 0
	"$binary" --version 2>/dev/null | head -n 1 | sed -E 's/^v?([0-9]+\.[0-9]+\.[0-9]+).*/\1/' || true
}

dc_is_stable_version() {
	[[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
}

dc_newer_version() {
	[[ "$1" != "$2" ]] && [[ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | tail -n 1)" == "$1" ]]
}

dc_tunnel_linux_asset_name() {
	local version="$1"
	case "$(uname -m)" in
	x86_64 | amd64) printf 'tunnel-client-v%s-linux-amd64.zip\n' "$version" ;;
	aarch64 | arm64) printf 'tunnel-client-v%s-linux-arm64.zip\n' "$version" ;;
	*) return 1 ;;
	esac
}

dc_tunnel_stage_parent_safe() {
	local parent="$1"
	[[ -L "$parent" || (-e "$parent" && (! -d "$parent" || ! -O "$parent")) ]] && return 1
	install -d -m 700 -- "$parent"
}

dc_tunnel_stage_version() {
	local version="$1" stage_root candidate stages_parent asset_name tmp json asset_url checksums_url
	local archive_checksum asset_digest extracted binary_hash staged_version
	stage_root="$HOME/.local/share/tunnel-client-staged/$version"
	candidate="$stage_root/tunnel-client"
	stages_parent="${stage_root%/*}"
	dc_tunnel_stage_parent_safe "$stages_parent" || return 1
	if [[ -e "$stage_root" || -L "$stage_root" ]]; then
		[[ -d "$stage_root" && ! -L "$stage_root" && -O "$stage_root" && -x "$candidate" && ! -L "$candidate" && -f "$stage_root/sha256" && -f "$stage_root/archive.sha256" ]] || return 1
		(cd "$stage_root" && printf '%s  %s\n' "$(cat sha256)" tunnel-client | sha256sum -c - >/dev/null) || return 1
		return 0
	fi
	command -v gh >/dev/null 2>&1 || return 1
	command -v curl >/dev/null 2>&1 || return 1
	command -v jq >/dev/null 2>&1 || return 1
	command -v sha256sum >/dev/null 2>&1 || return 1
	command -v unzip >/dev/null 2>&1 || return 1
	asset_name="$(dc_tunnel_linux_asset_name "$version")" || return 1
	tmp="$(mktemp -d "$stages_parent/.tunnel-stage.XXXXXXXX")" || return 1
	json="$tmp/release.json"
	GH_PROMPT_DISABLED=1 gh api "repos/openai/tunnel-client/releases/tags/v${version}" >"$json" 2>/dev/null || {
		rm -rf "$tmp"
		return 1
	}
	asset_url="$(jq -r --arg name "$asset_name" '.assets[] | select(.name == $name) | .browser_download_url' "$json")"
	checksums_url="$(jq -r '.assets[] | select(.name == "SHA256SUMS.txt") | .browser_download_url' "$json")"
	asset_digest="$(jq -r --arg name "$asset_name" '.assets[] | select(.name == $name) | .digest // empty' "$json")"
	[[ -n "$asset_url" && -n "$checksums_url" ]] || {
		rm -rf "$tmp"
		return 1
	}
	if ! curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 120 \
		"$asset_url" -o "$tmp/$asset_name" ||
		! curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 10 --max-time 60 \
			"$checksums_url" -o "$tmp/SHA256SUMS.txt"; then
		rm -rf "$tmp"
		return 1
	fi
	if [[ -n "$asset_digest" ]]; then
		[[ "$asset_digest" == sha256:* ]] || {
			rm -rf "$tmp"
			return 1
		}
		printf '%s  %s\n' "${asset_digest#sha256:}" "$tmp/$asset_name" | sha256sum -c - >/dev/null || {
			rm -rf "$tmp"
			return 1
		}
	fi
	archive_checksum="$(awk -v name="$asset_name" '$2 == name { print $1 }' "$tmp/SHA256SUMS.txt")"
	[[ "$archive_checksum" =~ ^[a-fA-F0-9]{64}$ ]] || {
		rm -rf "$tmp"
		return 1
	}
	printf '%s  %s\n' "$archive_checksum" "$tmp/$asset_name" | sha256sum -c - >/dev/null || {
		rm -rf "$tmp"
		return 1
	}
	unzip -Z1 "$tmp/$asset_name" | grep -Fx 'tunnel-client' >/dev/null || {
		rm -rf "$tmp"
		return 1
	}
	extracted="$tmp/tunnel-client"
	unzip -p "$tmp/$asset_name" tunnel-client >"$extracted" || {
		rm -rf "$tmp"
		return 1
	}
	chmod 0755 -- "$extracted"
	binary_hash="$(sha256sum "$extracted" | awk '{print $1}')"
	[[ "$binary_hash" =~ ^[a-fA-F0-9]{64}$ ]] || {
		rm -rf "$tmp"
		return 1
	}
	staged_version="$("$extracted" --version 2>/dev/null | head -n 1 | sed -E 's/^[^0-9]*([0-9]+\.[0-9]+\.[0-9]+).*/\1/')"
	[[ "$staged_version" == "$version" ]] || {
		rm -rf "$tmp"
		return 1
	}
	install -d -m 700 -- "$tmp/staged"
	install -m 0755 -- "$extracted" "$tmp/staged/tunnel-client"
	printf '%s\n' "$binary_hash" >"$tmp/staged/sha256"
	printf '%s\n' "$archive_checksum" >"$tmp/staged/archive.sha256"
	if ! mv -nT -- "$tmp/staged" "$stage_root" || [[ -d "$tmp/staged" ]]; then
		rm -rf "$tmp"
		return 1
	fi
	rm -rf "$tmp"
}

dc_snapshot() {
	local dc tunnel
	dc="$(dc_local_version)"
	tunnel="$(dc_tunnel_version)"
	tool_snapshot_has "Desktop Commander" || tool_snapshot_add "Desktop Commander" "$dc" "$dc"
	tool_snapshot_has "Tunnel Client" || tool_snapshot_add "Tunnel Client" "$tunnel" "$tunnel"
}

update_dc_local() {
	local installed latest tunnel_installed tunnel_latest stage tmp candidate activation_log activation_status
	if [[ "${DOTFILES_UPDATE_MOCK:-0}" != 0 ]]; then
		result_skip "WSL" "Desktop Commander" "Mock; no package or service operations"
		return 0
	fi
	installed="$(dc_local_version)"
	tunnel_installed="$(dc_tunnel_version)"
	dc_snapshot

	if [[ -z "$installed" ]]; then
		result_warn "WSL" "Desktop Commander" "Local managed installation not found; no changes made"
	elif ! command -v npm >/dev/null 2>&1; then
		result_warn "WSL" "Desktop Commander" "npm unavailable; cannot check latest release"
	else
		latest="$(npm view @wonderwhy-er/desktop-commander version --fetch-timeout=10000 --fetch-retries=0 2>/dev/null || true)"
		if ! dc_is_stable_version "$latest"; then
			result_warn "WSL" "Desktop Commander" "Stable upstream version unavailable; installed $installed retained"
		elif dc_newer_version "$latest" "$installed"; then
			stage="$HOME/.local/share/ixatu-mcp-staged/$latest"
			stage_root="${stage%/*}"
			candidate="$stage/node_modules/@wonderwhy-er/desktop-commander/package.json"
			if [[ -L "$stage_root" || (-e "$stage_root" && (! -d "$stage_root" || ! -O "$stage_root")) ]] || ! install -d -m 700 -- "$stage_root"; then
				result_warn "WSL" "Desktop Commander" "Unsafe staging directory; installed $installed retained"
			else
				if [[ ! -f "$candidate" ]]; then
					tmp="$(mktemp -d "$(dirname "$stage")/.dc-stage.XXXXXXXX")"
					if npm install --prefix "$tmp" --save-exact --package-lock --ignore-scripts --no-audit --no-fund "@wonderwhy-er/desktop-commander@$latest" >"$LOG_DIR/wsl-desktop-commander.log" 2>&1 &&
						[[ "$(node -p "require(process.argv[1]).version" "$tmp/node_modules/@wonderwhy-er/desktop-commander/package.json" 2>/dev/null)" == "$latest" ]]; then
						mv "$tmp" "$stage"
					else
						result_warn "WSL" "Desktop Commander" "Staging failed; installed $installed retained; see log"
					fi
					[[ -d "$tmp" ]] && rm -rf "$tmp"
				fi
				if [[ -f "$candidate" ]] && [[ "$(node -p "require(process.argv[1]).version" "$candidate" 2>/dev/null)" == "$latest" ]]; then
					activation_log="$LOG_DIR/wsl-dc-activate.log"
					if [[ "${DOTFILES_MCP_AUTO_ACTIVATE:-1}" != 0 ]] &&
						"${DOTFILES_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)}/bin/dotfiles-dc-activate" "$latest" --updater-apply >"$activation_log" 2>&1; then
						tool_snapshot_add "Desktop Commander" "$installed" "$(dc_local_version)"
						result_info "WSL" "Desktop Commander" "INSTALLED/ACTIVATED $latest; verified; see activation log"
					else
						activation_status=ACTIVATION_PENDING
						if [[ "${DOTFILES_MCP_AUTO_ACTIVATE:-1}" != 0 && -f "$activation_log" ]]; then
							if grep -q 'manual.*recovery' "$activation_log"; then
								activation_status='ROLLBACK FAILED: manual recovery required'
							elif grep -q ROLLBACK "$activation_log"; then activation_status=ROLLBACK; fi
						fi
						result_warn "WSL" "Desktop Commander" "PREPARED $latest; ACTIVE $(dc_local_version); $activation_status; see activation log"
					fi
				fi
			fi
		else
			result_info "WSL" "Desktop Commander" "Installed $installed; latest stable $latest; unchanged"
		fi
	fi

	if [[ -z "$tunnel_installed" ]]; then
		result_warn "WSL" "Tunnel Client" "Binary unavailable; no changes made"
	elif ! command -v gh >/dev/null 2>&1; then
		result_warn "WSL" "Tunnel Client" "gh unavailable; installed $tunnel_installed retained"
	else
		tunnel_latest="$(GH_PROMPT_DISABLED=1 gh api repos/openai/tunnel-client/releases/latest --jq '.tag_name' 2>/dev/null || true)"
		tunnel_latest="${tunnel_latest#v}"
		if ! dc_is_stable_version "$tunnel_latest"; then
			result_warn "WSL" "Tunnel Client" "Stable upstream release unavailable; installed $tunnel_installed retained"
		elif dc_newer_version "$tunnel_latest" "$tunnel_installed"; then
			if dc_tunnel_stage_version "$tunnel_latest"; then
				tool_snapshot_add "Tunnel Client" "$tunnel_installed" "$tunnel_installed"
				result_info "WSL" "Tunnel Client" "PREPARED $tunnel_latest; ACTIVE $tunnel_installed; activate manually from a separate terminal"
			else
				result_warn "WSL" "Tunnel Client" "Available $tunnel_latest; ACTIVE $tunnel_installed; staging failed; see logs"
			fi
		else
			result_info "WSL" "Tunnel Client" "Installed $tunnel_installed; latest stable $tunnel_latest; unchanged"
		fi
	fi
}
