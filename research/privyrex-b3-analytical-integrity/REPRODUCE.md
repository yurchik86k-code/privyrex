# Reproduce and verify

Run the offline verifier first with Python 3.12 and SQLite:

```powershell
py -3.12 -B .\verify_publication.py
```

This checks the original saved evidence without a server, installation,
network access or any report mutation. To reproduce native execution, copy
the frozen benchmark directory outside the published research directory
into a disposable local work directory so new reports/virtual environments
do not change the publication manifest. Run the PowerShell commands from
that copy, not the GitHub publication folder.

## Prepare dependency environments

P1 uses its own Python 3.12 virtual environment. From copied P1 directory:

```powershell
py -3.12 -m venv .venv
& ".\.venv\Scripts\python.exe" -m pip --isolated install --index-url https://pypi.org/simple/ --only-binary=:all: "privyrex==0.5.0b3" "pandas==2.3.3" "psutil==7.2.2" "PyYAML==6.0.5"
$P1Python = (Resolve-Path ".\.venv\Scripts\python.exe").Path
Unblock-File -LiteralPath ".\scripts\Run-Integrity.ps1"
& ".\scripts\Run-Integrity.ps1" -Profile smoke -Python $P1Python
& ".\scripts\Run-Integrity.ps1" -Profile full -Python $P1Python
& ".\scripts\Run-Integrity.ps1" -Profile scale -Python $P1Python
```

From copied P2 directory, use its Setup.ps1 (install into independent .venv).
Direct dependency pins are in the original setup instructions. The study
did not record a complete resolved dependency snapshot with hashes, so exact
dependency resolution outside the pinned direct packages cannot be guaranteed.

```powershell
Unblock-File -LiteralPath ".\scripts\Setup.ps1"
Unblock-File -LiteralPath ".\scripts\Run-DbIntegrity.ps1"
& ".\scripts\Setup.ps1"
$NativePython = (Resolve-Path ".\.venv\Scripts\python.exe").Path
```

Use local Docker Linux containers with the documented images already pulled
and verify image IDs against METHODOLOGY.md. Tags may resolve to different
versions in the future; record any changes rather than treating those
measurements as identical. Do not point the lab at production systems.
Close unused applications when memory is below the guard threshold;
do not disable safeguards or run native labs concurrently.

```powershell
& ".\scripts\Run-DbIntegrity.ps1" -Engine postgres -Profile smoke -Python $NativePython
& ".\scripts\Run-DbIntegrity.ps1" -Engine clickhouse -Profile smoke -Python $NativePython
& ".\scripts\Run-DbIntegrity.ps1" -Engine postgres -Profile full -Python $NativePython
& ".\scripts\Run-DbIntegrity.ps1" -Engine clickhouse -Profile full -Python $NativePython
```

From copied P3 directory, reuse the P2 environment path in $NativePython:
```powershell
Unblock-File -LiteralPath ".\scripts\Run-Pipeline.ps1"
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile smoke -Python $NativePython
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile smoke -Python $NativePython
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile full -Python $NativePython
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile full -Python $NativePython
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile scale -Python $NativePython
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile scale -Python $NativePython
```

The runner writes separate timestamped report directories; retain failures
and do not present incomplete results as PASS. Fresh random keys, timestamps
and timing measurements will differ; exact synthetic fixture digests,
query outputs and expected control counts should match when dependencies
and semantics are equivalent.

For aggregation of the published results see runs.csv, pipeline-steps.csv and
query-checks.csv. The published reports are immutable evidence snapshots.
