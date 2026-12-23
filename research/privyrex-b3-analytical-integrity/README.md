# Privyrex 0.5.0b3: Analytical Integrity & Incremental Pipeline Benchmark

Reproducible synthetic structured-data experiment completed on 23 December 2026.
The research tests analytical utility after policy-driven pseudonymization,
not general anonymity, security certification, production readiness, or
performance superiority.

## Results

| Stage | Engine | Runs | Initial fixture rows summed across runs | Exact SQL result comparisons |
| --- | --- | ---: | ---: | ---: |
| P1: analytical integrity | SQLite | 5 | 193,525 | 120/120 |
| P2: native exports | PostgreSQL | 4 | 46,024 | 48/48 |
| P2: native exports | ClickHouse | 4 | 46,024 | 48/48 |
| P3: incremental batch publication | PostgreSQL | 5 | 193,525 | 180/180 |
| P3: incremental batch publication | ClickHouse | 5 | 193,525 | 180/180 |
| **Total** | | **23** | **672,623** | **576/576** |

All thirteen original JSON reports are included and passed independent
offline evidence revalidation. For each run, the verifier reconstructs its
synthetic fixture, checks its SHA-256 digest and expected row counts, then
executes the SQL oracle again. It compares the regenerated result rows to
the recorded baseline and protected results, and to the recorded native
reference where applicable. It validates the reported invariant flags,
audit counts and run matrix. This is evidence verification, not a rerun of
the native database operations or independent attestation of their provenance.

The total counts initial fixture rows across selected runs, including repeated
fixtures and separate engines. It is not a count of unique people, distinct
datasets, HMAC operations, or physical input/output rows. It excludes the
20 extra orders in each P1 incremental check. Each comparison is one exact
result-set equality check (two or three outputs depending on stage), not
a count of individual result rows or independent experiments. The separate
repeat of PostgreSQL P3 smoke is not included.

## What was tested

- Exact equality of INNER JOIN and LEFT JOIN results, orphan and NULL counts,
  distinct customer IDs, counts/sums/ranges, regional and monthly revenue,
  refund joins and net revenue.
- Explicit customer/order identifier domains, shared HMAC key/version per run,
  email suppression and exact retention of approved analytical columns.
- P1: full-row and Python records/pandas adapter parity, deterministic
  identifier mappings, observed uniqueness, input immutability, three
  negative linkage controls, and 20 additional orders.
- P2: real PostgreSQL and ClickHouse native adapter exports, 512-row batches,
  full-row comparison against the Python records adapter, audit counts,
  source immutability, explicit write opt-in, role separation, no overwrite,
  and ClickHouse staging cleanup.
- P3: three separate publications of protected fact batches, cumulative
  UNION ALL views, delayed refunds against earlier orders, rejected replay
  to an existing destination and exact verification of all previously
  published physical batches after each step.

### Delayed refunds and incremental controls

Across the five P3 runs per engine, 10,974 delayed-refund deliveries were
evaluated. Across the two engines this is 21,948 counted events, not distinct
business transactions. Both engines used identical fixtures and partitions.
For each of the five P1 runs, all 20 positive linkage-control rows matched,
and each different-key, different-domain and different-key-version control
matched zero of 20 rows. These are bounded synthetic observations, not a
cryptographic proof or guarantee of anonymity.

## Profile dimensions

| Profile | Customers | Orders | Refunds | Initial rows | Seeds |
| --- | ---: | ---: | ---: | ---: | --- |
| Smoke | 120 | 1,200 | 451 | 1,771 | 17 |
| Full | 1,000 | 10,000 | 3,751 | 14,751 | 17, 73, 101 |
| Scale | 10,000 | 100,000 | 37,501 | 147,501 | 17 |

P2 uses smoke and full only. P1 and P3 use all three profiles.
P3's scale profile does not establish production-scale throughput.

## Evidence and reproduction

- [Methodology, environment and limitations](METHODOLOGY.md)
- [Reproduction instructions](REPRODUCE.md)
- [Original reports](reports/)
- [Run summary CSV](runs.csv), [batch summary CSV](pipeline-steps.csv),
  [one row per SQL comparison](query-checks.csv)
- [Frozen P1 source](benchmark/P1/README.md),
  [P2 source](benchmark/P2/README.md), [P3 source](benchmark/P3/README.md).
- [Offline evidence verifier](verify_publication.py) and
  [file SHA-256 manifest](SHA256SUMS.json).

The offline verifier needs Python 3.12 with standard-library SQLite, not
Docker or an installed Privyrex package. Run from this directory:

```powershell
py -3.12 -B .\verify_publication.py
```

Raw JSON contains aggregate results and timings but no keys, individual source
rows or individual HMAC tokens. Timing fields are descriptive observations
with different workloads, not a speed ranking. The study does not compare
Privyrex with Presidio; that is a separate research publication.

Privyrex. Protect data. Preserve value.
