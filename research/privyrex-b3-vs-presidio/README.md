# Privyrex 0.5.0b3 vs Presidio Structured 0.0.10

Reproducible synthetic structured-data benchmark. This is not a privacy or production-readiness certification.

## Executive summary

Completed on 23 December 2026. The publication contains **128 recorded worker runs**:
48 quality runs and 80 performance runs. The separate 20-run compatibility smoke
test is not part of these measurements. All three profiles passed the frozen
matrix, input-digest, version and output checks. All 40 fixed-marker transformation
runs matched the expected output, and repeated discovery predictions were stable.

### Discovery quality (synthetic-v2)

| Metric | Privyrex | Presidio |
| --- | ---: | ---: |
| Binary F1, named | 84.38% | 75.86% |
| Binary recall, named | 96.43% | 98.21% |
| Binary precision, named | 75.00% | 61.80% |
| Binary F1, opaque | 78.69% | 75.86% |
| Binary recall, opaque | 85.71% | 98.21% |
| Binary precision, opaque | 72.73% | 61.80% |
| Common-type F1 (EMAIL/PHONE/PAYMENT_CARD), either schema | 89.66% | 81.48% |

Privyrex had fewer binary false positives (18 vs 34 in each schema) but
more binary false negatives (2 vs 1 for named, 8 vs 1 for opaque).
The ambiguous family favored Presidio in binary F1. On the negative-only
family, both produced false alarms (8/20 vs 10/20 non-sensitive columns
per schema). The mixed-language and multi-type cases must be interpreted
in light of the selected English NLP model and single-type versus
multi-type outputs. These are column-level metrics, not cell-level recall.

### Performance (legacy synthetic-v1)

| Rows | Schema | Discovery median, Privyrex / Presidio (s) | Binary F1, Privyrex / Presidio | Transformation median, Privyrex / Presidio (ms) |
| ---: | --- | ---: | ---: | ---: |
| 100 | Named | 0.01967 / 5.24146 | 94.12% / 80.00% | 1.160 / 1.986 |
| 100 | Opaque | 0.01647 / 6.79388 | 87.50% / 80.00% | 1.114 / 1.799 |
| 1,000 | Named | 0.11211 / 64.39869 | 94.12% / 80.00% | 7.081 / 17.522 |
| 1,000 | Opaque | 0.12703 / 73.74057 | 87.50% / 80.00% | 7.092 / 17.839 |

Observed discovery elapsed-time ratios (Presidio / Privyrex) range from
266x to 581x under these specific API configurations. **This is not a
speed-at-equal-recall claim**: engines use different detection strategies
and return different predictions. For the equivalent, policy-driven fixed-marker transformation, Presidio's
median elapsed time was 1.61x–2.52x Privyrex's median elapsed time. At 1,000 rows, median
sampled whole-worker peak RSS during discovery was about 70.4–70.5 MiB
for Privyrex and 188.3–188.5 MiB for Presidio. Initialization is measured
separately. The legacy performance fixture is distinct from the expanded
quality suite; do not combine their quality and speed into a matched score.

The experiment does not measure JOIN preservation, HMAC, SQL connectors,
production-scale data, or full privacy guarantees. The detailed results
below include all cases, including those where Presidio performed better.

## Reproduce and verify

- [Frozen benchmark source and run instructions](benchmark/README.md).
- [Methodology](METHODOLOGY.md).
- [Benchmark source hash manifest](source-hashes.json) describes the exact
  installed kit files (paths relative to benchmark/).
- [Publication SHA-256 manifest](SHA256SUMS.json) covers all included files
  except the manifest itself. The local .gitattributes preserves file bytes,
  including CSV line endings, on checkout.
- The three original report JSON documents and CSV summaries are included
  below. The exporter revalidated their scores and environment fingerprints.
  The publication is documentation only: no library behavior was changed.

## Configuration

