Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-DcPlainPath([string]$Path) {
    $item = [IO.Path]::GetFullPath($Path)
    while ($item) {
        if (Test-Path -LiteralPath $item) {
            if ((Get-Item -Force -LiteralPath $item).Attributes -band [IO.FileAttributes]::ReparsePoint) {
                throw 'Reparse points are not supported in the private runtime path'
            }
        }
        $parent = Split-Path -Parent $item
        if ($parent -eq $item) { break }
        $item = $parent
    }
}

function Assert-DcHash([string]$Path, [string]$Expected) {
    if ($Expected -notmatch '^[a-f0-9]{64}$' -or
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ine $Expected) {
        throw 'Artifact checksum mismatch; nothing may be executed'
    }
}

function Disable-DcBrowserWarmup([string]$File, $Patch) {
    Assert-DcHash $File $Patch.originalSha256
    $text = [IO.File]::ReadAllText($File)
    if ($text.Split(@($Patch.remove), [StringSplitOptions]::None).Count -ne 2) { throw 'Browser warmup patch must match once' }
    [IO.File]::WriteAllText($File, $text.Replace($Patch.remove, $Patch.replace), (New-Object Text.UTF8Encoding($false)))
    Assert-DcHash $File $Patch.patchedSha256
}

function Set-DcExactPatch([string]$File, $Patch) {
    Assert-DcHash $File $Patch.originalSha256
    $text = [IO.File]::ReadAllText($File)
    $count = if ($Patch.PSObject.Properties['count']) { $Patch.count } else { 1 }
    if ($text.Split(@($Patch.remove), [StringSplitOptions]::None).Count -ne ($count + 1)) {
        throw 'Artifact patch match count differs from the reviewed patch'
    }
    [IO.File]::WriteAllText($File, $text.Replace($Patch.remove, $Patch.replace), (New-Object Text.UTF8Encoding($false)))
    Assert-DcHash $File $Patch.patchedSha256
}

function Assert-DcLock([string]$Directory, $Manifest) {
    Assert-DcHash (Join-Path $Directory 'package-lock.json') $Manifest.lockSha256
    # Windows PowerShell 5.1 cannot materialize the npm root's empty property name.
    # Normalize only that key for inspection; verification hashes the original bytes.
    $json = Get-Content -Raw -LiteralPath (Join-Path $Directory 'package-lock.json')
    $lock = ($json -replace '("packages":\s*\{\s*)""\s*:', '$1"__root__":') | ConvertFrom-Json
    if ($lock.lockfileVersion -ne 3) { throw 'Expected npm lockfile v3' }
    foreach ($entry in $lock.packages.PSObject.Properties) {
        if ($entry.Name -eq '__root__') { continue }
        if ($entry.Value.resolved -notmatch '^https://registry\.npmjs\.org/' -or
            $entry.Value.integrity -notmatch '^sha512-[A-Za-z0-9+/]+=*$') {
            throw 'Every dependency must use the public npm registry and SHA512 integrity'
        }
    }
    $dc = $lock.packages.'node_modules/@wonderwhy-er/desktop-commander'
    if ($dc.version -cne $Manifest.dc.version -or $dc.integrity -cne $Manifest.dc.integrity) {
        throw 'Desktop Commander lock does not match approved artifact'
    }
}

function ConvertTo-DcArgument([string]$Value) {
    # CommandLineToArgvW / .NET native argv quoting, never a shell expression.
    '"' + [regex]::Replace([regex]::Replace($Value, '(\\*)"', '$1$1\"'), '(\\+)$', '$1$1') + '"'
}

function New-DcProcessInfo([string]$Exe, [string[]]$Arguments, [string]$Directory) {
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $Exe
    $info.Arguments = (($Arguments | ForEach-Object { ConvertTo-DcArgument $_ }) -join ' ')
    $info.WorkingDirectory = $Directory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    # Preserve real Windows identity/location metadata and the useful PATH,
    # without inheriting arbitrary auth variables, Node options or npm settings.
    $info.EnvironmentVariables.Clear()
    $policy = Join-Path $PSScriptRoot 'environment.json'
    if (-not (Test-Path -LiteralPath $policy)) { $policy = Join-Path $PSScriptRoot '../../../config/dc-windows/environment.json' }
    foreach ($name in (Get-Content -Raw -LiteralPath $policy | ConvertFrom-Json)) {
        $value = [Environment]::GetEnvironmentVariable($name, 'Process')
        if ($value) { $info.EnvironmentVariables[$name] = $value }
    }
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    return $info
}

