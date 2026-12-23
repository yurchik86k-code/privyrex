# API reference and policy contract

This beta uses Python 3.12 and exposes synchronous Python APIs. The caller owns
policy review, source/target authorization, secret injection and secure output
handling. No arbitrary SQL is accepted by the database adapters.

## Core

`PrivacyEngine.from_dict(config, key_provider=None)`,
`PrivacyEngine.from_file(path, key_provider=None)` and
`PrivacyEngine.from_yaml(path, key_provider=None)` validate policy configuration.
YAML and JSON have a 256 KiB file size limit. Duplicate keys, YAML tags/aliases,
unsupported rules and mismatched schemas fail closed. Policy and version
identifiers and column names use the documented ASCII identifier contract
(1–128 characters, alphanumeric first character, then letters, digits,
underscore, dot or hyphen). DB adapters impose stricter identifier rules.

Top-level required keys: `policy_id`, `version`, `columns`; optional `key`
with `env` and `version`, required if any rule uses HMAC. All versions are
strings (quote them in YAML). Classifications: `pii`, `quasi`, `non_pii`.

| Method | Options |
| --- | --- |
| keep | none; non_pii only |
| suppress, redact | none |
| hmac_sha256 | domain: identifier string |
| mask | keep_first, keep_last: integers 0–64 |
| generalize_int | width: integer 1–1,000,000,000 |
| date_generalize | granularity: year or month |

`transform_records(records)`, `transform_pandas(frame)`,
`transform_arrow(table, chunk_size=65536)` and
`transform_polars(frame, chunk_size=65536)` return `TransformResult`
with `data` and `audit`. `transform(data)` is an older convenience method
returning only records/Pandas data. `transform_parquet(source, destination,
batch_size=65536)` returns `AuditReport` and requires a new destination file
inside a trusted local directory on a hard-link capable filesystem.

Core records support flat dict-like mappings, strings, int, bool, finite float
and null. Empty record lists cannot independently prove input schema; typed
empty tables can. Pandas normalizes missing values and discards index/metadata.
Arrow supports primitive string, integer, boolean, float and null (not nested,
Decimal or native dates). Polars uses Arrow interchange. Float NaN is
normalized to null in dataframe/columnar adapters; infinities are rejected.
Records return materialized data; columnar outputs also remain in memory.

The Parquet pipeline publishes with a local hard link, then removes the private
temporary name. If cleanup fails, an explicit sanitized exception states
whether publication succeeded. Verify output and staging before retrying.

## Secret provider and HMAC

`KeyProvider.get_key(reference, version) -> bytes` defines a trusted extension
point. `EnvironmentKeyProvider` retrieves a base64-encoded secret of at least
32 decoded bytes. Use high-entropy keys and a secure injection mechanism.
Tokens encode key version, domain and exact Python input type; no
automatic normalization. Rotating any of those inputs changes tokens. The
operator must design approved linkage domains and decide how to migrate them.
Equality/frequency and visible masked fragments may disclose information.

## Discovery

`PIIScanner(max_rows=1000, max_chars=512)` exposes `scan_records` and
`scan_pandas`. Use `summary()` for findings and `generate_yaml()` or
`generate_policy()` for suppress-all drafts. Sampling is bounded and
non-representative; absence of a finding is not proof of absence of PII.
For optional context evidence, call `report.to_dict(include_context=True)`
or `report.summary(include_context=True)`. Both review queues retain their
original findings; a conflict is not a non-PII classification. Defaults retain
the prior report schema. PostgreSQL and ClickHouse discovery wrappers also
accept `summary(include_context=True)`. Review unknowns as well before release. Read
[DISCOVERY.md](DISCOVERY.md) for detection scope and caveats.

### Custom Detector Foundation

Use `PIIScanner(extra_detectors=[Detector(kind, matches, aliases)])` to extend
the defaults. `matches` is trusted synchronous Python code receiving an
eligible normalized whole-cell string and returning a real `bool`.
The legacy `detectors=[...]` mode still replaces the value detectors; do not
pass both modes. The database adapters accept `scan(source, max_rows=1000,
extra_detectors=[...])`. They validate extensions before opening a connection.
For limits, callback error handling and trust boundaries, see
[DISCOVERY.md](DISCOVERY.md#custom-detector-foundation-p4-unreleased).

## Database adapters

```python
from privyrex import PostgresAdapter, TableRef, PrivacyEngine

engine = PrivacyEngine.from_yaml("reviewed-policy.yaml")
adapter = PostgresAdapter("PRX_SOURCE_DSN")
source = TableRef("raw", "customers")
plan = adapter.dry_run(source, engine)
report = adapter.scan(source, max_rows=1000)
# Only after owner/security review:
audit = adapter.export_to_table(
    source, TableRef("protected", "customers"), engine,
    destination_dsn_env="PRX_TARGET_DSN", allow_write=True,
)
```

PostgreSQL uses read-only repeatable-read source transactions and a new target
table in a destination transaction. Configure trusted, least-privilege DSNs,
verified TLS and restricted schemas externally. See [POSTGRESQL.md](POSTGRESQL.md).

```python
from privyrex import ClickHouseAdapter, ClickHouseTableRef

adapter = ClickHouseAdapter("PRX_CH_SOURCE")
source = ClickHouseTableRef("raw", "customers")
plan = adapter.dry_run(source, engine)
report = adapter.scan(source, max_rows=1000)
audit = adapter.export_to_table(
    source, ClickHouseTableRef("protected", "customers"), engine,
    destination_config_env="PRX_CH_TARGET",
    staging_database="privyrex_private_stage", allow_write=True,
)
```

ClickHouse source and destination configuration variables contain strict JSON
connection fields. Plain Atomic databases/MergeTree tables only. Reader
requires readonly=1. Only transformed batches are inserted in a unique
private stage, whose count is validated before publication. This is NOT a
distributed transaction or exactly-once delivery guarantee. See
[CLICKHOUSE.md](CLICKHOUSE.md) for supported types, SQL permissions, TLS,
staging isolation and unknown-outcome handling.

## Audit and exceptions

`AuditReport.to_dict()` contains policy identifiers, key version, row count,
column count and counts of methods (number of configured columns per method).
It contains no raw cell values or HMAC tokens. Discovery results may reveal
column names and aggregate counts; treat them as potentially sensitive.

Catch `PrivacyError` (base), `PolicyError`, `DataError` and exported
`KeyError` for normal validation failures. Do not log raw frames or exception
locals. Driver logs and caller-supplied plugins/objects are outside the
library's confidentiality guarantee.