- Platform: Windows-11-10.0.26300-SP0
- CPU: Intel64 Family 6 Model 154 Stepping 3, GenuineIntel; logical CPUs: 12; RAM: 15.74 GiB.
- Python: presidio 3.12.10, privyrex 3.12.10
- Versions: Privyrex 0.5.0b3; Presidio Structured 0.0.10, analyzer/anonymizer 2.2.366; English spaCy en_core_web_sm 3.8.0.
- Identical inputs per pair; default built-in Privyrex candidates (including header-only), Presidio dominant entity with most_common and English model; all supplied rows requested.
- See [methodology](METHODOLOGY.md), raw JSON and frozen source hashes. Quality runs are single observations of each seeded fixture; five fresh processes per engine/case for performance.

## Quality: synthetic-v2 (100 rows per case)

Micro counts across six fixture families and two seeds **separately for named and opaque schemas**. Seeds/header variants are correlated, not independent real-world datasets.
N/A is an undefined denominator, not zero. Mixed-language data with an English model is exploratory. No thresholds were tuned on the suite.

| Schema | Engine | Scope | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| named | privyrex | binary_all | 54 | 18 | 2 | 0.75 | 0.964286 | 0.84375 |
| named | privyrex | typed_common | 26 | 6 | 0 | 0.8125 | 1 | 0.896552 |
| named | privyrex | typed_all | 60 | 18 | 4 | 0.769231 | 0.9375 | 0.84507 |
| named | presidio | binary_all | 55 | 34 | 1 | 0.617978 | 0.982143 | 0.758621 |
| named | presidio | typed_common | 22 | 6 | 4 | 0.785714 | 0.846154 | 0.814815 |
| named | presidio | typed_all | 37 | 52 | 27 | 0.41573 | 0.578125 | 0.48366 |
| opaque | privyrex | binary_all | 48 | 18 | 8 | 0.727273 | 0.857143 | 0.786885 |
| opaque | privyrex | typed_common | 26 | 6 | 0 | 0.8125 | 1 | 0.896552 |
| opaque | privyrex | typed_all | 54 | 18 | 10 | 0.75 | 0.84375 | 0.794118 |
| opaque | presidio | binary_all | 55 | 34 | 1 | 0.617978 | 0.982143 | 0.758621 |
| opaque | presidio | typed_common | 22 | 6 | 4 | 0.785714 | 0.846154 | 0.814815 |
| opaque | presidio | typed_all | 37 | 52 | 27 | 0.41573 | 0.578125 | 0.48366 |

### Binary quality by fixture family

