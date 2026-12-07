#!/usr/bin/env python3
"""Snapshot reviewed WSL code onto private NTFS, then use normal RemoteSigned -File.

The fixed inline bootstrap only verifies/copies files and dispatches a LOCAL file.
It never evaluates source-file contents or changes execution policy/zone metadata.
"""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

CONTROL = (
    "dc-windows.ps1", "DCWindows.psm1", "dc-child.cjs", "preflight.cjs", "OwnedJob.cs",
)
CONFIG = ("artifacts.json", "package.json", "package-lock.json", "environment.json")
FILES = tuple(f"scripts/dc/windows/{name}" for name in CONTROL) + tuple(
    f"config/dc-windows/{name}" for name in CONFIG
)
ACTIONS = {"Plan", "Install", "Update", "Status", "Verify", "Stop", "Rollback"}

# Literal transport code, not source loaded/evaluated from a UNC .ps1. Data goes
# through stdin JSON; neither paths nor data are interpolated into this command.
BOOTSTRAP = r"""
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$stage = $null
try {
    if ($PSVersionTable.PSVersion.Major -ne 5) { throw 'Windows PowerShell 5.1 required' }
    $request = [Console]::In.ReadToEnd() | ConvertFrom-Json
    if ($request.action -notin @('Plan','Install','Update','Status','Verify','Stop','Rollback')) { throw 'Unsupported action' }
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Use an unelevated session' }
    function Assert-Plain([string]$path) {
        $path = [IO.Path]::GetFullPath($path)
        $root = [IO.Path]::GetPathRoot($path).TrimEnd('\')
        while ($path) {
            if ((Test-Path -LiteralPath $path) -and ((Get-Item -Force -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Reparse path refused' }
            if ($path.TrimEnd('\') -ieq $root) { break }
            $parent = Split-Path -Parent $path
            if ($parent -eq $path) { break }
            $path = $parent
        }
    }
    function Assert-LocalNtfs([string]$path) {
        if ($path -notmatch '^[A-Za-z]:\\') { throw 'Local drive path required; UNC execution refused' }
        if ((New-Object IO.DriveInfo([IO.Path]::GetPathRoot($path))).DriveFormat -ne 'NTFS') { throw 'NTFS required' }
        Assert-Plain $path
    }
    function Assert-Private([string]$path) {
        Assert-LocalNtfs $path
        $acl = Get-Acl -LiteralPath $path
        if (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { throw 'Private directory owner/DACL mismatch' }
        foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
            if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin @($sid.Value,'S-1-5-18')) { throw 'Private directory grants another principal access' }
        }
    }
    function Assert-Unmarked([string]$path) {
        Assert-Plain $path
        $acl = Get-Acl -LiteralPath $path
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid.Value) { throw 'Control file owner mismatch' }
        foreach ($rule in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
            if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin @($sid.Value,'S-1-5-18')) { throw 'Control file grants another principal access' }
        }
        # NTFS inspection errors are fatal. Never strip or rewrite zone streams.
        $streams = @(Get-Item -LiteralPath $path -Stream * -ErrorAction Stop)
        if (@($streams | Where-Object Stream -IEQ 'Zone.Identifier').Count) { throw 'Zone.Identifier marked file refused; no unblocking' }
    }
    $local = [Environment]::GetFolderPath('LocalApplicationData')
    Assert-LocalNtfs $local
    if ([IO.Path]::GetFullPath($env:LOCALAPPDATA).TrimEnd('\') -ine $local.TrimEnd('\')) { throw 'LOCALAPPDATA differs from the native user folder' }
    $names = @('dc-windows.ps1','DCWindows.psm1','dc-child.cjs','preflight.cjs','OwnedJob.cs')
    $configs = @('artifacts.json','package.json','package-lock.json','environment.json')
    $installedRoot = Join-Path $local 'IXATU\dc-windows'
    $installed = Join-Path $installedRoot 'control\dc-windows.ps1'
    $ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $arguments = @('-NoLogo','-NoProfile','-NonInteractive','-File')
    if ($request.action -in @('Status','Verify','Stop','Rollback')) {
        if (-not (Test-Path -LiteralPath (Join-Path $installedRoot 'control'))) {
            if ($request.action -eq 'Status') { Write-Output 'No installed local control yet; installation may be in progress; source not substituted'; exit 0 }
            throw 'Installed local control is required for this operation'
        }
        # An existing but invalid installation is never silently replaced by source.
        Assert-Private $installedRoot
        foreach ($name in ($names + $configs)) { Assert-Unmarked (Join-Path $installedRoot ('control\' + $name)) }
        Write-Host 'DC transport: installed local control; source checkout not executed'
        $target = $installed
    } else {
        if ($request.source -notmatch '^\\\\wsl(\.localhost|\$)\\[^\\]+\\') { throw 'Expected a WSL Linux repository source' }
        $expected = @($names | ForEach-Object { 'scripts/dc/windows/' + $_ }) + @($configs | ForEach-Object { 'config/dc-windows/' + $_ })
        if (@($request.files).Count -ne $expected.Count) { throw 'Unexpected snapshot file count' }
        foreach ($name in $expected) {
            $entry = @($request.files | Where-Object path -CEQ $name)
            if ($entry.Count -ne 1 -or $entry[0].sha256 -notmatch '^[a-f0-9]{64}$') { throw 'Invalid source hash manifest' }
            $source = Join-Path $request.source $name
            Assert-Plain $source
            if ((Get-FileHash -LiteralPath $source -Algorithm SHA256).Hash -ine $entry[0].sha256) { throw 'Source changed after review snapshot' }
        }
        $base = Join-Path $local 'IXATU\dc-windows-staging'
        Assert-LocalNtfs $base
        if (-not (Test-Path -LiteralPath $base)) {
            $security = New-Object Security.AccessControl.DirectorySecurity
            $security.SetOwner($sid)
            $security.SetAccessRuleProtection($true,$false)
            foreach ($value in @($sid.Value,'S-1-5-18')) {
                $identity = New-Object Security.Principal.SecurityIdentifier($value)
                $rule = New-Object Security.AccessControl.FileSystemAccessRule($identity,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
                $security.AddAccessRule($rule)
            }
            [IO.Directory]::CreateDirectory((Split-Path $base)) | Out-Null
            [IO.Directory]::CreateDirectory($base,$security) | Out-Null
        }
        Assert-Private $base
        $stage = Join-Path $base ([Guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $stage | Out-Null
        foreach ($entry in $request.files) {
            $source = Join-Path $request.source $entry.path
            $destination = Join-Path $stage $entry.path
            New-Item -ItemType Directory -Path (Split-Path $destination) -Force | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination
            Assert-Unmarked $destination
            if ((Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash -ine $entry.sha256) { throw 'Staged bytes/hash mismatch' }
        }
        # Keep a non-secret receipt for this invocation; never a key/config import.
        ConvertTo-Json -InputObject $request.files -Depth 3 | Set-Content -LiteralPath (Join-Path $stage 'snapshot.json') -Encoding UTF8
        $target = Join-Path $stage 'scripts\dc\windows\dc-windows.ps1'
        Write-Host 'DC transport: reviewed checkout snapshot; exact hashes verified on private NTFS'
    }
    Assert-LocalNtfs $target
    Assert-Unmarked $target
    $arguments += @($target,'-Action',$request.action)
    if ($request.apply -eq $true) { $arguments += '-Apply' }
    & $ps @arguments
    $result = $LASTEXITCODE
} catch {
    Write-Error ('DC local transport refused: ' + $_.Exception.Message) -ErrorAction Continue
    $result = 1
} finally {
    if ($stage -and (Test-Path -LiteralPath $stage)) {
        # Only the fresh code snapshot owned by this invocation, never an install.
        Assert-Plain $stage
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
}
exit $result
"""