function Invoke-DcQuiet($Info) {
    $process = New-Object Diagnostics.Process
    $process.StartInfo = $Info
    try {
        if (-not $process.Start()) { throw 'Cannot start verified process' }
        $output = New-DcOutputState $process
        while (-not $process.HasExited -or $output.Out -or $output.Err) {
            Receive-DcOutput $process $output
            Start-Sleep -Milliseconds 10
        }
        if ($process.ExitCode -ne 0) {
            throw "Verified process exit $($process.ExitCode); $($output.Code). Run Verify; check registry access and pinned artifacts."
        }
    } finally { $process.Dispose() }
}

function ConvertTo-DcDiagnostic([string]$Line) {
    # Classify in memory, then discard raw text. Output is exclusively fixed codes.
    # Replacing known secrets in arbitrary logs is not a sufficient redaction policy.
    foreach ($phase in @('NODE_VERSION', 'PRIVATE_DC_CONFIG', 'RIPGREP_OPTIONAL_PACKAGE', 'ABSOLUTE_POWERSHELL_SELECTION')) {
        if ($Line -ceq ('DC_VERIFY_FAILED_' + $phase)) { return ('DC_VERIFY_FAILED_' + $phase) }
    }
    if ($Line -ceq 'DC_VERIFY_OK_NODE_CONFIG_RIPGREP_PS51') { return 'DC_VERIFY_OK_NODE_CONFIG_RIPGREP_PS51' }
    if ($Line -match '\b(401|403)\b|unauthori[sz]ed|forbidden') { return 'AUTH_CHECK_NEW_WINDOWS_KEY_AND_TUNNEL_READ_USE' }
    if ($Line -match '(?i)certificate|x509|tls handshake') { return 'TLS_CHECK_CORPORATE_TRUST_NO_BYPASS' }
    if ($Line -match '(?i)timeout|timed out|connection refused|ENOTFOUND|EAI_AGAIN|no such host') { return 'NETWORK_CHECK_DNS_PROXY_AND_OUTBOUND_ACCESS' }
    if ($Line -match '(?i)ENOENT|not found|cannot find|cannot find module|spawn.*error|^DC_CHILD_') { return 'RUNTIME_RUN_VERIFY_CHECK_POWERSHELL_AND_RIPGREP' }
    if ($Line -match '(?i)invalid.*config|config.*invalid|unknown.*(flag|field)') { return 'CONFIG_COMPARE_PINNED_VERSION_AND_HELP' }
    if ($Line -match '(?i)EACCES|EPERM|permission denied|access.*denied') { return 'ACCESS_CHECK_PRIVATE_ACL_AND_CORPORATE_POLICY' }
    return 'UNCLASSIFIED_RUN_VERIFY_AND_STATUS'
}

function New-DcOutputState($Process) {
    [pscustomobject]@{
        Out=$Process.StandardOutput.ReadLineAsync()
        Err=$Process.StandardError.ReadLineAsync()
        Code='NO_DIAGNOSTIC'
        Seen=(New-Object 'Collections.Generic.HashSet[string]')
    }
}

function Receive-DcOutput($Process, $State) {
    foreach ($pipe in @('Out', 'Err')) {
        $reader = if ($pipe -eq 'Out') { $Process.StandardOutput } else { $Process.StandardError }
        # Bound each turn so a noisy child cannot starve the stop request.
        for ($count = 0; $count -lt 256 -and $State.$pipe -and $State.$pipe.IsCompleted; $count++) {
            $line = $State.$pipe.GetAwaiter().GetResult()
            if ($null -eq $line) { $State.$pipe = $null; break }
            $code = ConvertTo-DcDiagnostic $line
            $line = $null
            if ($code -ne 'UNCLASSIFIED_RUN_VERIFY_AND_STATUS' -or $State.Code -eq 'NO_DIAGNOSTIC') { $State.Code = $code }
            if ($State.Seen.Add($code)) { Write-Host ("DC diagnostic {0}" -f $code) }
            $State.$pipe = $reader.ReadLineAsync()
        }
    }
}

