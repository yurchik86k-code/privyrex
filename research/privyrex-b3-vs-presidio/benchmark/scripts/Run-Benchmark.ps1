param(
    [Parameter(Mandatory=$true)][ValidateSet('smoke','quality','performance-100','performance-1000')][string]$Profile,
    [ValidateRange(30,3600)][int]$TimeoutSeconds = 600,
    [string]$PresidioPython = ''
)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Privyrex = Join-Path $Root '.venv-privyrex\Scripts\python.exe'
if (-not $PresidioPython) { $PresidioPython = Join-Path $Root '.venv-presidio\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $Privyrex) -or -not (Test-Path -LiteralPath $PresidioPython)) {
    throw 'Run scripts\Setup-Benchmark.ps1 first (or supply the previously installed Presidio interpreter explicitly).'
}
& $Privyrex -I -c "import psutil; print('Available RAM:', round(psutil.virtual_memory().available/1024**3,2), 'GiB')"
if ($LASTEXITCODE -ne 0) { throw 'RAM precheck failed.' }
& $Privyrex -E -s (Join-Path $Root 'benchmark.py') --privyrex-python $Privyrex --presidio-python $PresidioPython --profile $Profile --timeout $TimeoutSeconds
if ($LASTEXITCODE -ne 0) { throw 'Benchmark incomplete; inspect indicated report directory.' }
