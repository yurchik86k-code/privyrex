param(
  [Parameter(Mandatory=$true)][ValidateSet("postgres","clickhouse")][string]$Engine,
  [ValidateSet("smoke","full")][string]$Profile="smoke",
  [string]$Python=""
)
$ErrorActionPreference="Stop"
$Root=Split-Path -Parent $PSScriptRoot
if (-not $Python) {$Python=Join-Path $Root ".venv\Scripts\python.exe"}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {throw "Prepare the independent .venv first or pass -Python."}
$Python=(Resolve-Path -LiteralPath $Python).Path
Push-Location -LiteralPath $Root
try {
  & $Python -I -c "from importlib.metadata import version; assert version('privyrex')=='0.5.0b3'; import psycopg, clickhouse_connect, psutil"
  if ($LASTEXITCODE -ne 0) {throw "Missing dependencies or incorrect Privyrex version."}
  & $Python -E -s -m unittest discover -s tests -v
  if ($LASTEXITCODE -ne 0) {throw "P2 offline unit tests failed."}
  & $Python -E -s "$Root/db_integrity.py" --engine $Engine --profile $Profile
  if ($LASTEXITCODE -ne 0) {throw "P2 incomplete/failed. Do not publish PASS."}
} finally {Pop-Location}
