# Preparation QA

- Python compile: PASS.
- Offline unit suite (4 tests): PASS against installed Privyrex 0.5.0b3.
  SQL qualification and equivalent predicate validated against SQLite,
  lossless aggregate normalization, full-row parity and deliberate failures.
- Full-profile local oracle and records parity: PASS for seeds 17, 73, 101.
- Native PostgreSQL/ClickHouse adapter API signatures verified against 0.5.0b3 source.
- Docker and Windows PowerShell unavailable in authoring environment:
  live database execution and wrapper execution NOT TESTED here. Run both
  smoke profiles on the Windows system before making native integration claims.
