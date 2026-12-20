[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
$Python=Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) { throw 'Run Test-Privyrex.ps1 first.' }
Push-Location -LiteralPath $Root
try {
    & $Python -E scripts/release_gate.py
    if ($LASTEXITCODE -ne 0) { throw 'Release gate blocked. Do not publish.' }
}
finally { Pop-Location }
