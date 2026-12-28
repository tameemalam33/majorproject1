param(
    [ValidateSet("Start", "Stop", "Status")]
    [string]$Action = "Start"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$backendRoot = Join-Path $repoRoot "backend"
$frontendRoot = Join-Path $repoRoot "frontend"
$pythonPath = Join-Path $backendRoot ".venv\Scripts\python.exe"
$viteEntry = Join-Path $frontendRoot "node_modules\vite\bin\vite.js"
$stateRoot = Join-Path $env:TEMP "mediqo-local-dev"
$manifestPath = Join-Path $stateRoot "servers.json"
$backendStdout = Join-Path $stateRoot "backend.stdout.log"
$backendStderr = Join-Path $stateRoot "backend.stderr.log"
$frontendStdout = Join-Path $stateRoot "frontend.stdout.log"
$frontendStderr = Join-Path $stateRoot "frontend.stderr.log"
$backendPort = 8000
$frontendPort = 5173

function Get-ListenerProcesses([int]$Port) {
    $owners = @()
    foreach ($line in @(& netstat -ano -p tcp)) {
        if ([string]$line -match "^\s*TCP\s+\S+:$Port\s+\S+\s+LISTENING\s+(\d+)\s*$") {
            $owners += [int]$Matches[1]
        }
    }
    @($owners | Select-Object -Unique)
}

function Get-ProcessRecord([int]$ProcessId) {
    try { Get-Process -Id $ProcessId -ErrorAction Stop } catch { $null }
}

function Test-OwnedProcess($Record) {
    if (-not $Record) { return $false }
    $current = Get-ProcessRecord ([int]$Record.id)
    if (-not $current) { return $false }
    if ([string]$current.Path -ne [string]$Record.executable) { return $false }
    $started = [DateTimeOffset]::FromUnixTimeMilliseconds([long]$Record.start_unix_ms).UtcDateTime
    try { $actualStarted = (Get-Process -Id ([int]$Record.id)).StartTime.ToUniversalTime() } catch { return $false }
    return [Math]::Abs(($actualStarted - $started).TotalSeconds) -lt 3
}

function Stop-OwnedRecord($Record) {
    if (Test-OwnedProcess $Record) {
        Stop-Process -Id ([int]$Record.id) -ErrorAction Stop
        Write-Output "Stopped Mediqo-owned process $($Record.id)."
    }
    foreach ($listener in @($Record.listeners)) {
        if (Test-OwnedProcess $listener) {
            Stop-Process -Id ([int]$listener.id) -ErrorAction Stop
            Write-Output "Stopped Mediqo-owned listener process $($listener.id)."
        }
    }
}

function New-ProcessIdentity([int]$ProcessId) {
    $process = Get-Process -Id $ProcessId -ErrorAction Stop
    [ordered]@{
        id = $process.Id
        executable = $process.Path
        start_unix_ms = ([DateTimeOffset]$process.StartTime.ToUniversalTime()).ToUnixTimeMilliseconds()
    }
}

function Read-EnvKeys([string]$Path) {
    $keys = @{}
    foreach ($line in Get-Content -LiteralPath $Path) {
        if ($line -match '^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
            $value = $matches[2].Trim().Trim('"').Trim("'")
            $keys[$matches[1]] = -not [string]::IsNullOrWhiteSpace($value)
        }
    }
    return $keys
}

function Assert-EnvKey($Keys, [string]$Key, [string]$File) {
    if (-not $Keys.ContainsKey($Key) -or -not $Keys[$Key]) {
        throw "$File is missing $Key. Add it locally, then rerun this script. Secret values are never printed."
    }
}

function Wait-Http([string]$Url, [int]$TimeoutSeconds, [int[]]$AcceptedStatus = @(200)) {
    $deadline = [DateTimeOffset]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTimeOffset]::UtcNow -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($AcceptedStatus -contains [int]$response.StatusCode) { return $response }
        } catch {
            if ($_.Exception.Response -and $AcceptedStatus -contains [int]$_.Exception.Response.StatusCode) {
                return $_.Exception.Response
            }
        }
        Start-Sleep -Milliseconds 400
    }
    throw "Readiness check timed out for $Url. Review logs under $stateRoot."
}

if ($Action -eq "Stop") {
    if (-not (Test-Path -LiteralPath $manifestPath)) { Write-Output "No Mediqo server manifest found; nothing was stopped."; exit 0 }
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if ([string]$manifest.repo_root -ne $repoRoot) { throw "The saved server manifest belongs to a different project path." }
    Stop-OwnedRecord $manifest.frontend
    Stop-OwnedRecord $manifest.backend
    Remove-Item -LiteralPath $manifestPath -Force
    Write-Output "Mediqo local servers stopped. Logs remain in $stateRoot."
    exit 0
}

