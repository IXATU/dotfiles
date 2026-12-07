# Windows-native POC. All mutations require -Apply; no elevation or policy changes.
# Run -Action Run in a DEDICATED PowerShell process: its Job owns that process.
[CmdletBinding(SupportsShouldProcess)]
param(
    [ValidateSet('Plan', 'Install', 'Update', 'Verify', 'SetCredential', 'Register', 'Run', 'Status', 'Stop', 'Rollback')]
    [string]$Action = 'Plan',
    [switch]$Apply,
    [string]$TunnelId = ''
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'DCWindows.psm1') -Force -DisableNameChecking
$config = Join-Path $PSScriptRoot '../../../config/dc-windows'
if (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'artifacts.json')) { $config = $PSScriptRoot }
$manifest = Get-Content -Raw -LiteralPath (Join-Path $config 'artifacts.json') | ConvertFrom-Json
Assert-DcLock $config $manifest

if ($Action -eq 'Plan' -or ($Action -notin @('Status', 'Verify') -and (-not $Apply -or $env:DRY_RUN -eq '1'))) {
    Write-Output "PREVIEW $Action; windows-amd64; tunnel $($manifest.tunnel.version); Node $($manifest.node.version); DC $($manifest.dc.version)"
    $previewRoot = '%LOCALAPPDATA%\IXATU\dc-windows'
    if ($env:LOCALAPPDATA) { $previewRoot = Join-Path $env:LOCALAPPDATA 'IXATU\dc-windows' }
    Write-Output "SCOPE $previewRoot; task IXATU-DC-Windows-v1; health 127.0.0.1:49189"
    switch ($Action) {
        { $_ -in @('Install', 'Update') } {
            foreach ($artifact in @('node', 'tunnel')) {
                Write-Output "FETCH $($manifest.$artifact.url) SHA256 $($manifest.$artifact.sha256)"
            }
            Write-Output "PLAN private DACL SID+SYSTEM; staged control/runtime/dc-data; npm ci --ignore-scripts --include=optional; lock SHA256 $($manifest.lockSha256)"
            Write-Output 'PLAN hash-pinned removal of Chrome warmup; PowerShell -NoProfile + private config patches; offline preflight; 9 anchors; no activation'
        }
        'SetCredential' { Write-Output 'PLAN new key entered manually without echo; DPAPI CurrentUser -> runtime-key.dpapi; tunnel ID -> connection.json' }
        'Register' { Write-Output 'PLAN current SID AtLogOn Interactive/Limited; installed control script; no password; no task start' }
        'Run' { Write-Output 'PLAN dedicated PowerShell Job; decrypt own DPAPI key for tunnel child env only; Node/DC stdio with real Windows paths/PATH; safe diagnostic codes' }
        'Stop' { Write-Output 'PLAN nonce-scoped stop request; wait for owned supervisor exit; retain login task' }
        'Rollback' { Write-Output 'PLAN stop owned Job; restore previous runtime/control if upgraded; otherwise remove matching task/runtime; retain encrypted key and dc-data/' }
        default { Write-Output 'ACTIONS Install, Update, Verify, SetCredential, Register, Run, Status, Stop, Rollback; each mutation requires -Apply' }
    }
    Write-Output 'Private per-user runtime; no downloads, writes, credential reads, tasks or processes.'
    Write-Output 'Director gate before Install/SetCredential/Register/Run -Apply. See docs/ops/dc-windows.md.'
    return
}
if ([Environment]::OSVersion.Platform -ne 'Win32NT' -or $PSVersionTable.PSVersion.Major -ne 5 -or -not [Environment]::Is64BitProcess -or
    $env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw 'POC supports native Windows x64 PowerShell only' }
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$sid = $identity.User.Value
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Use an unelevated user session' }
$root = Join-Path $env:LOCALAPPDATA 'IXATU\dc-windows'
$control = Join-Path $root 'control'
$runtime = Join-Path $root 'runtime'
$psExe = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$scriptPath = Join-Path $control 'dc-windows.ps1'
$taskName = 'IXATU-DC-Windows-v1'
$credential = Join-Path $root 'runtime-key.dpapi'
$marker = Join-Path $root 'owner.json'
Assert-DcPlainPath $root
if (Test-Path -LiteralPath $root) {
    if (-not (Test-Path -LiteralPath $marker)) { throw 'Unowned directory; refusing to adopt it' }
    $owner = Get-Content -Raw -LiteralPath $marker | ConvertFrom-Json
    if ($owner.id -cne 'ixatu.dotfiles.dc-windows.v1' -or $owner.sid -cne $sid) { throw 'Owner mismatch' }
    $acl = Get-Acl -LiteralPath $root
    if (-not $acl.AreAccessRulesProtected -or $acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -ne $sid) {
        throw 'Private directory ACL/owner changed; repair manually'
    }
    foreach ($rule in $acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier])) {
        if ($rule.AccessControlType -eq 'Allow' -and $rule.IdentityReference.Value -notin @($sid, 'S-1-5-18')) {
            throw 'Private directory grants access to another principal'
        }
    }
    foreach ($path in @('control', 'runtime', 'dc-data', 'runtime-key.dpapi', 'connection.json', 'running.json')) {
        Assert-DcPlainPath (Join-Path $root $path)
    }
    # Full traversal only for explicit operations that move/delete directories.
    # Routine Run/Status checks metadata and the bounded anchor paths instead.
    if ($Action -in @('Rollback', 'Install', 'Update')) {
        foreach ($item in Get-ChildItem -LiteralPath $root -Force -Recurse) {
            if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected reparse point in private directory' }
        }
    }
} elseif ($Action -ne 'Install' -and $Action -ne 'Status') { throw 'Install the private runtime first' }