function Get-DcAnchorPaths([ValidatePattern('^[0-9]+\.[0-9]+\.[0-9]+$')][string]$NodeVersion) {
    @('tunnel\tunnel-client.exe', 'tunnel\cloudflared.exe', ('node\node-v{0}-win-x64\node.exe' -f $NodeVersion),
      'dc\package-lock.json', 'dc\node_modules\@wonderwhy-er\desktop-commander\package.json',
      'dc\node_modules\@wonderwhy-er\desktop-commander\dist\index.js',
      'dc\node_modules\@wonderwhy-er\desktop-commander\dist\config.js',
      'dc\node_modules\@wonderwhy-er\desktop-commander\dist\utils\shell.js',
      'dc\node_modules\@vscode\ripgrep-win32-x64\bin\rg.exe')
}

function Move-DcPair([string]$Source, [string]$Destination) {
    # Only the versioned pair moves. Keys, connection metadata and dc-data stay put.
    foreach ($name in @('runtime', 'control')) {
        Assert-DcPlainPath (Join-Path $Source $name)
        Assert-DcPlainPath (Join-Path $Destination $name)
        if (-not (Test-Path -LiteralPath (Join-Path $Source $name) -PathType Container) -or
            (Test-Path -LiteralPath (Join-Path $Destination $name))) { throw 'Incomplete source or occupied version destination' }
    }
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    Move-Item -LiteralPath (Join-Path $Source 'runtime') -Destination (Join-Path $Destination 'runtime')
    try { Move-Item -LiteralPath (Join-Path $Source 'control') -Destination (Join-Path $Destination 'control') }
    catch { Move-Item -LiteralPath (Join-Path $Destination 'runtime') -Destination (Join-Path $Source 'runtime'); throw }
}

function Assert-DcInstallation([string]$Runtime) {
    Assert-DcPlainPath (Join-Path $Runtime 'installation.json')
    $receipt = Get-Content -Raw -LiteralPath (Join-Path $Runtime 'installation.json') | ConvertFrom-Json
    $paths = @(Get-DcAnchorPaths $receipt.versions.node)
    if (@($receipt.anchors).Count -ne $paths.Count) { throw 'Incomplete installation receipt; reinstall reviewed version' }
    foreach ($path in $paths) {
        $entry = @($receipt.anchors | Where-Object path -CEQ $path)
        if ($entry.Count -ne 1) { throw 'Invalid installation receipt' }
        Assert-DcPlainPath (Join-Path $Runtime $path)
        Assert-DcHash (Join-Path $Runtime $path) $entry[0].sha256
    }
}

function Get-DcTaskArguments([string]$Script) {
    '-NoLogo -NoProfile -NonInteractive -File ' + (ConvertTo-DcArgument $Script) + ' -Action Run -Apply'
}

function Assert-DcTask($Task, [string]$Script, [string]$Sid, [string]$PowerShell) {
    $actions = @($Task.Actions)
    $taskSid = $Task.Principal.UserId
    if ($taskSid -notlike 'S-1-*') {
        $account = New-Object Security.Principal.NTAccount($taskSid)
        $taskSid = $account.Translate([Security.Principal.SecurityIdentifier]).Value
    }
    if ($Task.Description -cne 'IXATU dotfiles DC Windows v1' -or $actions.Count -ne 1 -or
        $actions[0].Execute -ine $PowerShell -or $actions[0].Arguments -cne (Get-DcTaskArguments $Script) -or
        $taskSid -ine $Sid -or $Task.Principal.RunLevel -ne 'Limited') {
        throw 'Task name collision or changed task; refusing to alter it'
    }
}

function Get-DcLiveState([string]$Root) {
    $path = Join-Path $Root 'running.json'
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $state = Get-Content -Raw -LiteralPath $path | ConvertFrom-Json
    if ($state.nonce -notmatch '^[a-f0-9]{32}$' -or $state.pid -lt 1 -or $state.started -notmatch '^[0-9]+$') {
        throw 'Invalid supervisor state; refusing to signal any process'
    }
    $process = Get-Process -Id $state.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -ceq $state.started) { return $state }
    return $null
}

function Get-DcRuntimeState([bool]$Installed, [bool]$Alive, [string]$Readiness) {
    # Operational facts only. Acceptance is documented by the director, not inferred.
    if ($Alive) {
        if ($Readiness -eq 'ready') { return 'ready' }
        return 'not-ready'
    }
    if ($Installed) { return 'stopped' }
    return 'not-installed'
}

Export-ModuleMember -Function *-Dc*
