# Run every quality gate on Windows. Usage: powershell -ExecutionPolicy Bypass -File scripts\check.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$bin = ".venv\Scripts"
foreach ($cmd in @("ruff check .", "mypy", "pytest -q", "rcdrift smoke")) {
    $exe, $rest = $cmd -split " ", 2
    Write-Host "> $cmd"
    if ($rest) { & "$bin\$exe.exe" ($rest -split " ") } else { & "$bin\$exe.exe" }
    if ($LASTEXITCODE -ne 0) { throw "$cmd failed with exit code $LASTEXITCODE" }
}
Write-Host "All checks passed."
