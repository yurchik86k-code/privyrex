# Methodology

## Frozen configuration

- Research date: 2026-12-23. Reports record Windows, Python 3.12.10,
  Privyrex 0.5.0b3; P1 additionally records pandas 2.3.3 and SQLite 3.49.1.
- PostgreSQL 17.12, image `postgres:17-alpine`, image ID
  `sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73`,
  psycopg 3.3.10.
- ClickHouse 25.8.33.6, image `clickhouse/clickhouse-server:25.8`,
  image ID `sha256:0152dd511befe6a2c2ef53e930726179669b08116da78500b37c51c96ff5ee77`,
  clickhouse-connect 0.15.1.
- ClickHouse query settings: join_use_nulls=1, join_default_strictness=ALL,
  count_distinct_implementation=uniqExact, max_threads=2.
- Native labs start one disposable, memory/CPU-bounded local container per
  seed, use unique markers and credentials, loopback-published ports and
  existing local images. The P2/P3 scripts verify local Docker context and
  available host RAM (PostgreSQL 2 GiB, ClickHouse 3 GiB); container limits
  are 384 MiB PostgreSQL and 1280 MiB ClickHouse and one CPU each.
  Host hardware and complete dependency lock hashes were not collected in
  these reports; image IDs identify actual local images, not registry digests.
- Original source archives were used in the selected Windows runs; the
  included code is byte-for-byte the kit source. Archive fingerprints are
  included in source-archives.json. They are not runtime source attestations.
- Some ClickHouse runs printed transient HTTP driver exceptions during
  startup/retry before succeeding; their root cause was not determined.
  All selected reports completed, including cleanup; no failed or
  incomplete report is included in the measured matrix.
- One extra successful PostgreSQL P3 smoke repeat was observed in the
  console but excluded from the predefined matrix.

## Fixtures and policies

The identical deterministic generator in P1, P2 and P3 constructs three
related synthetic tables. Customers have a synthetic string identifier,
segment, region and email. Orders have a synthetic order ID, nullable
customer ID, month, and amount in exact integer minor units. Refunds have a
refund ID, order ID, nullable customer ID and exact integer refund amount.
The generator includes multiple refunds per order, null and unmatched
foreign keys, a refund with an unmatched order, and customers without orders.
It uses fixed seeds and a deterministic row shuffle. No real personal
information is involved.

Explicit rules: customer_id and order_id use HMAC-SHA256 with separate
customer and order domains; email is suppressed; other synthetic columns
(including refund_id and monetary values) use keep with explicit non-PII
classification. A cryptographically generated local random key is reused
within each experiment and not recorded. Domain, key version and original
identifier type must match across intended joins. No inferred classification
or automatic authorization to export is part of the experiment. SHA256 fixture
digests are calculated over canonical JSON, not over protected values.

## Comparisons

The twelve SQL query definitions are in the frozen P1 source. The native
stages qualify source table names and rewrite one equivalent inner-join
predicate to match sequential-join syntax. Net revenue aggregates refunds by
order before joining, avoiding one-to-many revenue fanout. Exact integer
amounts and ordered group results avoid floating tolerance or unstable row
order. Native result normalization permits exact integer-valued Decimal
aggregates, not nonintegral floats. No timing threshold controls PASS.

P1 checks the same 12 queries twice: initial snapshot and snapshot after
20 independently transformed new orders. It compares the mixed records /
pandas transformation with a separate all-records transformation. Controls
use set membership in the unique customer primary-key set, equivalent to
equality join match count for that unique key. No collisions were observed
in the tested identifiers. This is not evidence of universal absence of
collisions or a reidentification-risk assessment.

P2 independently creates source tables, uses distinct reader/writer roles
and native adapter exports, and compares the 12 queries on source, protected
and independently generated SQLite reference. It compares full synthetic
rows against records transformation, validates audit counts and observes
source immutability and no-overwrite behavior. Native adapter exports
create new tables, not append to existing destinations.

P3 publishes one dimension snapshot and three ordered fact batches from
the same fixture, delays a deterministic subset of refunds by one batch
without introducing future-order refunds, uses stable identifier domains
and key for each run. Each batch is independently exported under a new
table name; cumulative views use explicit UNION ALL of published batches.
After each step, exact source/protected physical rows (including earlier
batches) are checked, a replay to the already existing order destination
must be rejected, and all 12 queries are compared to the cumulative SQLite
reference. The final cumulative fixture equals the full input. P3 is
a logical append-only publication model with sequential admin-created views,
not a physical append or atomic multi-table commit protocol.

## Audit of saved evidence

The offline verifier checks exactly 13 reports, 23 runs, 30 P3 steps and
576 query comparisons. It reconstructs each of the five fixture/seed
combinations and all cumulative snapshots from source. It validates expected
schema, seed order, environment, SHA256, row counts, audit counts, report
flags, control values, invariant keys and timing values and all actual
aggregate result values from the reports against regenerated SQLite results.
P3 delayed-refund counts and all batch counts are independently recalculated.
The three copied fixture sources and two copied native runners are checked
for equal bytes. CSV files are regenerated from validated reports and
compared byte-for-byte; a publication manifest covers all included files
except itself. SHA256 proves file integrity relative to the manifest, not
authorship or execution provenance. This audit neither reruns native
database operations nor independently observes permissions or HMAC tokens;
these are represented by saved runtime check flags from the original runs.

## Scope and limitations

Synthetic structured data only, one chosen package version and explicitly
documented adapter/configuration combinations. The 576 comparisons are
correlated by fixture, seed, engine and snapshot. A high count does not imply
statistical independence, generalization or 100% privacy. Stable tokens
and retained attributes can still identify people. No claims of automated
anonymization, compliance, reidentification resistance, production
availability or distributed transaction guarantees are made. P3 does not
test CDC, physical append/upsert, exactly-once delivery, restart recovery,
concurrent consumers, deduplication, coordinated key rotation or atomic
cross-table publication. The scale profile is bounded at 147,501 initial
rows per run. Timing includes different loading, transformation, export
or replay work depending on stage; these are single-run observations (or
different seeded fixtures), not a controlled latency/throughput comparison.
