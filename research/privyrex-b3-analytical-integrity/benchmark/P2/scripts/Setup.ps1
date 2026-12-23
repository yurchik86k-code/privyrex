$ErrorActionPreference="Stop"
$Root=Split-Path -Parent $PSScriptRoot
Push-Location -LiteralPath $Root
try {
  if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    & py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) {throw "Could not create Python 3.12 venv."}
  }
  $Python=Join-Path $Root ".venv\Scripts\python.exe"
  & $Python -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: --no-cache-dir "privyrex[postgres,clickhouse]==0.5.0b3" "psycopg[binary]==3.3.10" "clickhouse-connect==0.15.1" "psutil==7.2.2" "PyYAML==6.0.5"
  if ($LASTEXITCODE -ne 0) {throw "P2 dependency installation failed."}
  & $Python -m pip check
  if ($LASTEXITCODE -ne 0) {throw "P2 dependency check failed."}
  & $Python -E -s -m unittest discover -s tests -v
  if ($LASTEXITCODE -ne 0) {throw "P2 offline unit tests failed."}
  Write-Host "PRIVYREX P2 SETUP: PASS" -ForegroundColor Green
} finally {Pop-Location}
