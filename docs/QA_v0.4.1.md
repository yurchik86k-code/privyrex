# v0.4.1 release-candidate QA (2026-12-20)

Baseline: original exact v0.3.0 RC ZIP from Library; user verified 124 tests
and 10M synthetic Parquet stress run on Windows. Prior tests are unchanged.

Authoring runtime: Linux / Python 3.12.16, pandas 2.2.3, PyYAML 6.0.3.
- 17 new unittest cases PASS (pure contracts, mocked transaction order/failure).
- Existing synthetic records/Pandas JOIN and discovery demos PASS.
- Python compileall PASS.
- Local wheel build PASS; setuptools issued a pre-existing license-table deprecation warning.
- New Psycopg, actual PostgreSQL, PyArrow, Polars and pytest are unavailable
  in this runtime. The 124 legacy pytest scenarios were not rerun here.
- Windows PowerShell/Docker lab was not executed. New unit tests mock driver
  boundaries; they do not prove PostgreSQL driver or transaction semantics.
  Expect 141 collected tests on the user's fully provisioned Windows system.
- No production data, performance testing against a live PG server, database
  security audit or new release publication.
