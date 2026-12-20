# ClickHouse adapter — introduced in Privyrex 0.4.2

Experimental synchronous adapter using the optional ClickHouse Connect HTTP
driver. Designed first for a single trusted node (ClickHouse 25.8 lab), plain
MergeTree tables inside Atomic databases. The original PostgreSQL, file and
DataFrame APIs are unchanged. There is no total-row quota or performance cap.
The 0.4.2 hotfix passed two independent Windows labs on ClickHouse 25.8.33.6. Re-run candidate CI before public release.

## Connection and API

Install from local source: `pip install -e '.[clickhouse]'`. Configure the source
and destination through separate process environment variables containing a
JSON object with exactly these five fields:

```json
{"host":"ch.example.invalid","port":8443,"username":"reader","password":"<injected-secret>","secure":true}
```

Do not store real values in this repository, policy or shell history. Use your
organization's secret delivery mechanism. TLS certificate/hostname validation
is enabled; cleartext HTTP is accepted only on literal 127.0.0.1 (isolated
local lab). The adapter uses the driver's default trusted CA configuration.
The source account MUST be configured with server effective readonly=1 and
least-privilege SELECT on approved source tables and needed metadata. Writer
must have readonly=0; both roles must have throwing result/read/timeout overflow
modes. Configure server limits, concurrency and appropriate query timeouts
through trusted profiles, not through raw user-supplied SQL. Restrict network
and role grants; readonly is defense in depth, not a replacement for RBAC.

```python
from privyrex import ClickHouseAdapter, ClickHouseTableRef, PrivacyEngine

adapter = ClickHouseAdapter("PRX_CH_SOURCE", batch_size=8192)
source = ClickHouseTableRef("raw", "customers")
destination = ClickHouseTableRef("analytics_private", "customers")
engine = PrivacyEngine.from_yaml("examples/customers.yaml")
# The policy columns must exactly match the schema of your source.

print(adapter.dry_run(source, engine).to_dict())
draft = adapter.scan(source, max_rows=1000)
print(draft.summary())
print(draft.generate_yaml())

# Only after approving the policy, key, roles, staging and destination ACLs:
# The three databases must already exist and have distinct names.
audit = adapter.export_to_table(
    source, destination, engine,
    destination_config_env="PRX_CH_TARGET",
    staging_database="privyrex_private_stage",
    allow_write=True,
)
print(audit.to_dict())
```

No raw SQL, arbitrary expressions, table functions, external URLs or DSN query
settings are caller inputs. Database/table/column names use a strict ASCII
identifier allowlist (up to 63 characters); metadata values use bound
parameters. System databases are excluded. The source role cannot be the
ordinary writer role in this adapter. Only the specified source is queried;
no source INSERT/ALTER/DROP commands are issued during production API use.

## Types and semantics

| Input | Supported methods |
|---|---|
| String (UTF-8) | keep, suppress, redact, mask, HMAC, ISO date generalization |
| Int/UInt8,16,32,64 | keep, suppress, redact, HMAC, integer generalization |
| Bool, Float32/64 | keep, suppress, redact |
| Date / Date32 | keep, suppress, redact, date generalization |
| Decimal(P,S), P <= 38 | keep, suppress, redact |
| Nullable(supported scalar) | same methods, preserves NULL |

Unsupported nested/complex types, DateTime, UUID, LowCardinality, FixedString,
Enum, wide integers and Decimal256 fail closed. Computed/default columns are
not supported. Output columns are Nullable; mask, redact, HMAC and generalized
dates become String; generalized integers widen to Int64 or UInt64. Decimal
values remain Python Decimal, not float; source/target precision and scale
are retained. Strings are requested from the driver as bytes and decoded
strictly; invalid UTF-8 fails. NaN becomes NULL; infinities fail. For an empty Native stream without column metadata, require an actual empty iterator, a separate scalar emptiness probe over at most one source row, and unchanged source catalog schema/UUID before and after. Partial metadata or unverified results fail closed. The same canonical typed HMAC payload
and shared domain/key/version are used across all existing adapters.

