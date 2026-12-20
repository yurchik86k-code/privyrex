# QA — v0.3.0 candidate

Authoring: Linux / Python 3.13.5. Existing tests: 106 passed. New test module
(test_columnar.py) skipped at import because PyArrow is unavailable. Prior
synthetic transformation and discovery demos passed. Python compileall passed.
No actual Arrow, Polars, Parquet performance or Windows execution was verified.

Target: Windows Python 3.12.10; PyArrow 26.0.1, Polars 2.2.0 (user's lab).
Expected collected tests with both dependencies installed: 124 (106 + 18).
Check full output, including skipped tests, and synthetic performance demo.
No external security review or dependency vulnerability scan has been conducted.
