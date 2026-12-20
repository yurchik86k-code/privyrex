# Preparation QA — 0.5.0b1 (2026-12-20)

## Verified baseline

The source is the exact v0.4.2 RC archive plus the previously independently
applied empty-stream hotfix. User-provided Windows QA logs:
- 168 pytest cases and 69 subtests passed after the hotfix.
- ClickHouse 25.8.33.6 lab passed twice independently, including strict schema,
  empty-table handling, HMAC join, Decimal, Unicode, UInt64, no-overwrite and
  stage cleanup. Safety RAM guard refused unsafe starts. No running lab
  remained after the first successful rerun.
- Previous v0.4.1 PostgreSQL 17 integration passed.
These are historical verified results, not live tests of this new artifact.

## Preparation review

| Scope | Result / decision |
| --- | --- |
| Policy and HMAC code | Reviewed explicit schema, rule allowlist, YAML safety, typed domain separation; unchanged |
| Discovery | Conservative draft preserved; limitations documented |
| DB adapters | Read-only/source and staging/transaction guards reviewed; unchanged from hotfix |
| Parquet | Found unsanitized cleanup error / ambiguous status; fixed and three tests added |
| Threat model | Updated outdated v0.1 claims and documented trust boundaries |
| Packaging | SPDX license metadata, explicit Python 3.12-only range, manifest, consolidated optional extra |
| Release automation | CI, local distribution integrity and advisory checks; no automatic publication |
| Name availability | Exact general web searches did not establish a visible collision; direct registry endpoints unavailable from authoring tools. Not cleared. Local preflight and manual review still required. |

## Authoring validation

Linux Python 3.12.16, PyYAML 6.0.3, pandas 2.2.3. 47 dependency-independent
unittest cases (24 CH + 3 hotfix + 17 PG + 3 beta hardening) passed.
Core/discovery demos and compilation PASS. Setuptools built the sdist locally; the wheel was built from an extracted sdist. Archive safety, package contents, SPDX metadata and matching executable files verified. The offline installed-wheel smoke passed in a dedicated venv reusing authoring system site packages (PyYAML); this is not a fresh public-index dependency install. CI YAML parsed locally. The authoring environment attempted public dependency installation, but the package index was not reachable with a usable package result; cannot
install the missing full optional dependency set or execute live Docker labs.
Full pytest regression (expected 171 cases plus subtests), isolated public
index install, pip-audit advisory service, Twine and actual CI must be
confirmed before publication. No independent penetration test or legal
clearance was performed.

See RELEASE.md for mandatory open gates, including public name verification.
