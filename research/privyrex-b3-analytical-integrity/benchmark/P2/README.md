# Privyrex P2 Native Database Analytical Integrity Lab

Standalone, synthetic test kit for Privyrex 0.5.0b3. P2 extends P1:
real PostgreSQL 17 and ClickHouse 25.8 native source-to-protected exports
through the published adapters. The synthetic P1 fixture and 12 SQL checks are
reused, with fully qualified table names and one equivalent inner-join
predicate rewrite. SQLite in memory remains an independent SQL reference;
Python records transformation with the same random in-process key is the
full-row reference. Monetary values remain exact integer minor units.

For each database/seed:
- Fresh Docker container with random name, random database marker, ephemeral
  credentials and bounded memory/CPU. Only a local Docker context and already
  present images are accepted. No existing containers/volumes are stopped,
  deleted or modified. Published port bound to loopback only.
- Create and populate three source tables: customers, orders, refunds.
- Separate source-reader and destination-writer identities. Check source write
  denial/privilege, writer source-read denial/privilege, explicit write opt-in.
- Export by native adapter in batches of 512; no export into existing targets.
- Compare full source rows before/after export and full protected rows against
  records adapter output (order-independent); compare exact audit row counts.
- Compare all 12 SQL outputs across raw/protected native data and SQLite.
  ClickHouse query settings explicitly use ALL join strictness, SQL-compatible
  NULL outer joins and uniqExact distinct counts.
- Stop only the owned container. The report is PASS only after the expected
  runs completed and cleanup was confirmed; no actual HMAC keys, tokens or
  raw rows are written to the report.

## Windows PowerShell

Extract to C:\projects\privyrex-join-db-lab.

```powershell
Set-Location -LiteralPath "C:\projects\privyrex-join-db-lab"
Unblock-File -LiteralPath ".\scripts\Setup.ps1"
Unblock-File -LiteralPath ".\scripts\Run-DbIntegrity.ps1"
& ".\scripts\Setup.ps1"
```

The setup installs dependencies only in this kit's independent .venv.
Use Docker Desktop Linux containers. Existing P1 and Skivigo environments
remain untouched. Check local images (do not pull automatically):

```powershell
docker image inspect postgres:17-alpine --format '{{.Id}}'
docker image inspect clickhouse/clickhouse-server:25.8 --format '{{.Id}}'
```

If an image is missing, explicitly download only that image if desired:
`docker pull postgres:17-alpine` or `docker pull clickhouse/clickhouse-server:25.8`.

Run one database at a time. Require 2 GiB available host RAM for PostgreSQL,
3 GiB for ClickHouse. If Docker context variables DOCKER_HOST or
DOCKER_CONTEXT are set, the lab deliberately stops before running anything.
Do not point this kit at any production service.

```powershell
& ".\scripts\Run-DbIntegrity.ps1" -Engine postgres -Profile smoke
& ".\scripts\Run-DbIntegrity.ps1" -Engine clickhouse -Profile smoke
# Only after both smoke runs succeed:
& ".\scripts\Run-DbIntegrity.ps1" -Engine postgres -Profile full
& ".\scripts\Run-DbIntegrity.ps1" -Engine clickhouse -Profile full
```

Profiles: smoke (120 customers, 1200 orders, 451 refunds; seed 17);
full (1000 customers, 10000 orders, 3751 refunds per seed; seeds 17, 73, 101).
Each seed starts its own isolated container; report paths are unique.
Pass requires all expected runs and 12 exact query comparisons in each.
If setup or integration fails, retain the error and incomplete report; don't
rerun with relaxed requirements or publish a partial result as successful.

## Scope

No incremental append to an existing target is attempted; these adapters
publish new tables by design. Pipeline integration/append scenarios are P3.
No comparative throughput conclusion, production scale or anonymization
certification. Synthetic data only; key/domain/version and type alignment is
required. P2 checks only the chosen versions/configurations and policies.
Native database runtime and Windows wrapper were not run while preparing the
kit (the authoring runtime lacks Docker); offline tests are included. See QA.md.