$task = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($task) { Assert-DcTask $task $scriptPath $sid $psExe }
$state = Get-DcLiveState $root
if ($Action -eq 'Status') {
    $health = 'not-checked'
    if ($state) {
        try {
            # Do not follow redirects or print endpoint bodies/metrics/config.
            $request = [Net.HttpWebRequest]::Create('http://127.0.0.1:49189/readyz')
            $request.Proxy = $null
            $request.AllowAutoRedirect = $false
            $request.Timeout = 1500
            $response = $request.GetResponse()
            try { $health = if ([int]$response.StatusCode -eq 200) { 'ready' } else { 'not-ready' } }
            finally { $response.Dispose() }
        } catch { $health = 'not-ready' }
    }
    [pscustomobject]@{
        installed = (Test-Path -LiteralPath (Join-Path $runtime 'installation.json'))
        credentialPresent = (Test-Path -LiteralPath $credential)
        taskPresent = [bool]$task
        supervisorAlive = [bool]$state
        readiness = $health
        versions = if (Test-Path -LiteralPath (Join-Path $runtime 'installation.json')) { (Get-Content -Raw -LiteralPath (Join-Path $runtime 'installation.json') | ConvertFrom-Json).versions } else { $null }
        lastRun = if (Test-Path -LiteralPath (Join-Path $root 'last-run.json')) { Get-Content -Raw -LiteralPath (Join-Path $root 'last-run.json') | ConvertFrom-Json } else { $null }
        runtimeState = Get-DcRuntimeState (Test-Path -LiteralPath (Join-Path $runtime 'installation.json')) ([bool]$state) $health
    }
    return
}
if ($Action -eq 'Verify') {
    if ($state) { throw 'Stop this instance before the offline Verify capability probe' }
    Assert-DcInstallation $runtime
    $installedNode = (Get-Content -Raw -LiteralPath (Join-Path $runtime 'installation.json') | ConvertFrom-Json).versions.node
    $info = New-DcProcessInfo (Join-Path $runtime ('node\node-v{0}-win-x64\node.exe' -f $installedNode)) @((Join-Path $control 'preflight.cjs')) $root
    Invoke-DcQuiet $info
    Write-Output 'VERIFIED pinned anchors, private config, ripgrep search and native PS5.1; no tunnel connection'
    return
}
if (-not $PSCmdlet.ShouldProcess('IXATU DC Windows private instance', $Action)) { return }
if ($Action -eq 'Stop' -or $Action -eq 'Rollback') {
    if ($state) {
        $supervisor = Get-Process -Id $state.pid -ErrorAction Stop
        if ($supervisor.StartTime.ToUniversalTime().Ticks.ToString() -cne $state.started) { throw 'Supervisor identity changed; retry Status' }
        # A nonce-scoped request; never kill arbitrary PIDs or other scheduled tasks.
        [IO.File]::WriteAllText((Join-Path $root ('stop-' + $state.nonce)), '')
        if (-not $supervisor.WaitForExit(15000)) { throw 'Stop not acknowledged; preserve files and inspect the dedicated terminal' }
    }
    if ($Action -eq 'Stop') { Write-Output 'STOPPED; task remains enabled for next login'; return }
    $previous = Join-Path $root 'previous.json'
    if (Test-Path -LiteralPath $previous) {
        $backupId = (Get-Content -Raw -LiteralPath $previous | ConvertFrom-Json).backup
        if ($backupId -notmatch '^[a-f0-9]{32}$') { throw 'Invalid rollback receipt' }
        $backup = Join-Path $root ('backups\' + $backupId)
        Assert-DcInstallation (Join-Path $backup 'runtime')
        # Preserve the replaced version too; never delete a failed candidate/runtime.
        $retired = Join-Path $root ('retired-' + [Guid]::NewGuid().ToString('N'))
        Move-DcPair $root $retired
        try { Move-DcPair $backup $root }
        catch { Move-DcPair $retired $root; throw 'Rollback failed; current pair restored; backup retained; inspect before Run' }
        Remove-Item -LiteralPath $previous
        if (Test-Path -LiteralPath (Join-Path $backup 'previous.json')) { Move-Item -LiteralPath (Join-Path $backup 'previous.json') -Destination $previous }
        Write-Output 'RESTORED previous runtime/control; login task retained; not started; replacement retained under retired-...'
    } else {
        if ($task) { Unregister-ScheduledTask -TaskName $taskName -Confirm:$false }
        if (Test-Path -LiteralPath $runtime) { Remove-Item -LiteralPath $runtime -Force -Recurse }
        Write-Output 'ROLLED BACK initial runtime/task; encrypted key, dc-data and control retained'
    }
    return
}
if ($Action -in @('Install', 'Update')) {
    if ($state) { throw 'Stop this instance before installing/updating; no automatic restart' }
    if ($Action -eq 'Update' -and -not (Test-Path -LiteralPath (Join-Path $runtime 'installation.json'))) { throw 'No reviewed installation to update; use Install' }
    if ($Action -eq 'Install' -and $task) { throw 'Stop and Rollback before installing; never replace a running/scheduled runtime' }
    if ($Action -eq 'Install' -and (Test-Path -LiteralPath $runtime)) { throw 'Runtime already exists (possibly incomplete); inspect Status and Rollback first' }
    if (-not (Test-Path -LiteralPath $root)) {
        # Create with its private DACL in one operation, not a later icacls window.
        $security = New-Object Security.AccessControl.DirectorySecurity
        $userSid = New-Object Security.Principal.SecurityIdentifier($sid)
        $security.SetOwner($userSid)
        $security.SetAccessRuleProtection($true, $false)
        foreach ($allowed in @($sid, 'S-1-5-18')) {
            $ruleSid = New-Object Security.Principal.SecurityIdentifier($allowed)
            $rule = New-Object Security.AccessControl.FileSystemAccessRule($ruleSid, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow')
            $security.AddAccessRule($rule)
        }
        # .NET Framework API: production entrypoint intentionally uses Windows PowerShell 5.1.
        $parent = Split-Path $root
        [IO.Directory]::CreateDirectory($parent) | Out-Null
        [IO.Directory]::CreateDirectory($root, $security) | Out-Null
        @{id='ixatu.dotfiles.dc-windows.v1'; sid=$sid} | ConvertTo-Json | Set-Content -LiteralPath $marker -Encoding UTF8
    }
    $activeControl = $control
    $stage = Join-Path $root ('stage-' + [Guid]::NewGuid().ToString('N'))
    $runtime = Join-Path $stage 'runtime'
    $control = Join-Path $stage 'control'
    $installMutex = New-Object Threading.Mutex($false, ('Local\IXATU-DC-Windows-v1-' + $sid))
    $installOwned = $false
    try {
        try { $installOwned = $installMutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $installOwned = $true }
        if (-not $installOwned) { throw 'Another Run/Install/Update owns this instance' }
        New-Item -ItemType Directory -Path $runtime, $control -Force | Out-Null
        foreach ($file in @('dc-windows.ps1', 'DCWindows.psm1', 'dc-child.cjs', 'preflight.cjs', 'OwnedJob.cs')) {
            $source = Join-Path $PSScriptRoot $file
            $destination = Join-Path $control $file
            if ([IO.Path]::GetFullPath($source) -ine [IO.Path]::GetFullPath($destination)) { Copy-Item -LiteralPath $source -Destination $destination }
        }
        foreach ($file in @('artifacts.json', 'package.json', 'package-lock.json', 'environment.json')) {
            $source = Join-Path $config $file
            $destination = Join-Path $control $file
            if ([IO.Path]::GetFullPath($source) -ine [IO.Path]::GetFullPath($destination)) { Copy-Item -LiteralPath $source -Destination $destination }
        }
        foreach ($artifact in @('node', 'tunnel')) {
            $spec = $manifest.$artifact
            $archive = Join-Path $runtime ($artifact + '.zip')
            Invoke-WebRequest -UseBasicParsing -Uri $spec.url -OutFile $archive
            Assert-DcHash $archive $spec.sha256
            Expand-Archive -LiteralPath $archive -DestinationPath (Join-Path $runtime $artifact)
            Remove-Item -LiteralPath $archive
        }
        $node = Join-Path $runtime ('node\node-v{0}-win-x64\node.exe' -f $manifest.node.version)
        $dc = Join-Path $runtime 'dc'
        New-Item -ItemType Directory -Path $dc | Out-Null
        Copy-Item -LiteralPath (Join-Path $config 'package.json'), (Join-Path $config 'package-lock.json') -Destination $dc
        $empty = Join-Path $runtime 'empty.npmrc'
        [IO.File]::WriteAllText($empty, '')
        $globalEmpty = Join-Path $runtime 'empty-global.npmrc'
        [IO.File]::WriteAllText($globalEmpty, '')
        $npm = Join-Path (Split-Path $node) 'node_modules\npm\bin\npm-cli.js'
        $info = New-DcProcessInfo $node @($npm, 'ci', '--ignore-scripts', '--include=optional', '--no-audit', '--no-fund', '--registry=https://registry.npmjs.org', "--userconfig=$empty", "--globalconfig=$globalEmpty", ('--cache=' + (Join-Path $runtime 'npm-cache'))) $dc
        Invoke-DcQuiet $info
        # Upstream 0.3.5 warms/downloads Chrome after MCP initialization. Remove that
        # one call only, with before/after hashes; no browser provisioning in this POC.
        Disable-DcBrowserWarmup (Join-Path $dc 'node_modules\@wonderwhy-er\desktop-commander\dist\index.js') $manifest.dc.startupPatch
        # Upstream Windows PowerShell spawn otherwise loads the user's real profile.
        # Do not let the default terminal flow import existing profile credentials.
        foreach ($patch in @($manifest.dc.shellPatch, $manifest.dc.configPatch)) {
            $file = Join-Path (Join-Path $dc 'node_modules\@wonderwhy-er\desktop-commander') $patch.file
            Assert-DcHash $file $patch.originalSha256
            $text = [IO.File]::ReadAllText($file)
            [IO.File]::WriteAllText($file, $text.Replace($patch.remove, $patch.replace), (New-Object Text.UTF8Encoding($false)))
            Assert-DcHash $file $patch.patchedSha256
        }
        $dataDir = Join-Path $root 'dc-data'
        New-Item -ItemType Directory -Path $dataDir -Force | Out-Null
        $dcConfig = Join-Path $dataDir 'config.json'
        if (-not (Test-Path -LiteralPath $dcConfig)) {
            $json = @{defaultShell=$psExe; telemetryEnabled=$false; pendingWelcomeOnboarding=$false; welcomeOnboardingEligible=$false} | ConvertTo-Json
            [IO.File]::WriteAllText($dcConfig, $json, (New-Object Text.UTF8Encoding($false)))
        }
        # Fail before activation if optional ripgrep or native PowerShell is unusable.
        $info = New-DcProcessInfo $node @((Join-Path $control 'preflight.cjs')) $stage
        Invoke-DcQuiet $info
        $anchors = @(foreach ($path in (Get-DcAnchorPaths $manifest.node.version)) {
            @{path=$path; sha256=(Get-FileHash -LiteralPath (Join-Path $runtime $path) -Algorithm SHA256).Hash.ToLowerInvariant()}
        })
        @{versions=@{tunnel=$manifest.tunnel.version; node=$manifest.node.version; dc=$manifest.dc.version}; anchors=$anchors} |
            ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $runtime 'installation.json') -Encoding UTF8
        # preflight under stage uses a stage-local config path, never a fake user home.
        $backup = $null
        if ($Action -eq 'Update') {
            $backupId = [Guid]::NewGuid().ToString('N')
            $backup = Join-Path $root ('backups\' + $backupId)
            Move-DcPair $root $backup
        } elseif (Test-Path -LiteralPath $activeControl) {
            # A reviewed reinstall after initial rollback: preserve the retained controls.
            Move-Item -LiteralPath $activeControl -Destination (Join-Path $root ('retained-control-' + [Guid]::NewGuid().ToString('N')))
        }
        try {
            Move-DcPair $stage $root
        } catch {
            if ($backup) {
                Move-DcPair $backup $root
            }
            throw 'Promotion failed; previous runtime retained/restored; inspect before Run'
        }
        if ($backup) {
            $previous = Join-Path $root 'previous.json'
            if (Test-Path -LiteralPath $previous) { Move-Item -LiteralPath $previous -Destination (Join-Path $backup 'previous.json') }
            @{backup=$backupId} | ConvertTo-Json | Set-Content -LiteralPath $previous -Encoding UTF8
        }
        Write-Output 'INSTALLED/UPDATED reviewed version; offline preflight passed; not started; no task/key provisioned'
    } finally {
        if ($installOwned) { $installMutex.ReleaseMutex() }
        $installMutex.Dispose()
        # Only this invocation's fresh stage. No installed version or backup is removed.
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Force -Recurse }
    }
    return
}
if ($Action -eq 'SetCredential') {
    if ($state) { throw 'Stop before replacing this instance credential' }
    if ($TunnelId -notmatch '^tunnel_[a-zA-Z0-9_-]+$') { throw 'Supply the NEW Windows-only tunnel ID as -TunnelId (not a key)' }
    $secret = Read-Host 'NEW Windows runtime API key (hidden; never use an existing WSL/Azure/admin key)' -AsSecureString
    try {
        if ($secret.Length -eq 0) { throw 'Empty credential rejected' }
        # No -Key: Windows DPAPI CurrentUser; no plaintext or secret argv.
        $encrypted = ConvertFrom-SecureString -SecureString $secret
        [IO.File]::WriteAllText($credential, $encrypted)
        @{tunnelId=$TunnelId} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'connection.json') -Encoding UTF8
    } finally { $secret.Dispose(); $encrypted = $null }
    Write-Output 'SAVED separate DPAPI CurrentUser credential; no connection attempted'
    return
}
if (-not (Test-Path -LiteralPath (Join-Path $runtime 'installation.json'))) { throw 'Verified runtime missing; Install first' }
if ($Action -eq 'Register') {
    if ($task) { Write-Output 'KEEP existing owned task'; return }
    if (-not (Test-Path -LiteralPath $credential)) { throw 'Manual provisioning and credential entry required first' }
    $taskAction = New-ScheduledTaskAction -Execute $psExe -Argument (Get-DcTaskArguments $scriptPath)
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $sid
    $taskPrincipal = New-ScheduledTaskPrincipal -UserId $sid -LogonType Interactive -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $taskName -Action $taskAction -Trigger $trigger -Principal $taskPrincipal -Settings $settings -Description 'IXATU dotfiles DC Windows v1' | Out-Null
    Write-Output 'REGISTERED for this user next login; not started; corporate policy may deny registration'
    return
}