| Family | Schema | Engine | TP | FP | FN | TN | Precision | Recall | F1 | FPR |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ambiguous | named | privyrex | 8 | 10 | 2 | 4 | 0.444444 | 0.8 | 0.571429 | 0.714286 |
| ambiguous | named | presidio | 10 | 12 | 0 | 2 | 0.454545 | 1 | 0.625 | 0.857143 |
| ambiguous | opaque | privyrex | 6 | 10 | 4 | 4 | 0.375 | 0.6 | 0.461538 | 0.714286 |
| ambiguous | opaque | presidio | 10 | 12 | 0 | 2 | 0.454545 | 1 | 0.625 | 0.857143 |
| english | named | privyrex | 14 | 0 | 0 | 10 | 1 | 1 | 1 | 0 |
| english | named | presidio | 14 | 4 | 0 | 6 | 0.777778 | 1 | 0.875 | 0.4 |
| english | opaque | privyrex | 12 | 0 | 2 | 10 | 1 | 0.857143 | 0.923077 | 0 |
| english | opaque | presidio | 14 | 4 | 0 | 6 | 0.777778 | 1 | 0.875 | 0.4 |
| mixed | named | privyrex | 8 | 0 | 0 | 6 | 1 | 1 | 1 | 0 |
| mixed | named | presidio | 8 | 4 | 0 | 2 | 0.666667 | 1 | 0.8 | 0.666667 |
| mixed | opaque | privyrex | 8 | 0 | 0 | 6 | 1 | 1 | 1 | 0 |
| mixed | opaque | presidio | 8 | 4 | 0 | 2 | 0.666667 | 1 | 0.8 | 0.666667 |
| multilingual | named | privyrex | 12 | 0 | 0 | 8 | 1 | 1 | 1 | 0 |
| multilingual | named | presidio | 12 | 4 | 0 | 4 | 0.75 | 1 | 0.857143 | 0.5 |
| multilingual | opaque | privyrex | 10 | 0 | 2 | 8 | 1 | 0.833333 | 0.909091 | 0 |
| multilingual | opaque | presidio | 12 | 4 | 0 | 4 | 0.75 | 1 | 0.857143 | 0.5 |
| negative | named | privyrex | 0 | 8 | 0 | 12 | 0 | N/A | 0 | 0.4 |
| negative | named | presidio | 0 | 10 | 0 | 10 | 0 | N/A | 0 | 0.5 |
| negative | opaque | privyrex | 0 | 8 | 0 | 12 | 0 | N/A | 0 | 0.4 |
| negative | opaque | presidio | 0 | 10 | 0 | 10 | 0 | N/A | 0 | 0.5 |
| sparse | named | privyrex | 12 | 0 | 0 | 8 | 1 | 1 | 1 | 0 |
| sparse | named | presidio | 11 | 0 | 1 | 8 | 1 | 0.916667 | 0.956522 | 0 |
| sparse | opaque | privyrex | 12 | 0 | 0 | 8 | 1 | 1 | 1 | 0 |
| sparse | opaque | presidio | 11 | 0 | 1 | 8 | 1 | 0.916667 | 0.956522 | 0 |

### Typed quality by fixture family

