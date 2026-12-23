# Benchmark protocol v0.2.0 (frozen before comparison)

## Research questions

1. How well do the released APIs identify candidate **columns** and column/type pairs in synthetic structured data with meaningful or opaque names?
2. What are their observed elapsed time, CPU time, throughput, initialization time and sampled memory on the same machine, under a fixed configuration?
3. Do both APIs implement an equivalent fixed-marker replacement on the same predefined columns without mutating the input?

This is an API-level comparison, not a comparison of individual text-span recognizers, nor a security or legal certification.

## Versions and settings

- Python 3.12; pandas 2.3.3; psutil 7.2.2 in both isolated environments.
- Privyrex 0.5.0b3 (released PyPI wheel), PIIScanner(max_rows=number of supplied rows), default built-in detectors and default character limit. All candidate findings counted, including header-only findings. Value-evidence-only metrics additionally recorded. Context queues/custom detectors not used to filter predictions.
- Presidio Structured 0.0.10, Analyzer/Anonymizer 2.2.366, spaCy 3.8.21, model en_core_web_sm 3.8.0; PandasAnalysisBuilder with n=len(frame), language=en, selection_strategy=most_common. Default recognizers, local bundled public suffix list, no external network lookup or custom tuning. Presidio returns one dominant type per column; Privyrex may return multiple.
- Version checks, complete installed-package snapshots and SHA-256 hashes of benchmark scripts and fixtures are captured. Transitive versions are recorded but not hash-locked across platforms. Report profiles must have the same resolved versions for each engine and same reported hardware. This is not cryptographic attestation of a host.

## Fixtures and pre-registered matrix

The original synthetic-v1 generator is unchanged (100-row, seed-42 named digest matches prior experiment). It contains eight positive and seven negative columns; opaque changes only headers. This preserves an anchor to the previous 0.5.0b2 smoke run, but that historical one-repeat run is **not** combined into this benchmark's timings.

The new synthetic-v2 suite is independently generated from six hand-designed families:

| Family | Purpose |
|---|---|
| english | English-style names and addresses, email, phones, cards, IP, DOB and controls |
| multilingual | RU/KZ plus other scripts and selected non-English formats, with Unicode column labels |
| sparse | One positive value at a seeded position per sensitive column, mixed with missing values and placeholders |
| ambiguous | Sensitive data under misleading field names, arbitrary person identifiers and non-personal fields with sensitive-looking values |
| mixed | Two true sensitivity types in a single column, including cases where only one dominant type can be returned |
| negative | No positive columns according to fixture semantics; status, counts, business-address/name collisions, card-like references and IP-like software versions |

All data is fabricated; example domains, documented test IP ranges, fictional phone ranges and public test card numbers are used. Semantic labels describe fixture intent, not actual personal data. Identical-looking values may intentionally be positive or negative depending on semantic purpose. This tests column classification rather than equating every regex match with real PII. Negative-only cases expose false alarms, even where recall is undefined.

The two header modes contain identical values for every family/seed. Two seeds (17 and 73) vary example selection and sparse positions; they are correlated template variants. They are not independent samples of production data.

| Profile | Rows per case | Cases (without engine) | Engine runs |
|---|---:|---:|---:|
| smoke | 100 legacy / 20 new | 10 | 20 |
| quality | 100 | 6 families × 2 seeds × 2 header modes | 48 |
| performance-100 | 100 | 2 headers × 2 stages × 5 repeats | 40 |
| performance-1000 | 1,000 | 2 headers × 2 stages × 5 repeats | 40 |

Smoke is a compatibility check only. Quality reports one observation per seeded fixture/header/engine. Performance uses five fresh repetitions on the legacy fixture, including discovery and fixed-policy transformation; no extrapolation to production-scale databases. No adaptive threshold tuning or selective removal of difficult examples. Any protocol changes require a new kit revision and new runs for publication.

## Metrics

