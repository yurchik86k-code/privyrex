# PostgreSQL adapter — introduced in Privyrex 0.4.1

The synchronous Psycopg 3 adapter passed the Windows integration lab in v0.4.1. It is experimental;
no independent security review or production approval has been performed.

## API

Use separate, least-privilege DSNs stored in process environment variables.
The source role needs SELECT on approved tables and the target role needs
USAGE/CREATE in a restricted destination schema. Never point the lab at an
existing database. For real infrastructure use approved secret delivery,
TLS with certificate/hostname validation (e.g. sslmode=verify-full), private
networking, trusted roles and pre-reviewed policies. Avoid embedding secrets in
logs, shell history or policy files.

```python
from privyrex import PostgresAdapter, TableRef, PrivacyEngine

adapter = PostgresAdapter("PRX_SOURCE_DSN", batch_size=4096)
source = TableRef("raw", "customers")
policy = PrivacyEngine.from_yaml("examples/customers.yaml")

# No data fetched by dry_run; only schema and type compatibility checked.
plan = adapter.dry_run(source, policy)
print(plan.to_dict())

# Bounded unordered sample, aggregate findings only. No COUNT(*) scan.
report = adapter.scan(source, max_rows=1000)
print(report.summary())
print(report.generate_yaml())  # all columns suppressed until reviewed

# Explicit write; create a NEW table in a separate protected schema.
audit = adapter.export_to_table(
    source, TableRef("protected", "customers_v1"), policy,
    destination_dsn_env="PRX_TARGET_DSN", allow_write=True,
)
print(audit.to_dict())
```

The source transaction uses REPEATABLE READ READ ONLY, ACCESS SHARE and an
exact source schema check. Only ordinary and partitioned tables in trusted
schemas are supported. Identifiers use psycopg.sql.Identifier, values are
bound parameters. The server-side cursor fetches 1–10,000 rows at a time
(default 4,096); each batch is transformed with canonical PrivacyEngine
semantics and the same key for the whole export. No full-table Pandas materialization.
Destination uses an independent transaction, CREATE TABLE without IF NOT
EXISTS, parameterized executemany, no append or replace. The source session
closes before committing the destination. A handled transformation or DB error
rolls back the target transaction; an uncertain network/commit outcome must be
reconciled by checking whether the target exists before retrying. No distributed
transaction, automatic retries, incremental checkpoint, CDC, SQL compiler,
dynamic masking, database discovery across multiple schemas or COPY optimization.

## Type contract

| Source type | Supported semantics |
|---|---|
| smallint, integer, bigint | keep preserves SQL type; HMAC uses Python int; generalization produces bigint with overflow check |
| text, varchar | text output for keep and transformations; varchar length constraint intentionally not copied |
| boolean | keep, suppress, redact |
| real, double precision | double precision; NaN becomes NULL as in existing DataFrame adapters; infinity rejected |
| date | keep preserves date, suppress null, redact text, date_generalize uses ISO date representation |
| numeric | exact Decimal kept (unconstrained numeric, no float conversion); suppress/redact; NaN/infinity rejected |
| JSON/JSONB, arrays, bytea, UUID, timestamps, domain or user-defined types | unsupported unless explicitly added in a later release |

HMAC only accepts integer and string types, as before. The output type for
redaction, masking, HMAC, date generalization is text. The strict core policy
schema is unchanged. All input columns must be covered by policy. No inherited
constraints, indexes, default expressions, grants, comments or metadata are
copied; suppression keeps a typed nullable column. Column and table names are
metadata and can themselves be sensitive. No claim of complete anonymity.

## Security and resource limits

- Trusted database, schema, policy and caller required. Read-only is not a
  sandbox for malicious extensions, rules, views, foreign tables or server code:
  use trusted servers and least-privilege credentials; freeze DDL during export.
- Destination REVOKE FROM PUBLIC is not a full ACL policy: schema grants and
  named-role default grants must be checked by the owner. Review protected
  destination before exposing it to analysts. No automated privacy-risk or
  compliance certification. Values classified non_pii are trusted.
- DSNs and HMAC keys remain in process memory. Public errors suppress driver
  exception context; never log tracebacks with locals or enable verbose query
  logging on sensitive jobs. A server can log bound data. Raw data crosses the
  connection to the worker, so run inside the approved privacy boundary.
- Source snapshot and single write transaction can be long-lived; locks,
  server disk/WAL/temporary space and vacuum impact need production tuning.
  5s connection/lock timeout; 120s statement and idle-in-transaction timeouts.
  Batch size is a row bound, not a byte/peak RSS guarantee. Large fields and
  untrusted data can consume memory. Scan uses bounded LIMIT and no ordering or
  full-table count; sample is not representative. Native date/numeric values
  are skipped by whole-cell detectors; names may yield header hints.
- Pipeline is row-wise Python plus batched I/O; no PostgreSQL throughput claim.

## Windows QA

1. Extract into a new directory, retain v0.3.0 untouched. Copy its clean
   dependency snapshot as requirements-lock.txt if available.
2. Run scripts/Test-Privyrex.ps1. It uses Python 3.12, isolates pip config,
   checks public package report hosts, runs regression and unit tests plus
   existing synthetic demos. The performance smoke is opt-in.
3. Only if >2 GiB available RAM, run scripts/Test-PostgresLab.ps1. A randomly
   named separate container uses the existing local postgres:17-alpine image
   (no pull), a loopback ephemeral host port, 384 MiB memory cap, one CPU and
   ephemeral tmpfs data. It generates a random lab DSN/password and separate
   reader/writer roles, executes examples/postgres_demo.py and stops only that
   container by ID. --rm removes it. No existing project operations and no named volumes.
   A crash/interruption may leave the randomly named lab; inspect that specific
   container if cleanup was not confirmed. Do not prune Docker or remove any
   project containers. The guard is checked before startup, not continuously.
4. Freeze dependencies only after successful local tests. Dependency snapshot
   and pip install report do not replace hash pinning or vulnerability scans.

See QA_v0.4.1.md for tests actually executed during preparation.

References:
- https://www.psycopg.org/psycopg3/docs/advanced/cursors.html
- https://www.postgresql.org/docs/current/sql-set-transaction.html
