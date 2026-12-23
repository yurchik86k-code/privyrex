param(
    [ValidateSet("smoke","full","scale")][string]$Profile = "smoke",
    [string]$Python = "C:\projects\privyrex-benchmark-b3\.venv-privyrex\Scripts\python.exe"
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Python from benchmark venv not found; provide -Python."
}
$Python = (Resolve-Path -LiteralPath $Python).Path
Push-Location -LiteralPath $Root
try {
    & $Python -I -c "import psutil,sys; from importlib.metadata import version; assert version('privyrex')=='0.5.0b3'; import pandas; print('Available RAM:',round(psutil.virtual_memory().available/1024**3,2),'GiB'); sys.exit(0 if psutil.virtual_memory().available>=3*1024**3 else 1)"
    if ($LASTEXITCODE -ne 0) { throw "Require Privyrex 0.5.0b3 with pandas, psutil and 3 GiB available RAM." }
    & $Python -E -s -m unittest discover -s tests -v
    if ($LASTEXITCODE -ne 0) { throw "Integrity unit tests failed." }
    $Id = [guid]::NewGuid().ToString("N").Substring(0,12)
    $Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $Report = Join-Path $Root "reports/$Profile-$Stamp-$Id/report.json"
    & $Python -I "$Root/integrity.py" --profile $Profile --report $Report
    if ($LASTEXITCODE -ne 0) { throw "Integrity benchmark failed or incomplete. Do not publish as PASS." }
} finally {
    Pop-Location
}