if (-not (Test-Path -LiteralPath $manifestPath)) {
    Write-Output "Mediqo server manifest: not running from this startup script."
    Write-Output "Frontend port listeners: $((Get-ListenerProcesses $frontendPort) -join ', ')"
    Write-Output "Backend port listeners: $((Get-ListenerProcesses $backendPort) -join ', ')"
    if ($Action -eq "Status") { exit 0 }
}

if ($Action -eq "Status") {
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    Write-Output "Frontend owned and running: $(Test-OwnedProcess $manifest.frontend)"
    Write-Output "Backend owned and running: $(Test-OwnedProcess $manifest.backend)"
    Write-Output "Frontend URL: http://127.0.0.1:$frontendPort"
    Write-Output "Backend readiness URL: http://127.0.0.1:$backendPort/api/health/ready/"
    Write-Output "Logs: $stateRoot"
    exit 0
}

if (Test-Path -LiteralPath $manifestPath) {
    $existingManifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    if ([string]$existingManifest.repo_root -eq $repoRoot -and
        (Test-OwnedProcess $existingManifest.backend) -and
        (Test-OwnedProcess $existingManifest.frontend)) {
        Write-Output "Mediqo is already running from this startup script."
        Write-Output "Frontend: http://127.0.0.1:$frontendPort"
        Write-Output "Backend readiness: http://127.0.0.1:$backendPort/api/health/ready/"
        exit 0
    }
    throw "A stale or partial Mediqo server manifest exists. Run .\START_MEDIQO.ps1 -Action Stop; it will stop only processes whose identity matches the saved manifest."
}

if (-not (Test-Path -LiteralPath (Join-Path $backendRoot ".env"))) { throw "Missing backend/.env. Copy backend/.env.example and set local/staging values without sharing them." }
if (-not (Test-Path -LiteralPath (Join-Path $frontendRoot ".env"))) { throw "Missing frontend/.env. Copy frontend/.env.example and set the public Supabase URL/key and API URL." }
if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw "Backend virtual environment is missing: $pythonPath" }
if (-not (Test-Path -LiteralPath $viteEntry -PathType Leaf)) { throw "Vite dependencies are missing. Install the existing frontend dependencies before starting." }
$nodePath = (Get-Command node.exe -ErrorAction Stop).Source
$backendKeys = Read-EnvKeys (Join-Path $backendRoot ".env")
$frontendKeys = Read-EnvKeys (Join-Path $frontendRoot ".env")
foreach ($key in @("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY")) { Assert-EnvKey $backendKeys $key "backend/.env" }
foreach ($key in @("VITE_SUPABASE_URL", "VITE_SUPABASE_PUBLISHABLE_KEY", "VITE_API_BASE_URL")) { Assert-EnvKey $frontendKeys $key "frontend/.env" }
if (-not ($backendKeys.ContainsKey("DATABASE_URL") -or $backendKeys.ContainsKey("DB_HOST"))) {
    throw "backend/.env must configure DATABASE_URL or DB_HOST."
}

$frontendOwners = @(Get-ListenerProcesses $frontendPort)
$backendOwners = @(Get-ListenerProcesses $backendPort)
if ($frontendOwners.Count -gt 0 -or $backendOwners.Count -gt 0) {
    throw "A required port is already listening (5173 PID(s): $($frontendOwners -join ', '); 8000 PID(s): $($backendOwners -join ', ')). No process was started or stopped. Inspect with netstat -ano -p tcp."
}

New-Item -ItemType Directory -Path $stateRoot -Force | Out-Null
Push-Location -LiteralPath $backendRoot
try {
    & $pythonPath manage.py check
    if ($LASTEXITCODE -ne 0) { throw "Django system check failed. No servers were started." }
    $migrationOutput = & $pythonPath manage.py showmigrations core 2>&1
    if ($LASTEXITCODE -ne 0) { throw "Read-only migration inspection failed. No servers were started; check database connectivity without applying migrations." }
    $pending = @($migrationOutput | Where-Object { [string]$_ -match '^\s*\[ \]' })
    if ($pending.Count -gt 0) {
        Write-Warning "$($pending.Count) core migrations are unapplied. Startup will not apply them; newer dashboard features may fail until an authorized migration rollout."
    } else { Write-Output "Core migrations are current." }
} finally { Pop-Location }

