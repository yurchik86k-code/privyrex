# Privyrex

**Local-first data privacy engineering for structured data.**

Protect data. Preserve value.

Privyrex gives data engineers a single policy-driven interface for discovering
potential personal data, masking or pseudonymizing fields, preserving approved
analytical columns and transferring protected datasets. Data processing takes
place in your Python process and explicitly configured data systems. There is
no hosted service, telemetry, account requirement or artificial row quota.

**Status: 0.5.0b3 (beta pre-release).** Use only synthetic or approved
test data until your own security and compliance assessment is complete.
Pseudonymization, masking and generalization do not guarantee anonymity.

## Capabilities

| Adapter | Supported operations |
| --- | --- |
| Python records | discovery, transformation, audit |
| pandas | discovery, transformation, audit |
| PyArrow / Polars | columnar transformation and audit |
| Parquet | batched local file transformation, no overwrite |
| PostgreSQL | schema-only dry run, bounded discovery, batched protected export |
| ClickHouse | schema-only dry run, bounded discovery, staged protected export |

All use the same explicit column-level privacy policy. No Spark, streaming
platform, distributed transaction, automatic compliance or enterprise add-on
is included in this candidate.

## Installation

Python **3.12** is the supported minor version for this beta. From a source
checkout:

```sh
python -m pip install -e .
python -m pip install -e '.[all]'
```

Install individual extras as needed: `pandas`, `arrow`, `polars`,
`postgres`, `clickhouse`, `performance`, `test`.
For the published beta, use `python -m pip install --pre 'privyrex[all]'`.
To install this exact release after publication, use
`python -m pip install 'privyrex[all]==0.5.0b3'`.

## Quick start

```python
import base64
import os
import secrets

from privyrex import PrivacyEngine, PIIScanner

# Synthetic example only; generate/configure stable keys securely in real use.
os.environ["PRX_DEMO_KEY"] = base64.b64encode(secrets.token_bytes(32)).decode("ascii")

records = [
    {"customer_id": 101, "email": "demo@example.invalid", "age": 37, "amount": 250},
    {"customer_id": 102, "email": None, "age": 41, "amount": 500},
]

discovery = PIIScanner(max_rows=1000).scan_records(records)
print(discovery.generate_yaml())  # Conservative draft, review required.

policy = {
    "policy_id": "customers.analytics",
    "version": "1",
    "key": {"env": "PRX_DEMO_KEY", "version": "1"},
    "columns": {
        "customer_id": {"classification": "pii", "method": "hmac_sha256", "domain": "customer"},
        "email": {"classification": "pii", "method": "suppress"},
        "age": {"classification": "quasi", "method": "generalize_int", "width": 5},
        "amount": {"classification": "non_pii", "method": "keep"},
    },
}
result = PrivacyEngine.from_dict(policy).transform_records(records)
assert result.audit.rows_processed == 2
assert result.data[0]["email"] is None
print(result.audit.to_dict())  # Metadata only; do not log result.data.
```

The same policy can be loaded from reviewed YAML or JSON. Each input column
must have an explicit rule. `keep` requires `classification: non_pii`;
classification is an operator decision, not an automatic assurance.

| Method | Effect |
| --- | --- |
| `hmac_sha256` | Deterministic typed token; shared key/domain/version preserves approved joins |
| `mask` | Preserves configured leading/trailing characters (or masks entire short string) |
| `redact` | Replaces non-null input with a fixed marker |
| `suppress` | Replaces values with null |
| `generalize_int` | Buckets integers |
| `date_generalize` | Generalizes ISO date to month or year |
| `keep` | Retains explicitly approved non-PII values |

Null values remain null. The precise supported types differ by adapter.
HMAC tokens remain potentially personal data. Never use a demo key in real
deployments, and avoid printing output tokens, identifiers or keys.

## Discovery extensions in 0.5.0b3

