$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$frontendRoot = Join-Path $repoRoot "frontend"
$scriptPath = Join-Path $frontendRoot "scripts\verify-local-login.mjs"

foreach ($port in @(5173, 8000)) {
    $listening = Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue
    if (-not $listening) { throw "Mediqo local port $port is not listening. Start the app with .\START_MEDIQO.ps1 first." }
}

$emailSecure = Read-Host "Test account email (input hidden)" -AsSecureString
$passwordSecure = Read-Host "Test account password (input hidden)" -AsSecureString
$emailPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($emailSecure)
$passwordPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($passwordSecure)

try {
    $env:MEDIQO_AUTH_TEST_EMAIL = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($emailPointer)
    $env:MEDIQO_AUTH_TEST_PASSWORD = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($passwordPointer)
    $env:MEDIQO_FRONTEND_URL = "http://127.0.0.1:5173"
    Push-Location -LiteralPath $frontendRoot
    try {
        node $scriptPath
        if ($LASTEXITCODE -ne 0) { throw "The local login check failed to complete. No credentials or tokens were written to the report." }
    } finally {
        Pop-Location
    }
} finally {
    Remove-Item Env:MEDIQO_AUTH_TEST_EMAIL -ErrorAction SilentlyContinue
    Remove-Item Env:MEDIQO_AUTH_TEST_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:MEDIQO_FRONTEND_URL -ErrorAction SilentlyContinue
    if ($emailPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($emailPointer) }
    if ($passwordPointer -ne [IntPtr]::Zero) { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($passwordPointer) }
    $emailSecure.Dispose()
    $passwordSecure.Dispose()
}
