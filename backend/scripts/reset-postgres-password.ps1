# Reset the PostgreSQL 18 "postgres" password and create the SmartRoomMatch database.
# Run ONCE in PowerShell **as Administrator**:
#   powershell -ExecutionPolicy Bypass -File "<project>\backend\scripts\reset-postgres-password.ps1"
#
# What it does:
#   1. Backs up pg_hba.conf and temporarily lets local connections in without a password
#   2. Restarts PostgreSQL, sets postgres's password to admin123
#   3. Creates user smartroommatch_app (password smartroommatch123) and database smartroommatch
#   4. ALWAYS restores the original pg_hba.conf and restarts PostgreSQL (even on error)

$ErrorActionPreference = "Stop"
$service  = "postgresql-x64-18"
$data     = "C:\Program Files\PostgreSQL\18\data"
$psql     = "C:\Program Files\PostgreSQL\18\bin\psql.exe"
$hba      = Join-Path $data "pg_hba.conf"
$backup   = Join-Path $data "pg_hba.conf.before-reset"
$newPass  = "admin123"

$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Write-Host "Please run this script as Administrator (right-click PowerShell > Run as administrator)." -ForegroundColor Red
    exit 1
}

Copy-Item $hba $backup -Force
Write-Host "Backed up pg_hba.conf -> $backup"

try {
    # Temporarily trust local connections (only lines that are not comments).
    $lines = Get-Content $hba
    $trusted = $lines | ForEach-Object {
        if ($_ -match '^\s*(local|host)\s' ) { $_ -replace '(scram-sha-256|md5|password)\s*$', 'trust' } else { $_ }
    }
    Set-Content -Path $hba -Value $trusted -Encoding ascii
    Restart-Service $service
    Start-Sleep -Seconds 3

    & $psql -U postgres -h 127.0.0.1 -d postgres -c "ALTER USER postgres WITH PASSWORD '$newPass';"
    if ($LASTEXITCODE -ne 0) { throw "Could not change the postgres password." }
    Write-Host "postgres password set." -ForegroundColor Green

    $roleExists = & $psql -U postgres -h 127.0.0.1 -d postgres -tAc "SELECT 1 FROM pg_roles WHERE rolname='smartroommatch_app'"
    if ($roleExists -ne "1") {
        & $psql -U postgres -h 127.0.0.1 -d postgres -c "CREATE USER smartroommatch_app WITH PASSWORD 'smartroommatch123';"
    } else {
        & $psql -U postgres -h 127.0.0.1 -d postgres -c "ALTER USER smartroommatch_app WITH PASSWORD 'smartroommatch123';"
    }
    $dbExists = & $psql -U postgres -h 127.0.0.1 -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='smartroommatch'"
    if ($dbExists -ne "1") {
        & $psql -U postgres -h 127.0.0.1 -d postgres -c "CREATE DATABASE smartroommatch OWNER smartroommatch_app;"
    }
    Write-Host "Project user and database ready." -ForegroundColor Green
}
finally {
    # Put the original authentication rules back no matter what happened.
    Copy-Item $backup $hba -Force
    Restart-Service $service
    Write-Host "Original pg_hba.conf restored, PostgreSQL restarted."
}

$env:PGPASSWORD = $newPass
& $psql -U postgres -h 127.0.0.1 -d postgres -tAc "SELECT 'Login with the new password works.'"
Remove-Item Env:PGPASSWORD
Write-Host ""
Write-Host "Done. postgres / $newPass   |   project: smartroommatch_app / smartroommatch123 (db: smartroommatch)" -ForegroundColor Cyan