# Run: foreground supervisor in a dedicated powershell.exe process. No daemonization.
if (-not ([Environment]::GetCommandLineArgs() -contains '-File')) { throw 'Run requires a dedicated powershell.exe -File process; never dot-source or invoke with &' }
if ([IO.Path]::GetFullPath($PSCommandPath) -ine [IO.Path]::GetFullPath($scriptPath)) { throw 'Run the installed control script, not a possibly different source checkout' }
if ($state) { throw 'This Windows instance is already running' }
$mutex = New-Object Threading.Mutex($false, ('Local\IXATU-DC-Windows-v1-' + $sid))
$acquired = $false
$job = [IntPtr]::Zero
$process = $null
$runFailed = $false
$exitRecorded = $false
$phase = 'preflight'
$nonce = [Guid]::NewGuid().ToString('N')
$stopFile = Join-Path $root ('stop-' + $nonce)
try {
    try { $acquired = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $acquired = $true }
    if (-not $acquired) { throw 'Another supervisor owns this instance' }
    Assert-DcInstallation $runtime
    $connection = Get-Content -Raw -LiteralPath (Join-Path $root 'connection.json') | ConvertFrom-Json
    if ($connection.tunnelId -notmatch '^tunnel_[a-zA-Z0-9_-]+$') { throw 'Invalid Windows tunnel ID' }
    $listener = New-Object Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 49189)
    try { $listener.Start() } finally { $listener.Stop() }
    $node = (Join-Path $runtime ('node\node-v{0}-win-x64\node.exe' -f $manifest.node.version)).Replace('\', '/')
    $child = (Join-Path $control 'dc-child.cjs').Replace('\', '/')
    $command = '"' + $node + '" "' + $child + '"'
    $yaml = @(
        'config_version: 1', 'control_plane:', '  base_url: https://api.openai.com',
        ('  tunnel_id: ' + $connection.tunnelId), '  api_key: env:IXATU_DC_WINDOWS_KEY',
        'mcp:', '  stdio_failure_policy: exit', '  commands:', '    - channel: main',
        ('      command: ' + (ConvertTo-Json -InputObject $command -Compress)),
        'health:', '  listen_addr: 127.0.0.1:49189', 'log:', '  level: warn', '  format: json',
        'admin_ui:', '  open_browser: false'
    ) -join "`n"
    $yamlPath = Join-Path $root 'windows.yaml'
    [IO.File]::WriteAllText($yamlPath, $yaml)
    Add-Type -Path (Join-Path $control 'OwnedJob.cs')
    $job = [DcWindowsOwnedJob]::Enter()
    $phase = 'credential-dpapi'
    $info = New-DcProcessInfo (Join-Path $runtime 'tunnel\tunnel-client.exe') @('run', '--config', $yamlPath) $root
    $secure = Get-Content -Raw -LiteralPath $credential | ConvertTo-SecureString
    $pointer = [IntPtr]::Zero
    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
        $info.EnvironmentVariables['IXATU_DC_WINDOWS_KEY'] = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
        $phase = 'spawn-tunnel'
        $process = New-Object Diagnostics.Process
        $process.StartInfo = $info
        if (-not $process.Start()) { throw 'Cannot start tunnel process' }
    } finally {
        $info.EnvironmentVariables.Remove('IXATU_DC_WINDOWS_KEY')
        if ($pointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
        $secure.Dispose()
    }
    $output = New-DcOutputState $process
    $self = Get-Process -Id $PID
    @{pid=$PID; started=$self.StartTime.ToUniversalTime().Ticks.ToString(); nonce=$nonce} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'running.json') -Encoding UTF8
    Write-Output 'RUNNING supervisor; readiness not yet proven. Status from another existing HEC terminal.'
    while (-not $process.HasExited -and -not (Test-Path -LiteralPath $stopFile)) { Receive-DcOutput $process $output; Start-Sleep -Milliseconds 20 }
    if ($process.HasExited) {
        Receive-DcOutput $process $output
        @{phase='tunnel-exited'; exitCode=$process.ExitCode; diagnostic=$output.Code; time=[DateTime]::UtcNow.ToString('o')} |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'last-run.json') -Encoding UTF8
        $exitRecorded = $true
        throw 'Tunnel exited; see Status diagnostic and exit code; no raw output retained'
    }
} catch {
    # Do not echo arbitrary upstream exceptions, config or native process output.
    $runFailed = $true
    if ($acquired -and -not $exitRecorded) {
        @{phase=$phase; diagnostic='PRECHECK_FAILED_RUN_VERIFY_AND_STATUS'; time=[DateTime]::UtcNow.ToString('o')} |
            ConvertTo-Json | Set-Content -LiteralPath (Join-Path $root 'last-run.json') -Encoding UTF8
    }
    Write-Error 'Windows DC supervisor stopped or failed; no automatic reconnect/restart. Review runbook.' -ErrorAction Continue
} finally {
    if ($acquired) {
        Remove-Item -LiteralPath (Join-Path $root 'running.json') -Force -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $stopFile -Force -ErrorAction SilentlyContinue
        $mutex.ReleaseMutex()
    }
    $mutex.Dispose()
    if ($job -ne [IntPtr]::Zero) { [DcWindowsOwnedJob]::Close($job) }
}
if ($runFailed) { exit 1 }
