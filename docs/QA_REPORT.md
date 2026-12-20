# Local QA report — v0.2.0

Executed in Linux with Python 3.13.5 (not target Python 3.12 or Windows).

- `PYTHONPATH=src python -m pytest -o addopts='' -q`: 106 passed (61 retained regression tests, 45 discovery tests).
- `PYTHONPATH=src python examples/demo.py`: JOIN PASS (3 rows, sum=2500), Suppression PASS, Synthetic demo PASS.
- `PYTHONPATH=src python examples/discovery_demo.py`: Discovery PASS, Conservative policy draft PASS, Reviewed policy integration PASS (sum=300).
- `python -m pip wheel --no-deps --no-build-isolation .`: PASS; privyrex-0.2.0-py3-none-any.whl.

Run `scripts/Test-Privyrex.ps1` on the target Windows/Python 3.12.10 environment. The script and exact Windows dependency snapshot were not executed here. No production data, formal security audit, performance benchmarks or GitHub/PyPI publication. See DISCOVERY.md for known limitations.
