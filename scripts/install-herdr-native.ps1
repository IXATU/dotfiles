# Native Windows bootstrap. Use the existing corporate execution policy.
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Apply, [switch]$Register, [string]$Distro = 'Ubuntu')
$ErrorActionPreference = 'Stop'
$app = Join-Path $env:LOCALAPPDATA 'Programs\herdr-app\herdr-app.exe'
$hc = Join-Path $env:LOCALAPPDATA 'Programs\herdr-core\hc.exe'
$expectedInstaller = 'c973f34ec58fff5448d639da48f7a0a97a0cbb4f156d390cab141e9df889d59e'

if (-not (Test-Path $app)) {
    Write-Host 'PLAN official Windows App installer (also installs missing Windows Core)'
    if ($Apply -and $PSCmdlet.ShouldProcess($app, 'Run reviewed official installer')) {
        $tmp = Join-Path ([IO.Path]::GetTempPath()) ([IO.Path]::GetRandomFileName() + '.ps1')
        try {
            Invoke-WebRequest 'https://releases.herdr.dev/app/install.ps1' -OutFile $tmp
            if ((Get-FileHash $tmp -Algorithm SHA256).Hash -ne $expectedInstaller) { throw 'Official installer changed: review before updating the hash; see runbook for manual fallback' }
            $manifest = Invoke-RestMethod 'https://releases.herdr.dev/app/latest.json'
            if ($manifest.version -ne '0.1.20') { throw 'Official latest differs from approved 0.1.20; manual version review required' }
            # Invoke normally: no Bypass, Unblock-File, elevation or policy edits.
            & $tmp
            if (-not (Test-Path $app)) { throw 'Official installer did not produce the App' }
        } finally { Remove-Item -Force $tmp -ErrorAction SilentlyContinue }
    }
}
if (Test-Path $app) {
    $version = & $app --version
    if ($LASTEXITCODE -or $version -notmatch '^herdr-app 0\.1\.20$') { throw 'Expected App 0.1.20; review version manually' }
    Write-Host 'KEEP installed App 0.1.20; no update or launch'
}
if ($Register) {
    if (-not (Test-Path $hc)) { throw 'Windows Core missing: run the official App installer under corporate policy; see manual fallback' }
    if ($Distro -notmatch '^[a-zA-Z0-9_.-]+$') { throw 'Unsupported distribution name' }
    $via = "wsl.exe -d $Distro -e sh -c"
    $result = & $hc machine ls --json | ConvertFrom-Json
    if ($LASTEXITCODE) { throw 'Cannot list Windows Core machines' }
    # Fail closed on an unfamiliar CLI schema rather than replacing registration.
    if (-not ($result.PSObject.Properties.Name -contains 'machines')) { throw 'Unsupported machine list schema: inspect hc machine ls manually' }
    $existing = @($result.machines | Where-Object name -eq 'wsl')
    if ($existing.Count) {
        if ($existing.Count -ne 1 -or $existing[0].via -ne $true -or $existing[0].target -cne $via) { throw 'Existing wsl transport/distro differs or is unavailable; inspect manually, never overwrite' }
        Write-Host "KEEP wsl registration: $via"
    } elseif ($Apply -and $PSCmdlet.ShouldProcess('wsl', 'Register WSL Core')) {
        & $hc machine add --name wsl --via $via
        if ($LASTEXITCODE) { throw 'WSL registration failed' }
    } else { Write-Host "PLAN register wsl via $via" }
}