Binary candidate: TP, FP, FN and TN at column level. Precision=TP/(TP+FP), recall=TP/(TP+FN), F1=2TP/(2TP+FP+FN), FPR=FP/(FP+TN); undefined denominators are N/A/null. A column with multiple types still counts once for binary detection. Exact typed metrics count (column, type) pairs.

- typed_common: EMAIL, PHONE, PAYMENT_CARD only. All types outside this scope are excluded from both truth and prediction.
- typed_all: all labels, mapping EMAIL_ADDRESS→EMAIL, PHONE_NUMBER→PHONE, CREDIT_CARD→PAYMENT_CARD, PERSON→PERSON_NAME. LOCATION is not postal address and DATE_TIME is not necessarily DOB. Unmapped predictions remain explicit.
- Raw per-type metrics and predicted labels are preserved. Value-only Privyrex metrics are supplementary; don't mix them with default candidate metrics. Single dominant type versus multiple candidates fundamentally changes typed outcomes.
- Aggregate micro counts across six families and two seeds separately for named and opaque; do not sum the two modes as though they were independent. Also show each family separately. Quality of the multilingual family with English-only Presidio NLP is exploratory, not a language-neutral evaluation.
- A no-finding column is not certified safe. Column-level recall does not describe cell-level recall. This is not a comparison of anonymization efficacy.

## Performance and transformation

One fresh process per case and engine. Counterbalance which engine starts first. Fixed environment thread hints (OMP, OpenBLAS, MKL, NumExpr = 1); they are not hard OS CPU restrictions. Generate data outside measured API operation; initialize engine, warm on a separate slice of up to 10 rows, then time one scan/transform and its output extraction. Use perf_counter for wall time, process_time for CPU. Output checks and report serialization outside elapsed measurement.

Transformation is independent of discovery: three predefined columns are fully non-null and replaced with the exact same string [REDACTED]. Other values and column order must match an explicit reference frame. Input must stay unchanged. Presidio includes a deep copy to provide non-mutating behavior. Does not test HMAC, irreversible anonymization, masking, null semantics, cross-table joins or database exports.

Report medians, min/max, rows/s, cells/s and initialization (excludes pandas import and fixture generation). Whole-process-tree sampled RSS median of observed per-run peaks; 50 ms polling may miss peaks and double-count shared pages. CPU time is process CPU, not sum across descendants. No statistical superiority or speed-at-equal-recall claim. Quality profile timing is not used for performance claims.

## Execution guards and verification

One worker at a time. Require ≥3 GiB system available memory before each worker. Stop worker if sampled process-tree RSS exceeds 2.5 GiB, available RAM falls below 1.5 GiB or timeout expires (default 600 s per process). This is polling, not a hard OS resource limit. No Docker/WSL or other applications are managed. Python audit hook blocks socket connect/DNS during workers; this is not a full network sandbox.

Reports must complete the frozen matrix, contain matching expected synthetic dataset hashes, matching truth and recomputed scores, and verified equivalent replacement output. Performance repeated predictions must be stable for the publication generator (otherwise manually investigate and disclose variability). Every raw run is preserved in JSON, summaries in CSV. A PASS attests to completed checks, not perfect recall. Logs and incomplete runs remain local for diagnosis. Publication generator creates a fresh folder; no git commits, pushes or uploads.

## Sources / reproduction

- Privyrex release: https://pypi.org/project/privyrex/0.5.0b3/
- Privyrex source: https://github.com/yurchik86k-code/privyrex/tree/v0.5.0b3
- Presidio Structured documentation: https://microsoft.github.io/presidio/structured/
- Presidio Structured API: https://microsoft.github.io/presidio/api/structured_python/
- spaCy model: https://github.com/explosion/spacy-models/releases/tag/en_core_web_sm-3.8.0

The suite is not a representative real-world corpus. Results reflect the selected defaults and nested dependencies on one host, and should not be marketed as universal ranking. No claims on NER, free-text, regulatory compliance, threat resistance, regional identity document detection or production data protection.