Discovery uses a bounded unordered sample (no COUNT over source and no total
estimate), no raw examples, conservative policy draft suppresses all columns.
Source data must be stable for the operation: a single SELECT stream is used,
and source table UUID/schema are checked before and after streaming. This does
not provide a PostgreSQL-style transaction snapshot, cross-table consistency,
or protection against every possible concurrent DDL cycle. Freeze source
schema during jobs and review whether replication, row policies, mutations,
TTL, materialized views, and application-level filtering affect your dataset.

## Staging and publication

1. Validate source/target/staging DB contracts and check final target absent.
2. Resolve the HMAC key once, generate a unique `prx_stage_<random>` table
   in the pre-created private staging DB on the destination server.
3. Stream source rows, transform bounded batches, synchronously insert only
   protected data into the staging table. No application-level write retries.
4. Verify source metadata and the staged row count against emitted rows.
5. RENAME only this staging table to the previously absent destination name.
   Existing target tables are never appended to, exchanged, dropped or
   overwritten. Single-table RENAME is used; distributed atomicity is not
   claimed.

Writer needs the appropriate CREATE TABLE / INSERT / SELECT / DROP TABLE and
RENAME-related privileges in the restricted staging and destination DBs;
never grant global write privileges. Staging must be invisible to consumers
and isolated from other writers. The target remains protected by externally
reviewed ACLs; no automatic ACL revocation or policy approval. COUNT validates
row quantity, not data accuracy, anonymity or referential integrity.

On a normal handled failure before RENAME, the adapter attempts to drop only
its confirmed-created random stage. If creation, publication or cleanup has
an uncertain outcome, the error identifies the generated stage name and tells
the operator to inspect the exact staging and target tables before retrying.
Network failure or crash can leave a private stage, or RENAME may have
succeeded even if the client receives an error. No automatic destructive
cleanup after a RENAME attempt (even if server rejected it). Do not blindly
drop tables. Verify owners, UUIDs and current state. HTTP-driver transport
behavior is independent of application-level retry policy; a staged row count
mismatch prevents publish. No distributed commit, full transaction rollback,
or exactly-once guarantee. No automatic source or target indexes, sort keys,
partitioning, codecs or TTL inheritance: new plain MergeTree with ORDER BY
tuple() by design. Production physical tuning is outside this candidate.

Limits: Python insert batches are configurable from 1 to 65536 rows; driver
stream blocks, wide values and HTTP buffers affect peak memory. This is not a
hard byte budget, and no ClickHouse throughput benchmark is claimed. Metadata,
table names and audit counts may themselves be sensitive. Protect driver logs,
server query logs, OS memory, temporary storage, credentials and network
traffic. The library does not establish anonymity; HMAC is pseudonymization.

## Windows QA

Run the top-level QA script in a fresh v0.4.2 folder. It isolates pip config and
installs dependencies in its own Python 3.12 venv using public PyPI. For the
ClickHouse test explicitly download the official 25.8 LTS image if missing
(`docker pull clickhouse/clickhouse-server:25.8`); the lab will not pull it
automatically. The version tag is not a pinned digest; its local image ID is
printed and used to start the lab.

`scripts/Test-ClickHouseLab.ps1` requires >= 3 GiB available Windows RAM at
startup. The guard is not continuous. It chooses a random name, random
loopback port, random admin and read/write credentials, sets CPU=1 and memory
cap=1280 MiB (no extra swap), and mounts tmpfs data/logs with a low-thread
server config. Uses fresh synthetic tables only, grants distinct reader/writer
roles, exercises discovery, HMAC joins, Decimal, absence of overwrite, failed
export cleanup, strict schemas and empty tables. Always attempts to stop only
its own container by ID; --rm removes that lab. Crash/interruption can leave
an individually named lab; inspect that exact name only, never Docker prune.
It does not restart WSL or touch existing project containers.

References:
- https://clickhouse.com/docs/integrations/language-clients/python/advanced-querying
- https://clickhouse.com/docs/integrations/language-clients/python/driver-api
- https://clickhouse.com/docs/concepts/features/configuration/settings/permissions-for-queries
- https://clickhouse.com/docs/reference/statements/rename
- https://hub.docker.com/r/clickhouse/clickhouse-server/