$backendProcess = $null
$frontendProcess = $null
try {
    $backendProcess = Start-Process -FilePath $pythonPath -ArgumentList @("manage.py", "runserver", "127.0.0.1:$backendPort", "--noreload") `
        -WorkingDirectory $backendRoot -RedirectStandardOutput $backendStdout -RedirectStandardError $backendStderr -PassThru -WindowStyle Hidden
    $frontendProcess = Start-Process -FilePath $nodePath -ArgumentList @($viteEntry, "--host", "127.0.0.1", "--port", "$frontendPort", "--strictPort") `
        -WorkingDirectory $frontendRoot -RedirectStandardOutput $frontendStdout -RedirectStandardError $frontendStderr -PassThru -WindowStyle Hidden

    $portDeadline = [DateTimeOffset]::UtcNow.AddSeconds(10)
    do {
        if ($backendProcess.HasExited) {
            $detail = if (Test-Path $backendStderr) { Get-Content $backendStderr -Tail 12 | Out-String } else { "" }
            throw "Django exited during startup. $detail"
        }
        if ($frontendProcess.HasExited) {
            $detail = if (Test-Path $frontendStderr) { Get-Content $frontendStderr -Tail 12 | Out-String } else { "" }
            throw "Vite exited during startup. $detail"
        }
        $backendListeners = @(Get-ListenerProcesses $backendPort)
        $frontendListeners = @(Get-ListenerProcesses $frontendPort)
        if ($backendListeners.Count -gt 0 -and $frontendListeners.Count -gt 0) { break }
        Start-Sleep -Milliseconds 250
    } while ([DateTimeOffset]::UtcNow -lt $portDeadline)
    if ($backendListeners.Count -lt 1 -or $frontendListeners.Count -lt 1) {
        throw "The started processes did not acquire both required ports. No existing listener was stopped."
    }

    $backendRecord = [ordered]@{
        id = $backendProcess.Id; executable = $pythonPath; command_marker = "manage.py runserver 127.0.0.1:$backendPort --noreload"
        start_unix_ms = ([DateTimeOffset]$backendProcess.StartTime.ToUniversalTime()).ToUnixTimeMilliseconds()
        listeners = @((Get-ListenerProcesses $backendPort) | ForEach-Object { New-ProcessIdentity $_ })
    }
    $frontendRecord = [ordered]@{
        id = $frontendProcess.Id; executable = $nodePath; command_marker = "vite.js --host 127.0.0.1 --port $frontendPort --strictPort"
        start_unix_ms = ([DateTimeOffset]$frontendProcess.StartTime.ToUniversalTime()).ToUnixTimeMilliseconds()
        listeners = @((Get-ListenerProcesses $frontendPort) | ForEach-Object { New-ProcessIdentity $_ })
    }
    $manifest = [ordered]@{ repo_root = $repoRoot; backend = $backendRecord; frontend = $frontendRecord }
    $manifest | ConvertTo-Json -Depth 4 | Set-Content -LiteralPath $manifestPath -Encoding UTF8

    $backendReadyResponse = Wait-Http "http://127.0.0.1:$backendPort/api/health/ready/" 45 @(200, 503)
    Wait-Http "http://127.0.0.1:$frontendPort/" 45 @(200) | Out-Null
    Write-Output "Mediqo is running."
    Write-Output "Frontend: http://127.0.0.1:$frontendPort"
    Write-Output "Backend readiness: http://127.0.0.1:$backendPort/api/health/ready/"
    Write-Output "Database and migration readiness: $(if ([int]$backendReadyResponse.StatusCode -eq 200) { 'ready' } else { 'unavailable or migrations pending; inspect the migration status above and private backend logs' })"
    Write-Output "Migration check: $($pending.Count) core migrations pending; none were applied."
    Write-Output "Backend logs: $backendStdout and $backendStderr"
    Write-Output "Frontend logs: $frontendStdout and $frontendStderr"
    Write-Output "Shutdown: .\START_MEDIQO.ps1 -Action Stop"
} catch {
    if ($frontendProcess -and $frontendProcess.Id) { Stop-Process -Id $frontendProcess.Id -ErrorAction SilentlyContinue }
    if ($backendProcess -and $backendProcess.Id) { Stop-Process -Id $backendProcess.Id -ErrorAction SilentlyContinue }
    Remove-Item -LiteralPath $manifestPath -Force -ErrorAction SilentlyContinue
    throw
}
