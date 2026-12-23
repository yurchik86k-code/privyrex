[CmdletBinding()]
param([switch]$RunPerformanceSmoke)
$ErrorActionPreference='Stop'
$Root=Split-Path -Parent $PSScriptRoot
$SavedPipEnv=@{}
Get-ChildItem Env:PIP_* | ForEach-Object { $SavedPipEnv[$_.Name]=$_.Value }
Push-Location -LiteralPath $Root
try {
    Get-ChildItem Env:PIP_* | ForEach-Object { Remove-Item -LiteralPath ('Env:'+$_.Name) }
    $env:PIP_CONFIG_FILE='nul'
    $env:PIP_INDEX_URL='https://pypi.org/simple'
    $env:PIP_NO_CACHE_DIR='1'
    $Python=Join-Path $Root '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Python)) {
        & py -3.12 -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Venv creation failed' }
    }
    & $Python -c 'import sys; sys.exit(0 if sys.version_info[:2]==(3,12) else 1)'
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.12 required' }
    & $Python --version
    $Constraints=@('-c','.\requirements-performance.txt')
    if (Test-Path -LiteralPath '.\requirements-lock.txt') { $Constraints+=@('-c','.\requirements-lock.txt') }
    Write-Host '=== Install from public PyPI ==='
    & $Python -m pip install --index-url https://pypi.org/simple --no-cache-dir --report installation-report.json @Constraints -e '.[all,test]'
    if ($LASTEXITCODE -ne 0) { throw 'Installation failed' }
    $Report=Get-Content -LiteralPath installation-report.json -Raw | ConvertFrom-Json
    foreach ($Item in $Report.install) {
        if ($Item.metadata.name -ne 'privyrex' -and ([uri]$Item.download_info.url).Host -ne 'files.pythonhosted.org') { throw 'Unexpected package source' }
    }
    & $Python -m pip check
    if ($LASTEXITCODE -ne 0) { throw 'Dependency check failed' }
    & $Python -c 'import pyarrow, polars, psutil, psycopg, clickhouse_connect; print(pyarrow.__version__, polars.__version__, psycopg.__version__)'
    if ($LASTEXITCODE -ne 0) { throw 'Performance dependencies unavailable' }
    & $Python -m pytest -ra
    if ($LASTEXITCODE -ne 0) { throw 'Tests failed' }
    foreach ($Demo in @('examples/demo.py','examples/discovery_demo.py','examples/custom_detector_demo.py')) {
        & $Python $Demo
        if ($LASTEXITCODE -ne 0) { throw 'Integration demo failed' }
    }
    if ($RunPerformanceSmoke) {
        & $Python examples/performance_demo.py --rows 10000
        if ($LASTEXITCODE -ne 0) { throw 'Performance demo failed' }
    }
    $Lock=& $Python -m pip freeze --exclude-editable
    if ($LASTEXITCODE -ne 0) { throw 'Freeze failed' }
    $Lock | Set-Content -Encoding ASCII requirements-lock-clean.txt
    Write-Host 'PRIVYREX V0.5.0b3 LOCAL QA: PASS' -ForegroundColor Green
}
finally {
    Get-ChildItem Env:PIP_* | ForEach-Object { Remove-Item -LiteralPath ('Env:'+$_.Name) }
    foreach ($Name in $SavedPipEnv.Keys) { Set-Item -LiteralPath ('Env:'+$Name) -Value $SavedPipEnv[$Name] }
    Pop-Location
}