- Whole-cell IPv4/IPv6 detection and refined column hints.
- Heuristic name and address evidence for selected RU/KZ/EN forms, and
  context-gated birth-date validation.
- Optional explainable context review that preserves all original candidates.
- Additive custom detectors for trusted application-specific Python rules.

```python
import re
from privyrex import Detector, PIIScanner

pattern = re.compile(r"PT-[0-9]{6}")
patient_code = Detector(
    "ORG_PATIENT_CODE",
    lambda value: pattern.fullmatch(value) is not None,
    ("patient_code",),
)
scanner = PIIScanner(extra_detectors=[patient_code])
report = scanner.scan_records([
    {"email": "demo@example.invalid", "field_01": "PT-000001"},
])
print(report.summary(include_context=True))  # Aggregate evidence only.
```

Custom detectors receive eligible whole-cell strings and run as trusted
Python code, without sandboxing. They must be synchronous and return bool.
Both built-in and custom findings remain review candidates. Unknown columns
must also be reviewed; a suppress-all draft is not a release authorization.
No claim of complete detection, anonymity or production accuracy is made.
See [discovery notes](https://github.com/yurchik86k-code/privyrex/blob/main/docs/DISCOVERY.md)
for supported formats, constraints and limitations.

## Pipelines and scale

For Parquet and databases, bounded batches avoid materializing the entire
dataset in Python. Records, pandas, Arrow and Polars results are in memory.
Batch size is not a byte or RSS guarantee. No claim of unlimited machine
capacity is made.

The previously tested 0.3.0 synthetic Parquet scenario processed 10 million
rows at about 97k rows/s on a Windows laptop. That is a historical smoke
measurement, not a current performance promise or database benchmark.

## Documentation

- [API and policies](https://github.com/yurchik86k-code/privyrex/blob/main/docs/API.md)
- [Discovery](https://github.com/yurchik86k-code/privyrex/blob/main/docs/DISCOVERY.md)
- [PostgreSQL](https://github.com/yurchik86k-code/privyrex/blob/main/docs/POSTGRESQL.md)
- [ClickHouse](https://github.com/yurchik86k-code/privyrex/blob/main/docs/CLICKHOUSE.md)
- [Threat model and limitations](https://github.com/yurchik86k-code/privyrex/blob/main/docs/THREAT_MODEL.md)
- [Preparation and validation report](https://github.com/yurchik86k-code/privyrex/blob/main/docs/QA_v0.5.0b3.md)
- [Release checklist](https://github.com/yurchik86k-code/privyrex/blob/main/docs/RELEASE.md)
- [Security reporting](https://github.com/yurchik86k-code/privyrex/blob/main/SECURITY.md)
- [Contributing](https://github.com/yurchik86k-code/privyrex/blob/main/CONTRIBUTING.md)

## Development and testing

Windows PowerShell, from the source directory:

```powershell
& ".\scripts\Test-Privyrex.ps1"
```

The QA script creates its own Python 3.12 venv, isolates pip configuration and
runs regression plus synthetic demos. Optional disposable database labs:

```powershell
& ".\scripts\Test-PostgresLab.ps1"
& ".\scripts\Test-ClickHouseLab.ps1"
```

Read the adapter docs first: Docker lab images are downloaded separately,
and the labs refuse to start with insufficient available RAM. They use random
container names and synthetic data only. No existing project containers or
volumes are changed.

Linux/macOS development:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -c requirements-performance.txt -e '.[all,test]'
python -m pip check
python -m pytest -ra
python examples/demo.py
python examples/discovery_demo.py
python examples/custom_detector_demo.py
```

The local release gate builds a source distribution and wheel, checks package
metadata and archive contents, tests the installed wheel separately and audits
the actual resolved dependency snapshot. It does not upload anything:

```powershell
& ".\scripts\Test-Release.ps1"
```

Apache License 2.0. The community library may be used commercially under the
license without artificial data-volume restrictions. Proprietary extensions,
if developed, will be separately distributed.
