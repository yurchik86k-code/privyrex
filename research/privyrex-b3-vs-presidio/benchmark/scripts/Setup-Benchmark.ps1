param([string]$PresidioPython = '')
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
function Assert-Native([string]$Message) {
    if ($LASTEXITCODE -ne 0) { throw $Message }
}
if ((& py -3.12 -c "import sys;print(f'{sys.version_info.major}.{sys.version_info.minor}')") -ne '3.12') {
    throw 'Python 3.12 required (py -0p).'
}
Assert-Native 'Python 3.12 not available.'
# No changes to user's pip.ini or persistent environment. Suppress all inherited PIP_* variables.
$Saved = @{}
Get-ChildItem Env: | Where-Object { $_.Name -like 'PIP_*' } | ForEach-Object {
    $Saved[$_.Name] = $_.Value
    Remove-Item -LiteralPath ("Env:" + $_.Name)
}
try {
    $env:PIP_CONFIG_FILE = 'NUL'
    $Names = @('privyrex','presidio')
    if ($PresidioPython) { $Names = @('privyrex') }
    foreach ($Name in $Names) {
        $Venv = Join-Path $Root ('.venv-' + $Name)
        if (-not (Test-Path -LiteralPath (Join-Path $Venv 'Scripts\python.exe'))) {
            & py -3.12 -m venv $Venv
            Assert-Native "Cannot create $Name venv"
        }
        $Python = Join-Path $Venv 'Scripts\python.exe'
        & $Python -c "import sys; assert sys.version_info[:2] == (3,12)"
        Assert-Native "Wrong Python in $Name venv"
        & $Python -m pip --isolated install --index-url 'https://pypi.org/simple/' --no-cache-dir --only-binary=:all: -r (Join-Path $Root "requirements\$Name.txt")
        Assert-Native "Dependency installation failed for $Name"
        if ($Name -eq 'presidio') {
            # Official spaCy model release, explicit version; downloads only during setup.
            & $Python -m pip --isolated install --index-url 'https://pypi.org/simple/' --no-cache-dir --only-binary=:all: 'https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl'
            Assert-Native 'Local spaCy model installation failed'
        }
        & $Python -m pip check
        Assert-Native "pip check failed for $Name"
        & $Python -m pip freeze | Set-Content -Encoding ASCII (Join-Path $Root "requirements\resolved-$Name.txt")
        Assert-Native "pip freeze failed for $Name"
    }
    if ($PresidioPython) {
        if (-not (Test-Path -LiteralPath $PresidioPython -PathType Leaf)) {
            throw 'Existing Presidio interpreter not found.'
        }
        & $PresidioPython -I -c "import sys,importlib.metadata as m; assert sys.version_info[:2]==(3,12); expected={'presidio-structured':'0.0.10','presidio-analyzer':'2.2.366','presidio-anonymizer':'2.2.366','pandas':'2.3.3','spacy':'3.8.21','en-core-web-sm':'3.8.0','tldextract':'5.4.0','psutil':'7.2.2'}; assert all(m.version(k)==v for k,v in expected.items()), 'Presidio environment version mismatch'; print('EXISTING PRESIDIO ENVIRONMENT: PASS')"
        Assert-Native 'Existing Presidio version validation failed'
        & $PresidioPython -m pip check
        Assert-Native 'Existing Presidio pip check failed'
        & $PresidioPython -m pip freeze | Set-Content -Encoding ASCII (Join-Path $Root 'requirements/resolved-presidio.txt')
        Assert-Native 'Existing Presidio freeze failed'
    }
    & ".\.venv-privyrex\Scripts\python.exe" -m unittest discover -s tests -v
    Assert-Native 'Benchmark fixture/metrics tests failed'
    Write-Host 'PRIVYREX BENCHMARK SETUP: PASS' -ForegroundColor Green
}
finally {
    Get-ChildItem Env: | Where-Object { $_.Name -like 'PIP_*' } | ForEach-Object {
        Remove-Item -LiteralPath ("Env:" + $_.Name)
    }
    foreach ($Entry in $Saved.GetEnumerator()) {
        Set-Item -LiteralPath ("Env:" + $Entry.Key) -Value $Entry.Value
    }
}