| Family | Schema | Engine | Scope | TP | FP | FN | Precision | Recall | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ambiguous | named | privyrex | typed_common | 4 | 4 | 0 | 0.5 | 1 | 0.666667 |
| ambiguous | named | privyrex | typed_all | 8 | 10 | 2 | 0.444444 | 0.8 | 0.571429 |
| ambiguous | named | presidio | typed_common | 4 | 4 | 0 | 0.5 | 1 | 0.666667 |
| ambiguous | named | presidio | typed_all | 6 | 16 | 4 | 0.272727 | 0.6 | 0.375 |
| ambiguous | opaque | privyrex | typed_common | 4 | 4 | 0 | 0.5 | 1 | 0.666667 |
| ambiguous | opaque | privyrex | typed_all | 6 | 10 | 4 | 0.375 | 0.6 | 0.461538 |
| ambiguous | opaque | presidio | typed_common | 4 | 4 | 0 | 0.5 | 1 | 0.666667 |
| ambiguous | opaque | presidio | typed_all | 6 | 16 | 4 | 0.272727 | 0.6 | 0.375 |
| english | named | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| english | named | privyrex | typed_all | 14 | 0 | 0 | 1 | 1 | 1 |
| english | named | presidio | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| english | named | presidio | typed_all | 10 | 8 | 4 | 0.555556 | 0.714286 | 0.625 |
| english | opaque | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| english | opaque | privyrex | typed_all | 12 | 0 | 2 | 1 | 0.857143 | 0.923077 |
| english | opaque | presidio | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| english | opaque | presidio | typed_all | 10 | 8 | 4 | 0.555556 | 0.714286 | 0.625 |
| mixed | named | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| mixed | named | privyrex | typed_all | 14 | 0 | 2 | 1 | 0.875 | 0.933333 |
| mixed | named | presidio | typed_common | 3 | 0 | 3 | 1 | 0.5 | 0.666667 |
| mixed | named | presidio | typed_all | 5 | 7 | 11 | 0.416667 | 0.3125 | 0.357143 |
| mixed | opaque | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| mixed | opaque | privyrex | typed_all | 14 | 0 | 2 | 1 | 0.875 | 0.933333 |
| mixed | opaque | presidio | typed_common | 3 | 0 | 3 | 1 | 0.5 | 0.666667 |
| mixed | opaque | presidio | typed_all | 5 | 7 | 11 | 0.416667 | 0.3125 | 0.357143 |
| multilingual | named | privyrex | typed_common | 4 | 0 | 0 | 1 | 1 | 1 |
| multilingual | named | privyrex | typed_all | 12 | 0 | 0 | 1 | 1 | 1 |
| multilingual | named | presidio | typed_common | 4 | 0 | 0 | 1 | 1 | 1 |
| multilingual | named | presidio | typed_all | 8 | 8 | 4 | 0.5 | 0.666667 | 0.571429 |
| multilingual | opaque | privyrex | typed_common | 4 | 0 | 0 | 1 | 1 | 1 |
| multilingual | opaque | privyrex | typed_all | 10 | 0 | 2 | 1 | 0.833333 | 0.909091 |
| multilingual | opaque | presidio | typed_common | 4 | 0 | 0 | 1 | 1 | 1 |
| multilingual | opaque | presidio | typed_all | 8 | 8 | 4 | 0.5 | 0.666667 | 0.571429 |
| negative | named | privyrex | typed_common | 0 | 2 | 0 | 0 | N/A | 0 |
| negative | named | privyrex | typed_all | 0 | 8 | 0 | 0 | N/A | 0 |
| negative | named | presidio | typed_common | 0 | 2 | 0 | 0 | N/A | 0 |
| negative | named | presidio | typed_all | 0 | 10 | 0 | 0 | N/A | 0 |
| negative | opaque | privyrex | typed_common | 0 | 2 | 0 | 0 | N/A | 0 |
| negative | opaque | privyrex | typed_all | 0 | 8 | 0 | 0 | N/A | 0 |
| negative | opaque | presidio | typed_common | 0 | 2 | 0 | 0 | N/A | 0 |
| negative | opaque | presidio | typed_all | 0 | 10 | 0 | 0 | N/A | 0 |
| sparse | named | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| sparse | named | privyrex | typed_all | 12 | 0 | 0 | 1 | 1 | 1 |
| sparse | named | presidio | typed_common | 5 | 0 | 1 | 1 | 0.833333 | 0.909091 |
| sparse | named | presidio | typed_all | 8 | 3 | 4 | 0.727273 | 0.666667 | 0.695652 |
| sparse | opaque | privyrex | typed_common | 6 | 0 | 0 | 1 | 1 | 1 |
| sparse | opaque | privyrex | typed_all | 12 | 0 | 0 | 1 | 1 | 1 |
| sparse | opaque | presidio | typed_common | 5 | 0 | 1 | 1 | 0.833333 | 0.909091 |
| sparse | opaque | presidio | typed_all | 8 | 3 | 4 | 0.727273 | 0.666667 | 0.695652 |

Per-type results and every predicted column/type are available in quality/report.json. The negative-only family is assessed using false positives and FPR.

## Performance: legacy synthetic-v1

Elapsed time excludes fixture creation and correctness checks; includes the API operation and output extraction. Time is not at equal recall. RSS is sampled whole-process-tree memory, not operation-only allocation.
Both transformation APIs are checked against the same fixed marker replacement (not discovery-driven).

