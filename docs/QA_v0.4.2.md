# v0.4.2 release candidate QA (2026-12-20)

Baseline: exact v0.4.1 PostgreSQL RC ZIP, previously verified on user's Windows
with 141 tests and 24 subtests, and disposable PostgreSQL integration PASS.

Authoring environment: Linux, Python 3.12.16, pandas 2.2.3, PyYAML 6.0.3.
- 24 new driver-independent ClickHouse unittest cases: PASS.
- 17 unchanged PostgreSQL unittest cases: PASS.
- Core records/Pandas synthetic smoke and discovery: PASS.
- Python compileall: PASS.
- Local wheel build: PASS (existing setuptools license-table deprecation warning).
- Full pytest suite, PyArrow/Polars, ClickHouse Connect dependency, PowerShell
  and live Docker/ClickHouse are not available here. Dependency installation
  was attempted but the configured environment could not retrieve the package.
  Real ClickHouse protocol, server DDL, type serialization and lab behavior
  remain unverified until the user's local QA. Expect 165 pytest cases plus
  subtests on the fully provisioned Windows environment.
- No production data, external source DSN, actual ClickHouse benchmark or
  security audit. Not published. No workload limit on total input rows.
