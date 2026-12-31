param(
    [string]$PostgresBin = "C:\Users\tamee\AppData\Local\Temp\mediqo-sprint4-pg17-b63b3f0afb8345c082f35577d900a777\pgsql\bin",
    [int]$ReadinessTimeoutSeconds = 45,
    [int]$BackendTestTimeoutSeconds = 900,
    [string[]]$BackendTestLabels = @("core")
)

$ErrorActionPreference = "Stop"
$backendTestLabelList = @($BackendTestLabels | ForEach-Object { $_ -split "," } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "../..")).Path
$backendRoot = Join-Path $repositoryRoot "backend"
$pythonPath = Join-Path $backendRoot ".venv\Scripts\python.exe"
$tempRoot = [IO.Path]::GetFullPath($env:TEMP)
$runId = [Guid]::NewGuid().ToString("N")
$ownedRoot = Join-Path $tempRoot "mediqo-sprint5-verify-$runId"
$clusterPath = Join-Path $ownedRoot "data"
$settingsPath = Join-Path $ownedRoot "sprint_settings.py"
$evidenceRoot = Join-Path $tempRoot "mediqo-phase5-verify-evidence-$runId"
$transcriptPath = Join-Path $evidenceRoot "session.txt"
$serverLogPath = Join-Path $evidenceRoot "postgres.log"
$resultPath = Join-Path $evidenceRoot "results.json"
$pgCtl = Join-Path $PostgresBin "pg_ctl.exe"
$initDb = Join-Path $PostgresBin "initdb.exe"
$pgIsReady = Join-Path $PostgresBin "pg_isready.exe"
$pgDump = Join-Path $PostgresBin "pg_dump.exe"
$pgRestore = Join-Path $PostgresBin "pg_restore.exe"
$psql = Join-Path $PostgresBin "psql.exe"
$listenPort = 0
$testDatabaseName = "test_mediqo_sprint5_$($runId.Substring(0, 12))"
$serverStarted = $false
$runStartedAt = [DateTimeOffset]::UtcNow
$databaseEnvNames = @("DATABASE_URL", "DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD", "PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD", "PGSERVICE", "PGSERVICEFILE", "PGSSLMODE", "MEDIQO_DISPOSABLE_TEST_DB", "MEDIQO_EXPECTED_TEST_DB_HOST", "MEDIQO_EXPECTED_TEST_DB_PORT", "MEDIQO_EXPECTED_TEST_DB_NAME")
$previousDatabaseEnv = @{}
foreach ($name in $databaseEnvNames) { $previousDatabaseEnv[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
$results = [ordered]@{
    run_id = $runId
    started_at_utc = $runStartedAt.ToString("o")
    postgres_version = "17"
    port = $null
    cluster_path = $clusterPath
    migration_from = "0016_sprint4_home_care"
    migration_to = "0024_public_review_aggregate_indexes"
    migration_rehearsal = "not_run"
    owner_bootstrap = "not_run"
    migration_consistency = "not_run"
    backup_recovery = "not_run"
    backup_file = $null
    django_check = "not_run"
    deployment_check = "not_run"
    backend_tests = "not_run"
    backend_test_labels = $backendTestLabelList
    backend_test_exit_code = $null
    backend_test_count = $null
    backend_failures = $null
    backend_errors = $null
    backend_skipped = $null
    backend_test_output = $null
    synthetic_performance = "not_run"
    synthetic_performance_output = $null
    cleanup = "not_run"
    failure = $null
}

function Invoke-CheckedProcess {
    param([string]$FilePath, [string[]]$ArgumentList, [string]$WorkingDirectory, [int]$TimeoutSeconds = 120)
    $outputPath = Join-Path $ownedRoot ([Guid]::NewGuid().ToString("N") + ".out")
    $errorPath = Join-Path $ownedRoot ([Guid]::NewGuid().ToString("N") + ".err")
    Push-Location -LiteralPath $WorkingDirectory
    $previousErrorActionPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $FilePath @ArgumentList 1> $outputPath 2> $errorPath
        $exitCode = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $previousErrorActionPreference
        Pop-Location
    }
    $stdout = ""
    $stderr = ""
    if (Test-Path -LiteralPath $outputPath) { $stdout = [string](Get-Content -LiteralPath $outputPath -Raw) }
    if (Test-Path -LiteralPath $errorPath) { $stderr = [string](Get-Content -LiteralPath $errorPath -Raw) }
    Remove-Item -LiteralPath $outputPath, $errorPath -Force -ErrorAction SilentlyContinue
    if ($exitCode -ne 0) {
        throw "Command failed with exit code $exitCode. $FilePath $($ArgumentList -join ' ')`n$stdout`n$stderr"
    }
    $combined = ""
    if (-not [string]::IsNullOrEmpty($stdout)) { $combined += $stdout.TrimEnd() }
    if (-not [string]::IsNullOrEmpty($stderr)) {
        if ($combined) { $combined += "`n" }
        $combined += $stderr.TrimEnd()
    }
    return $combined
}

function Invoke-DjangoCode {
    param([string]$Code, [int]$TimeoutSeconds = 120)
    # Hex keeps PowerShell's Windows process argument quoting from rewriting
    # embedded Python quotes or newlines in the -c payload.
    $hex = [BitConverter]::ToString([Text.Encoding]::UTF8.GetBytes($Code)).Replace("-", "")
    $oneLine = "exec(bytes.fromhex('$hex').decode('utf-8'))"
    Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "shell", "-c", $oneLine) `
        -WorkingDirectory $backendRoot -TimeoutSeconds $TimeoutSeconds
}

try {
    if (-not (Test-Path -LiteralPath $pythonPath -PathType Leaf)) { throw "Backend virtual environment is missing: $pythonPath" }
    foreach ($binary in @($pgCtl, $initDb, $pgIsReady, $pgDump, $pgRestore, $psql)) {
        if (-not (Test-Path -LiteralPath $binary -PathType Leaf)) { throw "PostgreSQL 17 binary is missing: $binary" }
    }
    New-Item -ItemType Directory -Path $ownedRoot -ErrorAction Stop | Out-Null
    New-Item -ItemType Directory -Path (Split-Path -Parent $evidenceRoot) -Force -ErrorAction Stop | Out-Null
    New-Item -ItemType Directory -Path $evidenceRoot -ErrorAction Stop | Out-Null
    Start-Transcript -LiteralPath $transcriptPath -Force | Out-Null

    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    $listener.Start()
    $listenPort = ([Net.IPEndPoint]$listener.LocalEndpoint).Port
    $listener.Stop()
    $results.port = $listenPort

    # Explicitly override every Django/libpq database selector for this child
    # process. Never rely on DATABASE_URL alone: config.settings prefers DB_HOST.
    $env:DB_HOST = "127.0.0.1"
    $env:DB_PORT = "$listenPort"
    $env:DB_NAME = "postgres"
    $env:DB_USER = "mediqo_sprint5"
    $env:DB_PASSWORD = ""
    $env:DATABASE_URL = "postgresql://mediqo_sprint5@127.0.0.1:$listenPort/postgres?sslmode=disable"
    $env:PGHOST = "127.0.0.1"
    $env:PGPORT = "$listenPort"
    $env:PGDATABASE = "postgres"
    $env:PGUSER = "mediqo_sprint5"
    $env:PGPASSWORD = ""
    $env:PGSERVICE = ""
    $env:PGSERVICEFILE = ""
    $env:PGSSLMODE = "disable"

    Invoke-CheckedProcess -FilePath $initDb -ArgumentList @("-D", $clusterPath, "-U", "mediqo_sprint5", "-A", "trust", "-E", "UTF8") `
        -WorkingDirectory $ownedRoot -TimeoutSeconds 120 | Out-Null
    Write-Output "Stage: fresh PostgreSQL 17 cluster initialized."

    $settings = @"
from config.settings import *
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "postgres",
        "USER": "mediqo_sprint5",
        "PASSWORD": "",
        "HOST": "127.0.0.1",
        "PORT": "$listenPort",
        "CONN_MAX_AGE": 0,
        "OPTIONS": {"sslmode": "disable"},
        "TEST": {"NAME": "$testDatabaseName"},
    },
}
SUPABASE_URL = "https://auth.synthetic.invalid"
SUPABASE_PUBLISHABLE_KEY = "synthetic-test-key"
SUPABASE_SECRET_KEY = "synthetic-test-secret"
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
ALLOWED_HOSTS = ["testserver", "localhost", "127.0.0.1"]
"@
    Set-Content -LiteralPath $settingsPath -Value $settings -Encoding UTF8

    $env:PYTHONPATH = "$ownedRoot;$backendRoot"
    $env:DJANGO_SETTINGS_MODULE = "sprint_settings"
    $startOutPath = Join-Path $ownedRoot "pg-start.out"
    $startErrPath = Join-Path $ownedRoot "pg-start.err"
    $startArguments = @("-D", $clusterPath, "-o", "-h 127.0.0.1 -p $listenPort", "-l", $serverLogPath, "-w", "start")
    $startArgumentString = (($startArguments | ForEach-Object { '"' + ([string]$_).Replace('"', '\"') + '"' }) -join " ")
    $startProcess = Start-Process -FilePath $pgCtl -ArgumentList $startArgumentString -WorkingDirectory $backendRoot `
        -RedirectStandardOutput $startOutPath -RedirectStandardError $startErrPath -PassThru -WindowStyle Hidden
    if (-not $startProcess.WaitForExit(90000)) {
        $startProcess.Kill()
        throw "pg_ctl start timed out. See $serverLogPath"
    }
    $startOutput = if (Test-Path -LiteralPath $startOutPath) { Get-Content -LiteralPath $startOutPath -Raw } else { "" }
    $startError = if (Test-Path -LiteralPath $startErrPath) { Get-Content -LiteralPath $startErrPath -Raw } else { "" }
    Remove-Item -LiteralPath $startOutPath, $startErrPath -Force -ErrorAction SilentlyContinue
    $serverStarted = $true
    if ($startOutput -notmatch "server started") { throw "PostgreSQL did not report a successful startup. $startOutput`n$startError" }
    Write-Output "Stage: PostgreSQL started; waiting for readiness."

    $ready = $false
    $readyDeadline = [DateTimeOffset]::UtcNow.AddSeconds($ReadinessTimeoutSeconds)
    while ([DateTimeOffset]::UtcNow -lt $readyDeadline) {
        try {
            Invoke-CheckedProcess -FilePath $pgIsReady -ArgumentList @("-h", "127.0.0.1", "-p", "$listenPort", "-U", "mediqo_sprint5", "-d", "postgres", "-t", "1") `
                -WorkingDirectory $backendRoot -TimeoutSeconds 5 | Out-Null
            $ready = $true
            break
        } catch { }
        Start-Sleep -Milliseconds 300
    }
    if (-not $ready) { throw "Disposable PostgreSQL did not become ready on loopback port $listenPort." }
    Write-Output "Stage: PostgreSQL readiness confirmed on $listenPort."

    $connectionCheck = @'
from django.conf import settings
from django.db import connection
from pathlib import Path
import os
assert connection.vendor == "postgresql"
assert settings.DATABASES["default"]["ENGINE"] == "django.db.backends.postgresql"
assert connection.settings_dict["HOST"] == "127.0.0.1"
assert int(connection.settings_dict["PORT"]) == int(os.environ["SPRINT5_EXPECTED_PORT"])
assert connection.settings_dict["NAME"] == "postgres"
assert connection.settings_dict["USER"] == "mediqo_sprint5"
assert os.environ["DB_HOST"] == "127.0.0.1"
assert os.environ["PGHOST"] == "127.0.0.1"
with connection.cursor() as cursor:
    cursor.execute("SELECT inet_server_addr()::text, inet_server_port()")
    server_host, server_port = cursor.fetchone()
    assert server_host.split("/")[0] == "127.0.0.1" and server_port == int(os.environ["SPRINT5_EXPECTED_PORT"]), (server_host, server_port)
    cursor.execute("SHOW data_directory")
    actual = Path(cursor.fetchone()[0]).resolve()
    expected = Path(os.environ["SPRINT5_EXPECTED_DATA"]).resolve()
    assert actual == expected, (actual, expected)
print("Django target verified against the unique disposable PostgreSQL cluster.")
'@
    $env:SPRINT5_EXPECTED_PORT = "$listenPort"
    $env:SPRINT5_EXPECTED_DATA = $clusterPath
    Invoke-DjangoCode -Code $connectionCheck | Out-Host
    $env:MEDIQO_DISPOSABLE_TEST_DB = "verified"
    $env:MEDIQO_EXPECTED_TEST_DB_HOST = "127.0.0.1"
    $env:MEDIQO_EXPECTED_TEST_DB_PORT = "$listenPort"
    $env:MEDIQO_EXPECTED_TEST_DB_NAME = $testDatabaseName
    Write-Output "Stage: Django connection target verified."

    Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "migrate", "core", "0016_sprint4_home_care", "--noinput") `
        -WorkingDirectory $backendRoot -TimeoutSeconds 240 | Out-Host
    Write-Output "Stage: migration state 0016 applied."
    $seed = @'
from core.models import User
from uuid import uuid4
username = "sprint5_migration_owner_" + uuid4().hex
user = User.objects.create_user(username=username, email=username + "@example.invalid", role=User.Role.SUPER_ADMIN, is_staff=True, is_active=True)
print("Synthetic pre-0017 platform owner created for migration rehearsal.")
'@
    Invoke-DjangoCode -Code $seed | Out-Host
    Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "migrate", "core", "0024_public_review_aggregate_indexes", "--noinput") `
        -WorkingDirectory $backendRoot -TimeoutSeconds 240 | Out-Host
    Write-Output "Stage: migrations through 0024 applied."
    $verify = @'
from core.models import PlatformGrant, PlatformSettings, User
from core.platform_models import PlatformPermission
owners = User.objects.filter(username__startswith="sprint5_migration_owner_", is_active=True, is_staff=True)
assert owners.count() == 1
assert PlatformGrant.objects.filter(user__in=owners, permission=PlatformPermission.OWNER).count() == 1
assert PlatformSettings.objects.filter(pk=1).exists()
print("0017 owner bootstrap and settings singleton verified on synthetic data.")
'@
    Invoke-DjangoCode -Code $verify | Out-Host
    $results.migration_rehearsal = "passed"
    $results.owner_bootstrap = "passed"

    $backupPath = Join-Path $evidenceRoot "synthetic-postgres-backup.dump"
    $restoreDatabase = "mediqo_restore_" + $runId.Substring(0, 12)
    Invoke-CheckedProcess -FilePath $pgDump -ArgumentList @("-h", "127.0.0.1", "-p", "$listenPort", "-U", "mediqo_sprint5", "-d", "postgres", "-Fc", "-f", $backupPath) `
        -WorkingDirectory $backendRoot -TimeoutSeconds 300 | Out-Host
    Invoke-CheckedProcess -FilePath $psql -ArgumentList @("-h", "127.0.0.1", "-p", "$listenPort", "-U", "mediqo_sprint5", "-d", "postgres", "-q", "-c", "CREATE DATABASE $restoreDatabase OWNER mediqo_sprint5") `
        -WorkingDirectory $backendRoot -TimeoutSeconds 60 | Out-Host
    Invoke-CheckedProcess -FilePath $pgRestore -ArgumentList @("-h", "127.0.0.1", "-p", "$listenPort", "-U", "mediqo_sprint5", "-d", $restoreDatabase, "--exit-on-error", "--no-owner", $backupPath) `
        -WorkingDirectory $backendRoot -TimeoutSeconds 300 | Out-Host
    $restoreCheck = Invoke-CheckedProcess -FilePath $psql -ArgumentList @(
        "-h", "127.0.0.1", "-p", "$listenPort", "-U", "mediqo_sprint5", "-d", $restoreDatabase, "-qAt",
        "-c", "SELECT (SELECT count(*) FROM core_platformsettings WHERE id=1)::text || '|' || (SELECT count(*) FROM core_user WHERE username LIKE 'sprint5_migration_owner_%')::text || '|' || (SELECT count(*) FROM core_platformgrant WHERE permission='OWNER')::text"
    ) -WorkingDirectory $backendRoot -TimeoutSeconds 60
    if ($restoreCheck.Trim() -ne "1|1|1") { throw "Synthetic PostgreSQL restore verification failed: $($restoreCheck.Trim())" }
    $results.backup_recovery = "passed"
    $results.backup_file = $backupPath

    Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "makemigrations", "--check", "--dry-run") `
        -WorkingDirectory $backendRoot -TimeoutSeconds 180 | Out-Host
    Write-Output "Stage: migration consistency check passed."
    $results.migration_consistency = "passed"
    $checkOutput = Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "check") `
        -WorkingDirectory $backendRoot -TimeoutSeconds 120
    Set-Content -LiteralPath (Join-Path $evidenceRoot "django-check.txt") -Value $checkOutput -Encoding UTF8
    $results.django_check = "passed"
    $deployEnvNames = @(
        "DJANGO_DEBUG", "DJANGO_SECRET_KEY", "PUBLIC_APP_URL", "ALLOWED_HOSTS", "CORS_ALLOWED_ORIGINS",
        "CSRF_TRUSTED_ORIGINS", "SECURE_SSL_REDIRECT", "SESSION_COOKIE_SECURE",
        "CSRF_COOKIE_SECURE", "SECURE_HSTS_SECONDS", "SECURE_HSTS_INCLUDE_SUBDOMAINS",
        "SECURE_HSTS_PRELOAD", "DJANGO_TRUST_X_FORWARDED_PROTO"
    )
    $previousDeployEnv = @{}
    foreach ($name in $deployEnvNames) { $previousDeployEnv[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
    try {
        $env:DJANGO_DEBUG = "False"
        $env:DJANGO_SECRET_KEY = "sprint5-isolated-deploy-check-" + ("K" * 64)
        $env:PUBLIC_APP_URL = "https://app.mediqo-check.example.invalid"
        $env:ALLOWED_HOSTS = "mediqo-check.example.invalid"
        $env:CORS_ALLOWED_ORIGINS = "https://app.mediqo-check.example.invalid"
        $env:CSRF_TRUSTED_ORIGINS = "https://app.mediqo-check.example.invalid"
        $env:SECURE_SSL_REDIRECT = "True"
        $env:SESSION_COOKIE_SECURE = "True"
        $env:CSRF_COOKIE_SECURE = "True"
        $env:SECURE_HSTS_SECONDS = "31536000"
        $env:SECURE_HSTS_INCLUDE_SUBDOMAINS = "False"
        $env:SECURE_HSTS_PRELOAD = "False"
        $env:DJANGO_TRUST_X_FORWARDED_PROTO = "False"
        $deployOutput = Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("manage.py", "check", "--deploy") `
            -WorkingDirectory $backendRoot -TimeoutSeconds 120
    } finally {
        foreach ($name in $deployEnvNames) {
            if ($null -eq $previousDeployEnv[$name]) {
                [Environment]::SetEnvironmentVariable($name, $null, "Process")
            } else {
                [Environment]::SetEnvironmentVariable($name, $previousDeployEnv[$name], "Process")
            }
        }
    }
    Set-Content -LiteralPath (Join-Path $evidenceRoot "django-deploy-check.txt") -Value $deployOutput -Encoding UTF8
    $results.deployment_check = if ($deployOutput -match "(?m)^WARNINGS?:") { "completed_with_warnings" } else { "passed" }

    $previousBenchmarkGuard = [Environment]::GetEnvironmentVariable("MEDIQO_SYNTHETIC_BENCHMARK", "Process")
    try {
        $env:MEDIQO_SYNTHETIC_BENCHMARK = "1"
        $benchmarkOutput = Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList @("scripts/benchmark_public_discovery.py") `
            -WorkingDirectory $backendRoot -TimeoutSeconds 240
    } finally {
        if ($null -eq $previousBenchmarkGuard) { [Environment]::SetEnvironmentVariable("MEDIQO_SYNTHETIC_BENCHMARK", $null, "Process") }
        else { [Environment]::SetEnvironmentVariable("MEDIQO_SYNTHETIC_BENCHMARK", $previousBenchmarkGuard, "Process") }
    }
    $benchmarkPath = Join-Path $evidenceRoot "synthetic-discovery-performance.json"
    Set-Content -LiteralPath $benchmarkPath -Value $benchmarkOutput -Encoding UTF8
    $results.synthetic_performance = "passed"
    $results.synthetic_performance_output = $benchmarkPath
    Write-Output "Stage: rollback-only synthetic discovery performance measured."

    $testOutput = Join-Path $evidenceRoot "backend-tests.txt"
    $results.backend_test_exit_code = 0
    $results.backend_test_output = $testOutput
    try {
        Write-Output "Stage: running full backend regression suite."
        $testArguments = @("manage.py", "test") + $backendTestLabelList + @("--pattern", "*test*.py", "--noinput")
        $backendOutput = Invoke-CheckedProcess -FilePath $pythonPath -ArgumentList $testArguments `
            -WorkingDirectory $backendRoot -TimeoutSeconds $BackendTestTimeoutSeconds
        Set-Content -LiteralPath $testOutput -Value $backendOutput -Encoding UTF8
        $results.backend_tests = "passed"
    } catch {
        $results.backend_test_exit_code = 1
        $results.backend_tests = "failed"
        $backendOutput = $_.Exception.Message
        Set-Content -LiteralPath $testOutput -Value $backendOutput -Encoding UTF8
        throw
    } finally {
        if ($backendOutput -match "Ran\s+(\d+)\s+tests?") { $results.backend_test_count = [int]$Matches[1] }
        if ($backendOutput -match "failures=(\d+)") { $results.backend_failures = [int]$Matches[1] } else { $results.backend_failures = 0 }
        if ($backendOutput -match "errors=(\d+)") { $results.backend_errors = [int]$Matches[1] } else { $results.backend_errors = 0 }
        if ($backendOutput -match "skipped=(\d+)") { $results.backend_skipped = [int]$Matches[1] } else { $results.backend_skipped = 0 }
    }
}
catch {
    $results.failure = $_.Exception.Message
    throw
}
finally {
    # Preserve the diagnostic record even when the owned temporary cluster or
    # an earlier output path was removed after a partial setup failure.
    New-Item -ItemType Directory -Path $evidenceRoot -Force -ErrorAction SilentlyContinue | Out-Null
    $isRunning = $false
    if (Test-Path -LiteralPath $clusterPath) {
        try {
            Invoke-CheckedProcess -FilePath $pgCtl -ArgumentList @("-D", $clusterPath, "status") `
                -WorkingDirectory $backendRoot -TimeoutSeconds 10 | Out-Null
            $isRunning = $true
        } catch { $isRunning = $serverStarted }
    }
    if ($isRunning) {
        try {
            Invoke-CheckedProcess -FilePath $pgCtl -ArgumentList @("-D", $clusterPath, "-m", "fast", "-w", "stop") `
                -WorkingDirectory $backendRoot -TimeoutSeconds 45 | Out-Host
            $results.cleanup = "postgres_stopped"
        }
        catch {
            $results.cleanup = "stop_failed: " + $_.Exception.Message
        }
    }
    $results.completed_at_utc = [DateTimeOffset]::UtcNow.ToString("o")
    $results | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $resultPath -Encoding UTF8
    if (Test-Path -LiteralPath $clusterPath) {
        $resolvedOwned = [IO.Path]::GetFullPath($ownedRoot)
        if (-not $resolvedOwned.StartsWith($tempRoot, [StringComparison]::OrdinalIgnoreCase) -or
            -not (Split-Path -Leaf $resolvedOwned).StartsWith("mediqo-sprint5-verify-", [StringComparison]::Ordinal)) {
            throw "Refusing cleanup because the cluster path is outside this script's uniquely named temporary directory."
        }
        Remove-Item -LiteralPath $resolvedOwned -Recurse -Force
        if ($results.cleanup -eq "postgres_stopped") { $results.cleanup = "stopped_and_owned_cluster_removed" }
        $results | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $resultPath -Encoding UTF8
    }
    Remove-Item Env:DJANGO_SETTINGS_MODULE, Env:PYTHONPATH, Env:SPRINT5_EXPECTED_PORT, Env:SPRINT5_EXPECTED_DATA -ErrorAction SilentlyContinue
    foreach ($name in $databaseEnvNames) {
        [Environment]::SetEnvironmentVariable($name, $previousDatabaseEnv[$name], "Process")
    }
    Stop-Transcript -ErrorAction SilentlyContinue | Out-Null
    Write-Output "Evidence directory: $evidenceRoot"
    Write-Output "Results: $resultPath"
    Write-Output "PostgreSQL log: $serverLogPath"
}