def checked_file(root: Path, relative: str) -> Path:
    """Reject symlinks, source escapes and WSL zone sidecars/xattrs, not just ADS."""
    path = root / relative
    for parent in (path, *path.parents):
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError("Symlink in reviewed source refused")
    if not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError("Source must be a regular repository-local file")
    # WSL's Linux UNC provider does not implement Windows -Stream enumeration.
    # On Linux check the download sidecar and zone xattr; on destination NTFS the
    # bootstrap checks actual streams and fails if inspection is unavailable.
    if any(p.name.casefold() == (path.name + ":Zone.Identifier").casefold() for p in path.parent.iterdir()):
        raise ValueError("Zone.Identifier source refused; no unblocking")
    if any("zone.identifier" in name.casefold() for name in os.listxattr(path)):
        raise ValueError("Zone-marked source refused; no unblocking")
    return path


def snapshot(root: Path, action: str, apply: bool) -> dict:
    if action not in ACTIONS:
        raise ValueError("Unsupported action")
    root = root.resolve(strict=True)
    # Transport launchers are reviewed code too; never evaluate marked input.
    for name in ("scripts/dc/windows/launch_from_wsl.py", "scripts/dc/windows/run-from-wsl.sh"):
        checked_file(root, name)
    if action in {"Status", "Verify", "Stop", "Rollback"}:
        return {"source": None, "action": action, "apply": apply, "files": []}
    files = [
        {"path": name, "sha256": hashlib.sha256(checked_file(root, name).read_bytes()).hexdigest()}
        for name in FILES
    ]
    source = subprocess.check_output(["wslpath", "-w", str(root)], text=True).strip()
    return {"source": source, "action": action, "apply": apply, "files": files}


def main() -> int:
    action = sys.argv[1] if len(sys.argv) == 2 else "Plan"
    try:
        request = snapshot(
            Path(__file__).resolve().parents[3], action,
            os.environ.get("APPLY") == "1" and os.environ.get("DRY_RUN") != "1",
        )
        return subprocess.run(
            ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", BOOTSTRAP],
            input=json.dumps(request), text=True, check=False,
        ).returncode
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"DC source snapshot refused: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
