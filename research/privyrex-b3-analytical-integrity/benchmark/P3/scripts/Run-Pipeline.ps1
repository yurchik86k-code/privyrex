param(
    [Parameter(Mandatory=$true)][ValidateSet("postgres","clickhouse")][string]$Engine,
    [ValidateSet("smoke","full","scale")][string]$Profile="smoke",
    [string]$Python="C:\projects\privyrex-join-db-lab\.venv\Scripts\python.exe"
)
$ErrorActionPreference="Stop"
$Root=Split-Path -Parent $PSScriptRoot
if(-not (Test-Path -LiteralPath $Python -PathType Leaf)) {throw "P2 Python not found; use -Python."}
$Python=(Resolve-Path -LiteralPath $Python).Path
Push-Location -LiteralPath $Root
try {
    & $Python -I -c "from importlib.metadata import version; assert version('privyrex')=='0.5.0b3'; import psycopg, clickhouse_connect, psutil"
    if ($LASTEXITCODE -ne 0) {throw "P2 venv dependency check failed."}
    & $Python -E -s -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) {throw "P3 offline unit tests failed."}
    & $Python -E -s "$Root/pipeline.py" --engine $Engine --profile $Profile
    if ($LASTEXITCODE -ne 0) {throw "P3 incomplete/failed. Do not publish PASS."}
} finally {Pop-Location}