| Rows | Schema | Stage | Engine | Runs | Median s | Min s | Max s | Rows/s | Peak RSS MiB median | Init s median | Binary F1 | Common typed F1 | All typed F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 100 | named | discovery | presidio | 5 | 5.24146 | 4.24072 | 9.37994 | 19.0786 | 178.73 | 1.59336 | 0.8 | 0.75 | 0.5 |
| 100 | named | discovery | privyrex | 5 | 0.0196693 | 0.0165509 | 0.0228463 | 5084.07 | 69.32 | 0.0509798 | 0.941176 | 0.888889 | 0.941176 |
| 100 | named | transformation | presidio | 5 | 0.0019857 | 0.0018163 | 0.0022069 | 50360.1 | 128.05 | 1.58373 | N/A | N/A | N/A |
| 100 | named | transformation | privyrex | 5 | 0.0011598 | 0.0011015 | 0.0012884 | 86221.8 | 69.65 | 0.0456425 | N/A | N/A | N/A |
| 100 | opaque | discovery | presidio | 5 | 6.79388 | 4.17771 | 8.94174 | 14.7191 | 178.37 | 1.7535 | 0.8 | 0.75 | 0.5 |
| 100 | opaque | discovery | privyrex | 5 | 0.0164714 | 0.0156717 | 0.022181 | 6071.13 | 69.14 | 0.0412897 | 0.875 | 0.888889 | 0.875 |
| 100 | opaque | transformation | presidio | 5 | 0.001799 | 0.0016994 | 0.0018417 | 55586.4 | 128.05 | 1.26197 | N/A | N/A | N/A |
| 100 | opaque | transformation | privyrex | 5 | 0.0011143 | 0.0010376 | 0.0014626 | 89742.4 | 69.14 | 0.0413844 | N/A | N/A | N/A |
| 1000 | named | discovery | presidio | 5 | 64.3987 | 42.6903 | 82.8096 | 15.5283 | 188.5 | 1.54635 | 0.8 | 0.888889 | 0.6 |
| 1000 | named | discovery | privyrex | 5 | 0.112109 | 0.110973 | 0.134022 | 8919.91 | 70.5 | 0.0414414 | 0.941176 | 0.888889 | 0.941176 |
| 1000 | named | transformation | presidio | 5 | 0.0175222 | 0.0168265 | 0.0183435 | 57070.5 | 129.86 | 1.25695 | N/A | N/A | N/A |
| 1000 | named | transformation | privyrex | 5 | 0.0070807 | 0.0069495 | 0.0072802 | 141229 | 72.56 | 0.0410382 | N/A | N/A | N/A |
| 1000 | opaque | discovery | presidio | 5 | 73.7406 | 48.8463 | 83.1593 | 13.5611 | 188.32 | 1.68551 | 0.8 | 0.888889 | 0.6 |
| 1000 | opaque | discovery | privyrex | 5 | 0.127029 | 0.119555 | 0.145567 | 7872.23 | 70.43 | 0.0474524 | 0.875 | 0.888889 | 0.875 |
| 1000 | opaque | transformation | presidio | 5 | 0.0178389 | 0.0168527 | 0.0206066 | 56057.3 | 129.73 | 1.25433 | N/A | N/A | N/A |
| 1000 | opaque | transformation | privyrex | 5 | 0.0070922 | 0.0070072 | 0.0072775 | 141000 | 72.03 | 0.0414363 | N/A | N/A | N/A |

## Limitations

- Six designed families and two seeds are synthetic, not a random sample of production data. More rows do not create independent columns.
- Presidio Structured returns one dominant type per column; Privyrex may return several. Exact typed metrics reflect this API difference. DATE_TIME is not DOB and LOCATION is not postal ADDRESS.
- Neither a no-finding column nor a conflict review queue is a guarantee of non-PII. This benchmark does not test full anonymization, adversarial input, databases, HMAC or regulatory compliance.
- Five repetitions support descriptive statistics, not a confidence claim. Single host, sampled RSS and a specific dependency stack. No cross-machine or speed-at-equal-accuracy claim.

## Raw evidence

- [quality: JSON](quality/report.json) · [CSV](quality/summary.csv)
- [performance-100: JSON](performance-100/report.json) · [CSV](performance-100/summary.csv)
- [performance-1000: JSON](performance-1000/report.json) · [CSV](performance-1000/summary.csv)

Benchmark source SHA-256 manifest digest: 799240fb424007a8971232c295b7cb27dbd7fe66762b5e3166a9522954a4fa95.
