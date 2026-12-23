# Changelog

## Unreleased - Discovery Core P1

- Add strict IPv4/IPv6 whole-cell candidate detection without new dependencies.
- Disambiguate IP, email-address and physical-address header hints, normalize acronyms and
  reduce false header-only email/phone findings for explicit metadata fields.
- Preserve real value matches, custom detectors, conservative drafts and
  transformation APIs. Add targeted regression coverage.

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
