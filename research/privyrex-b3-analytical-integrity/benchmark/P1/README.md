# Privyrex JOIN & Analytical Integrity Lab (P1)

A synthetic local correctness benchmark for the installed Privyrex 0.5.0b3
package. No database servers, real data, external services, package installation,
or changes to any existing Git repository. SQLite in memory is the SQL oracle.

## Run (Windows PowerShell)

Use the isolated Python environment from the previous benchmark (Privyrex
0.5.0b3, pandas, psutil). Close memory-heavy apps if less than 3 GiB is available.

```powershell
Set-Location -LiteralPath "C:\projects\privyrex-join-lab"
Unblock-File -LiteralPath ".\scripts\Run-Integrity.ps1"
& ".\scripts\Run-Integrity.ps1" -Profile smoke
& ".\scripts\Run-Integrity.ps1" -Profile full
# Optional, larger experiment:
& ".\scripts\Run-Integrity.ps1" -Profile scale
```

Specify `-Python "C:\path\to\python.exe"` if needed. No PATH changes required.
Each run writes a unique reports directory. Only a report with status PASS and
all expected runs completed is eligible for publication.

| Profile | Customers | Orders | Refunds | Seeds |
| --- | ---: | ---: | ---: | --- |
| smoke | 120 | 1200 | 451 | 17 |
| full | 1000 | 10000 | 3751 | 17, 73, 101 |
| scale | 10000 | 100000 | 37501 | 17 |

## Experiment

Three related tables, independently protected in 512-row batches. Customer and
order IDs are pseudonymized with typed HMAC identities in separate domains.
Emails are suppressed. Synthetic segment, region, month and integer minor-unit
monetary values are explicitly allowed to remain unchanged. No automatic
classification decisions are made. Every batch uses a new engine, with the same
process-local 32-byte random key, domain per identifier, and key version.
The mixed-adapter run uses pandas for orders and records for the other tables;
a separate all-records run must produce exactly the same rows.

The fixture deliberately includes unmatched and NULL foreign keys, repeated
refunds per order, and customers without orders. The same twelve SQL queries
are executed on raw and protected data, then repeated after a separately protected
increment of 20 orders. Net revenue pre-aggregates refunds by
order to avoid one-to-many fanout. All result rows must match exactly.
Additional tests validate per-row permitted fields, nulls, suppression,
token equality and observed uniqueness, audit row counts, source immutability,
incremental matching, shuffled processing and three negative controls.
Positive/negative linkage controls use membership in the customer primary-key
set, equivalent to the match count for a SQL equality JOIN on this unique key.
Reports contain fixture hash, exact synthetic aggregate results, checks and
timings, but no raw rows, keys or individual tokens.

## Limits

This is a bounded, synthetic correctness experiment for the specified policies,
not a security audit, anonymization guarantee, platform throughput benchmark,
or claim about production data. It does not use Presidio. Timings include SQL
load and index work and are descriptive, not performance acceptance gates.
RAM is checked before each run; all datasets are in memory and there is no
hard RSS limit. The optional scale profile can use more memory. No actual
PostgreSQL/ClickHouse connections are made; live database comparisons are P2.
Exact equality requires aligned domains, key material, version and input types.
Changes to any of these can break joins; no automatic normalization or rotation
migration is tested. Unchanged analytical attributes and stable tokens may
still be identifying, depending on the real dataset.
