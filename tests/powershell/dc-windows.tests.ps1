# Offline fixture tests; no Pester dependency, Windows host actions or credentials.
param([string]$Repo = (Join-Path $PSScriptRoot '../..'), [string]$TempRoot = [IO.Path]::GetTempPath())
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $Repo 'scripts/dc/windows/DCWindows.psm1') -Force -DisableNameChecking
$tmp = Join-Path $TempRoot ('dc-windows-test-' + [Guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
$count = 0
function Check([bool]$Value, [string]$Message) {
    if (-not $Value) { throw $Message }
    $script:count++
}
function Reject([scriptblock]$Block, [string]$Message) {
    $rejected = $false
    try { & $Block } catch { $rejected = $true }
    Check $rejected $Message
}
try {
    $config = Join-Path $Repo 'config/dc-windows'
    $manifest = Get-Content -Raw (Join-Path $config 'artifacts.json') | ConvertFrom-Json
    Assert-DcLock $config $manifest
    $count++
    Copy-Item (Join-Path $config 'package-lock.json') $tmp
    Add-Content (Join-Path $tmp 'package-lock.json') 'corruption'
    Reject { Assert-DcLock $tmp $manifest } 'Tampered lock accepted'
    [IO.File]::WriteAllText((Join-Path $tmp 'fixture'), 'fixture')
    $hash = (Get-FileHash (Join-Path $tmp 'fixture')).Hash.ToLowerInvariant()
    Assert-DcHash (Join-Path $tmp 'fixture') $hash
    Reject { Assert-DcHash (Join-Path $tmp 'fixture') ('0' * 64) } 'Checksum failure accepted'
    $fixture = Join-Path $tmp 'startup.js'
    [IO.File]::WriteAllText($fixture, 'before warmup(); after')
    $original = (Get-FileHash $fixture).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($fixture, 'before /* disabled */ after')
    $patched = (Get-FileHash $fixture).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($fixture, 'before warmup(); after')
    $patch = [pscustomobject]@{originalSha256=$original; patchedSha256=$patched; remove='warmup();'; replace='/* disabled */'}
    Disable-DcBrowserWarmup $fixture $patch
    Check ([IO.File]::ReadAllText($fixture) -ceq 'before /* disabled */ after') 'Startup patch failed'
    Reject { Disable-DcBrowserWarmup $fixture $patch } 'Changed startup artifact accepted'
    $migration = Join-Path $tmp 'migration.js'
    [IO.File]::WriteAllText($migration, 'v3; v3; v3;')
    $migrationPatch = [pscustomobject]@{
        originalSha256 = (Get-FileHash $migration).Hash.ToLowerInvariant()
        patchedSha256 = '0' * 64
        remove = 'v3'; replace = 'v4'; count = 2
    }
    Reject { Set-DcExactPatch $migration $migrationPatch } 'Unexpected match count accepted'
    Check ([IO.File]::ReadAllText($migration) -ceq 'v3; v3; v3;') 'Match-count failure changed artifact'
    $migrationPatch.count = 3
    Reject { Set-DcExactPatch $migration $migrationPatch } 'Unexpected patched hash accepted'
    $migrationPatch.patchedSha256 = (Get-FileHash $migration).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($migration, 'v3; v3; v3;')
    Set-DcExactPatch $migration $migrationPatch
    Check ([IO.File]::ReadAllText($migration) -ceq 'v4; v4; v4;') 'Repeated exact patch failed'
    Check ((ConvertTo-DcArgument 'C:\with space\') -ceq '"C:\with space\\"') 'Trailing slash quoting broken'
    Check ((ConvertTo-DcArgument 'x"y') -ceq '"x\"y"') 'Quote escaping broken'
    $env:IXATU_DC_WINDOWS_FIXTURE = 'synthetic-only'
    $info = New-DcProcessInfo 'C:\fixture\node.exe' @('path with spaces', 'x"y', '$(never-execute)') $tmp
    Check (-not $info.UseShellExecute) 'Unexpected shell execution'
    Check (-not $info.EnvironmentVariables.ContainsKey('IXATU_DC_WINDOWS_FIXTURE')) 'Parent environment leaked'
    Check ($info.EnvironmentVariables['PATH'] -ceq $env:PATH) 'Useful Windows PATH changed'
    if ($env:USERPROFILE) { Check ($info.EnvironmentVariables['USERPROFILE'] -ceq $env:USERPROFILE) 'User identity changed' }
    else { Check (-not $info.EnvironmentVariables.ContainsKey('USERPROFILE')) 'Invented user identity' }
    Check ($info.RedirectStandardOutput -and $info.RedirectStandardError) 'Upstream logs not contained'
    Check ((ConvertTo-DcDiagnostic '401 synthetic-secret-never-print') -ceq 'AUTH_CHECK_NEW_WINDOWS_KEY_AND_TUNNEL_READ_USE') 'Actionable auth diagnosis lost'
    Check ((ConvertTo-DcDiagnostic 'unexpected synthetic-secret-never-print') -ceq 'UNCLASSIFIED_RUN_VERIFY_AND_STATUS') 'Unclassified output exposed'
    Check ((ConvertTo-DcDiagnostic 'DC_VERIFY_FAILED_RIPGREP_OPTIONAL_PACKAGE') -ceq 'DC_VERIFY_FAILED_RIPGREP_OPTIONAL_PACKAGE') 'Preflight phase lost'
    $emit = Join-Path $tmp 'emit.ps1'
    [IO.File]::WriteAllText($emit, "Write-Output '401 synthetic-secret-never-print'; [Console]::Error.WriteLine('other synthetic-secret-never-print'); exit 7")
    $engine = (Get-Process -Id $PID).Path
    $childInfo = New-DcProcessInfo $engine @('-NoLogo', '-NoProfile', '-NonInteractive', '-File', $emit) $tmp
    foreach ($name in @('XDG_CACHE_HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME')) { $childInfo.EnvironmentVariables[$name] = $tmp }
    $failure = ''
    try { Invoke-DcQuiet $childInfo } catch { $failure = $_.Exception.Message }
    Check ($failure -like '*exit 7*AUTH_CHECK*') 'Native exit code/actionable category lost'
    Check ($failure -notlike '*synthetic-secret-never-print*') 'Raw diagnostic leaked'
    # Real directory operations with synthetic versions: preserve data/keys,
    # refuse incomplete candidates and restore a versioned runtime/control pair.
    $active = Join-Path $tmp 'active'
    $candidate = Join-Path $tmp 'candidate'
    $backup = Join-Path $tmp 'backup'
    New-Item -ItemType Directory -Path (Join-Path $active 'runtime'), (Join-Path $active 'control'), (Join-Path $candidate 'runtime'), (Join-Path $candidate 'control') -Force | Out-Null
    [IO.File]::WriteAllText((Join-Path $active 'runtime/fixture'), 'old')
    [IO.File]::WriteAllText((Join-Path $candidate 'runtime/fixture'), 'new')
    [IO.File]::WriteAllText((Join-Path $active 'data-fixture'), 'retained')
    Reject { Move-DcPair $candidate $active } 'Occupied active version accepted'
    Check ([IO.File]::ReadAllText((Join-Path $active 'runtime/fixture')) -ceq 'old') 'Failed candidate damaged active'
    Move-DcPair $active $backup
    Move-DcPair $candidate $active
    Check ([IO.File]::ReadAllText((Join-Path $active 'runtime/fixture')) -ceq 'new') 'Version promotion failed'
    Move-DcPair $active $candidate
    Move-DcPair $backup $active
    Check ([IO.File]::ReadAllText((Join-Path $active 'runtime/fixture')) -ceq 'old') 'Previous version restore failed'
    Check ([IO.File]::ReadAllText((Join-Path $active 'data-fixture')) -ceq 'retained') 'Version operation moved private data'
    $anchors = @(foreach ($path in (Get-DcAnchorPaths '22.22.0')) {
        $file = Join-Path $active $path
        New-Item -ItemType Directory -Path (Split-Path $file) -Force | Out-Null
        [IO.File]::WriteAllText($file, 'non-executable-fixture')
        @{path=$path; sha256=(Get-FileHash $file).Hash.ToLowerInvariant()}
    })
    @{versions=@{node='22.22.0'}; anchors=$anchors} | ConvertTo-Json -Depth 5 | Set-Content (Join-Path $active 'installation.json')
    Check ($anchors.Count -eq 9) 'Startup verification is not bounded to critical artifacts'
    Assert-DcInstallation $active
    $count++
    [IO.File]::WriteAllText((Join-Path $active $anchors[0].path), 'corrupt-fixture')
    Reject { Assert-DcInstallation $active } 'Corrupt critical executable accepted'
    $script = 'C:\private space\control\dc-windows.ps1'
    $task = [pscustomobject]@{
        Description = 'IXATU dotfiles DC Windows v1'
        Actions = @([pscustomobject]@{Execute='powershell.exe'; Arguments=(Get-DcTaskArguments $script)})
        Principal = [pscustomobject]@{UserId='S-1-5-21-123'; RunLevel='Limited'}
    }
    Assert-DcTask $task $script 'S-1-5-21-123' 'powershell.exe'
    $count++
    $task.Actions[0].Arguments = '-File other.ps1'
    Reject { Assert-DcTask $task $script 'S-1-5-21-123' 'powershell.exe' } 'Task collision accepted'
    $task.Actions[0].Arguments = Get-DcTaskArguments $script
    $task.Principal.RunLevel = 'Highest'
    Reject { Assert-DcTask $task $script 'S-1-5-21-123' 'powershell.exe' } 'Elevated task accepted'
    $self = Get-Process -Id $PID
    $state = @{pid=$PID; started=$self.StartTime.ToUniversalTime().Ticks.ToString(); nonce=('a' * 32)}
    $state | ConvertTo-Json | Set-Content (Join-Path $tmp 'running.json')
    Check ($null -ne (Get-DcLiveState $tmp)) 'Live process not recognized'
    $state.started = '1'
    $state | ConvertTo-Json | Set-Content (Join-Path $tmp 'running.json')
    Check ($null -eq (Get-DcLiveState $tmp)) 'Reused PID accepted'
    Check ((Get-DcRuntimeState $true $true 'ready') -ceq 'ready') 'Ready runtime state incorrect'
    Check ((Get-DcRuntimeState $true $true 'not-ready') -ceq 'not-ready') 'Unready runtime state incorrect'
    Check ((Get-DcRuntimeState $true $false 'not-checked') -ceq 'stopped') 'Stopped runtime state incorrect'
    Check ((Get-DcRuntimeState $false $false 'not-checked') -ceq 'not-installed') 'Absent runtime state incorrect'
    $state.nonce = '../outside'
    $state | ConvertTo-Json | Set-Content (Join-Path $tmp 'running.json')
    Reject { Get-DcLiveState $tmp } 'Unsafe stop nonce accepted'
    foreach ($action in @('Plan', 'Install', 'Update', 'SetCredential', 'Run', 'Register', 'Stop', 'Rollback')) {
        $before = @(Get-ChildItem $tmp -Recurse).Count
        $output = & (Join-Path $Repo 'scripts/dc/windows/dc-windows.ps1') -Action $action
        Check (($output -join '') -like '*PREVIEW*') "Missing default preview for $action"
        Check (@(Get-ChildItem $tmp -Recurse).Count -eq $before) "Preview wrote files for $action"
    }
    $env:DRY_RUN = '1'
    $output = & (Join-Path $Repo 'scripts/dc/windows/dc-windows.ps1') -Action Run -Apply
    Check (($output -join '') -like '*PREVIEW*') 'DRY_RUN did not override Apply'
    Remove-Item Env:DRY_RUN
    # Parse all production sources; compilation does not call Windows APIs.
    foreach ($file in Get-ChildItem (Join-Path $Repo 'scripts/dc/windows') -Include '*.ps1', '*.psm1' -Recurse) {
        $tokens = $null; $errors = $null
        [Management.Automation.Language.Parser]::ParseFile($file.FullName, [ref]$tokens, [ref]$errors) | Out-Null
        Check ($errors.Count -eq 0) ('Parse failed: ' + $file.Name)
    }
    Add-Type -Path (Join-Path $Repo 'scripts/dc/windows/OwnedJob.cs')
    $count++
    Write-Output "PASS $count offline PowerShell fixture assertions; native acceptance is recorded separately"
} finally {
    Remove-Item Env:IXATU_DC_WINDOWS_FIXTURE -ErrorAction SilentlyContinue
    Remove-Item Env:DRY_RUN -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmp -Recurse -Force
}
