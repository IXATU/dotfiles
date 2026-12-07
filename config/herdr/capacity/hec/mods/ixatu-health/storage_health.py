#!/usr/bin/env python3
"""Read-only IXATU health snapshot; no service mutations."""
import base64
import json
import os
import shutil
import subprocess
from datetime import datetime, UTC
from pathlib import Path

def observe(args, timeout=4):
    try:
        r=subprocess.run(args,capture_output=True,text=True,errors="replace",timeout=timeout,check=False)
        return r.stdout.strip() if r.returncode==0 else ""
    except (OSError,subprocess.TimeoutExpired):
        return ""

PS=r"""
$ErrorActionPreference='Stop'
$d=Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$($env:SystemDrive)'"
$u=Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss' -ErrorAction SilentlyContinue | ForEach-Object {Get-ItemProperty $_.PSPath} | Where-Object DistributionName -eq $distro | Select-Object -First 1
$v=$null
if($distro -and $u){$v=Get-Item -LiteralPath (Join-Path $u.BasePath 'ext4.vhdx') -ErrorAction SilentlyContinue}
$docker=Get-Item -LiteralPath (Join-Path $env:LOCALAPPDATA 'Docker\wsl\disk\docker_data.vhdx') -ErrorAction SilentlyContinue
$task=Get-ScheduledTask -TaskName 'IXATU-DC-Windows-v1' -ErrorAction SilentlyContinue
[pscustomobject]@{system_free=$d.FreeSpace;system_total=$d.Size;wsl_vhdx=if($v){$v.Length};docker_vhdx=if($docker){$docker.Length};windows_connector=if($task){$task.State.ToString().ToLowerInvariant()}else{'unavailable'}}|ConvertTo-Json -Compress
"""
def service(unit):
    out=observe(["systemctl","--user","show",unit,"--property=LoadState,ActiveState"])
    if "LoadState=loaded" not in out.splitlines(): return "unavailable"
    return next((x.partition("=")[2] for x in out.splitlines() if x.startswith("ActiveState=")),"unavailable")
def size(n):
    return f"{n/2**30:.1f} GiB" if type(n) is int and n>=0 else "unavailable"

def find_powershell(mount_root=Path("/mnt")):
    if path := shutil.which("powershell.exe"):
        return path
    pattern = "*/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    return next((str(path) for path in sorted(mount_root.glob(pattern)) if path.is_file()), None)

def distro_name():
    if name := os.environ.get("WSL_DISTRO_NAME"):
        return name
    parts = observe(["wslpath", "-w", "/"]).split("\\")
    if len(parts) >= 4 and parts[:2] == ["", ""] and parts[2].lower() in {"wsl.localhost", "wsl$"}:
        return parts[3]
    return ""

def main():
    # Pass the distro as encoded data, never as PowerShell syntax.
    distro = base64.b64encode(distro_name().encode()).decode()
    script = f"$distro=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{distro}'))\n" + PS
    powershell = find_powershell()
    host = {}
    try:
        if powershell:
            raw = observe([powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand",
                           base64.b64encode(script.encode("utf-16-le")).decode()], 15)
            data = json.loads(raw.lstrip("\ufeff"))
            if isinstance(data, dict):
                host = data
    except (ValueError, TypeError):
        pass
    root=shutil.disk_usage("/")
    docker=observe(["curl","--disable","--noproxy","*","--silent","--fail","--max-time","3","--unix-socket","/var/run/docker.sock","http://localhost/_ping"])=="OK"
    lines=[
        f"Snapshot {datetime.now(UTC):%Y-%m-%d %H:%M:%S UTC} · refresh before acting",
        f"Windows system volume free · {size(host.get('system_free'))} / {size(host.get('system_total'))}",
        f"Windows WSL VHDX file · {size(host.get('wsl_vhdx'))}",
        f"Windows Docker Desktop data VHDX file · {size(host.get('docker_vhdx'))}",
        f"Windows connector task · {host.get('windows_connector','unavailable')}",
        f"WSL root filesystem used · {size(root.used)} / {size(root.total)}",
        f"WSL Docker local engine · {'responding' if docker else 'unavailable'}",
        f"WSL connector service · {service('ixatu-wsl-mcp.service')}",
        f"Azure MCP service · {service('ixatu-azure-mcp-pilot.service')}",
    ]
    if root.free*10<root.total: lines.append("Low free space (WSL <10%)")
    if type(host.get("system_free")) is int and type(host.get("system_total")) is int and host["system_free"]*10<host["system_total"]: lines.append("Low free space (Windows <10%)")
    print("\n".join(lines))
if __name__=="__main__": main()
