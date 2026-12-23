# Changelog

## 0.5.0b3 — Discovery beta

Four additive discovery improvements, with the existing conservative review
requirements and transformation contracts retained. No new runtime dependencies.

### Custom Detector Foundation P4

- Add trusted Python detectors through an additive API without replacing built-in detectors.
- Support the same additive option in PostgreSQL and ClickHouse discovery.
- Validate extension collection sizes, kind collisions, alias bounds and synchronous predicates.
- Keep legacy explicit replacement, aggregate-only context reports and conservative drafts.
- Sanitize callback failures, add a synthetic demo and regression coverage.

### Context-aware Discovery P3

- Add opt-in, explainable context evidence and two review queues without dropping original candidates.
- Recognize narrow business identifier/name conflicts, personal-subject cues and identifier metadata.
- Extend role-specific name and personal identifier schema hints, including selected RU/KZ aliases.
- Preserve default report structure, existing detectors, suppress-all policies and runtime dependencies.

### Semantic Discovery P2

- Add dependency-free whole-cell name and postal-address candidates for selected RU/KZ/EN forms.
- Add context-gated birth-date validation, including native date values in recognized DOB columns.
- Preserve report structure, conservative policy drafts, P1 detection and privacy transformation APIs.
- Document finite heuristic coverage and add focused synthetic regression cases.

### Discovery Core P1

- Add strict IPv4/IPv6 whole-cell candidate detection without new dependencies.
- Disambiguate IP, email-address and physical-address header hints, normalize acronyms and
  reduce false header-only email/phone findings for explicit metadata fields.
- Preserve real value matches, custom detectors, conservative drafts and
  transformation APIs. Add targeted regression coverage.

### Release validation

- Include all P1–P4 discovery modules in artifact validation and run the
  custom detector demo both in regression QA and from the installed wheel.
- Document synthetic benchmark scope and extension trust boundaries.

## 0.5.0b2 - Documentation polish

- Fix documentation URLs in package descriptions.
- Prepare the community beta for publication on PyPI.
- No changes to privacy transformations or dependencies.

## 0.5.0b1 — beta pre-release (2026-12-20)

- Roll up the locally verified 0.4.2 ClickHouse empty-stream hotfix.
- Add English public-facing documentation, API contracts, updated threat
  model, security reporting, contribution guidance and release checklist.
- Modern SPDX packaging metadata, consolidated all extra and explicit
  Python 3.12-only support until additional minors are validated.
- Sanitize Parquet temporary cleanup errors; distinguish publication outcome.
  Add three regression tests.
- Add CI, package archive validation, isolated installed-wheel smoke,
  dependency advisory gate and non-mutating public-name preflight.
- No new connectors, row quotas, hosted service or publication.

## 0.4.2 — local ClickHouse RC and verified hotfix

- Source readonly, schema-only plan, discovery, streaming protected staging,
  strict scalar types, count validation and no-overwrite publication.
- Empty Native streams with absent metadata independently checked.
- User validation: 168 tests + 69 subtests passed; two independent ClickHouse
  25.8.33.6 disposable integration runs passed after hotfix.

## 0.4.1 — PostgreSQL RC

- Read-only snapshot, schema plan, discovery and batched transactional
  protected exports; 141 tests + 24 subtests passed and PostgreSQL lab passed.

## 0.3.0 — columnar and performance RC

- Arrow, Polars and Parquet; 124 tests passed; historical synthetic
  10-million-row Parquet stress test passed.

## 0.2.0 — discovery

- Bounded PII candidate discovery and conservative policy draft.

## 0.1.0 — core

- Core rules, HMAC, policies, records/Pandas and metadata-only audit.
- 61 tests passed.
