# Privyrex Benchmark Lab v0.2.0

Release-to-release API comparison: Privyrex **0.5.0b3** vs **Presidio Structured 0.0.10**. Independent from both repositories. Synthetic input only. See METHODOLOGY.md for the frozen protocol and limitations.

## Windows PowerShell

Extract into C:\projects (new directory C:\projects\privyrex-benchmark-b3). Do not overlay the earlier lab.

Reuse the existing Presidio environment (version-checked; no package changes), and install Privyrex 0.5.0b3 into a new .venv-privyrex from public PyPI:

    Set-Location -LiteralPath "C:\projects\privyrex-benchmark-b3"
    Unblock-File -LiteralPath ".\scripts\Setup-Benchmark.ps1"
    Unblock-File -LiteralPath ".\scripts\Run-Benchmark.ps1"
    $Presidio = "C:\projects\privyrex-benchmark-lab\.venv-presidio\Scripts\python.exe"
    & ".\scripts\Setup-Benchmark.ps1" -PresidioPython $Presidio

If no compatible old environment exists, omit -PresidioPython to create independent fresh environments (downloads the official model wheel). No files in prior labs or source worktrees are modified. Python 3.12 and an internet connection are required for setup. Reuse the same Presidio interpreter for every profile (or omit the parameter every time if it was installed inside the new lab).

After setup prints PRIVYREX BENCHMARK SETUP: PASS, start the smoke check:

    Set-Location -LiteralPath "C:\projects\privyrex-benchmark-b3"
    $Presidio = "C:\projects\privyrex-benchmark-lab\.venv-presidio\Scripts\python.exe"
    & ".\scripts\Run-Benchmark.ps1" -Profile smoke -PresidioPython $Presidio

After success, run the three publication profiles separately:

    & ".\scripts\Run-Benchmark.ps1" -Profile quality -PresidioPython $Presidio
    & ".\scripts\Run-Benchmark.ps1" -Profile performance-100 -PresidioPython $Presidio
    & ".\scripts\Run-Benchmark.ps1" -Profile performance-1000 -PresidioPython $Presidio -TimeoutSeconds 600

Each command prints a unique Reports path on PASS. Wait for completion and review results before proceeding. The last profile may take many minutes; the guard is per worker. If memory is low, close unnecessary applications, do not lower safeguards. No real data, database credentials, Docker, WSL, or OS settings are needed.

To create the GitHub-ready bundle after all three profiles have completed, use their exact report.json paths (substitute the actual folder names shown by the controller):

    & ".\.venv-privyrex\Scripts\python.exe" -E -s ".\make_publication.py" --quality ".\reports\quality-<actual-id>\report.json" --performance-100 ".\reports\performance-100-<actual-id>\report.json" --performance-1000 ".\reports\performance-1000-<actual-id>\report.json"

Check PRIVYREX PUBLICATION BUNDLE: PASS. The generated publication folder includes English README/Markdown tables, full JSON, CSV, source, tests, frozen methodology and source hashes. It does not publish automatically. Inspect before committing. Do not publish venv directories, worker logs or incomplete/checkpoint files.

## Linux reproduction

With Python 3.12, using separate environments and official registries:

    python3.12 -m venv .venv-privyrex
    python3.12 -m venv .venv-presidio
    PIP_CONFIG_FILE=/dev/null .venv-privyrex/bin/python -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: -r requirements/privyrex.txt
    PIP_CONFIG_FILE=/dev/null .venv-presidio/bin/python -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: -r requirements/presidio.txt
    PIP_CONFIG_FILE=/dev/null .venv-presidio/bin/python -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
    .venv-privyrex/bin/python -m pip check
    .venv-presidio/bin/python -m pip check
    .venv-privyrex/bin/python -m unittest discover -s tests -v
    .venv-privyrex/bin/python -E -s benchmark.py --privyrex-python .venv-privyrex/bin/python --presidio-python .venv-presidio/bin/python --profile smoke

Ensure no inherited PIP variables or global config affect installation; the Windows setup script explicitly isolates and restores them. Repeat the controller command with the other profile names. Do not combine profiles across machines or changed package stacks.

PASS means completion and validated output, not perfect PII detection. No new comparative measurement is shipped with this kit. See QA.md for development validation.
