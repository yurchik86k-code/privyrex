# Privyrex P3 Incremental Pipeline Integrity

Native PostgreSQL 17 / ClickHouse 25.8 continuation of P2 using installed
Privyrex 0.5.0b3. Reuses P2's disposable Docker runner, exact fixture and
12-query SQL oracle. No new dependency installation or repo modifications.
Use the existing P2 virtual environment.

## Method

1. Load customers once and publish the independently protected dimension.
2. Deliver three sequential batches of orders/refunds. Deterministic subsets
   of refunds for existing orders deliberately arrive one batch later.
   Original orphan and NULL cases are retained.
3. Each raw batch is a separate source table. Each protected batch is a
   new table produced by the real native adapter with batch_size=512 and a
   shared process-local key/domain/version. Each step attempts replay to an
   existing batch destination and requires adapter rejection (no overwrite).
4. For each committed set construct new read-only-in-use analytical views
   using explicit UNION ALL of only the batches delivered so far. The runner's
   admin creates the views after successful export. Earlier views and physical
   tables are not changed. No writes occur to existing protected tables.
5. At every step compare all physical raw/protected batches against the
   synthetic source and full-row records oracle, check audits, and compare
   12 exact analytical SQL results across native raw, native protected, and
   cumulative SQLite. Check every previous batch's exact contents after replay.
   No HMAC keys/tokens or raw row data are emitted in the JSON report.
   ClickHouse uses explicit SQL-compatible NULL outer-join semantics, ALL
   joins and uniqExact, matching the proven P2 configuration.

This is an append-only **logical publication** benchmark over immutable batch
tables, not a test of native append to an existing table, a general ingestion
product, mutation/upsert, CDC, exactly-once delivery, crash recovery,
multi-table atomic commits, concurrency, or end-to-end production performance.
The views are created sequentially by a trusted lab admin; production consumers
would need publication orchestration and separate ACL design. Replay is
rejection of an existing destination, not automated deduplication/retry.

## PowerShell

Extract to C:\projects\privyrex-join-pipeline-lab.

```powershell
Set-Location -LiteralPath "C:\projects\privyrex-join-pipeline-lab"
Unblock-File -LiteralPath ".\scripts\Run-Pipeline.ps1"
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile smoke
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile smoke
```

Only after both smoke runs pass:
```powershell
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile full
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile full
```

Optional scale after successful full:
```powershell
& ".\scripts\Run-Pipeline.ps1" -Engine postgres -Profile scale
& ".\scripts\Run-Pipeline.ps1" -Engine clickhouse -Profile scale
```

Each seed starts its own randomly named and memory-limited local container,
using the already installed image with --pull=never and loopback-only port.
Do not run labs concurrently. The P2 RAM safeguards still apply (2 GiB
PostgreSQL, 3 GiB ClickHouse); scale may require additional free memory and
disk/tmpfs capacity. No automatic pulling, changing Docker settings, or
stopping unrelated containers. If capacity is insufficient, retain the
failure, do not weaken the guard.
Use -Python to specify the Python executable if P2 lives elsewhere.

| Profile | Customers | Orders | Refunds | Seeds | SQL comparisons per engine |
| --- | ---: | ---: | ---: | --- | ---: |
| smoke | 120 | 1200 | 451 | 17 | 36 |
| full | 1000 | 10000 | 3751 | 17,73,101 | 108 |
| scale | 10000 | 100000 | 37501 | 17 | 36 |

One comparison means all three outputs equal, not three independent queries.
Only complete PASS reports in unique reports directories can be published.
Native P3 and Windows runner are not tested in the authoring environment;
run the smoke tests on your system first. See QA.md.
