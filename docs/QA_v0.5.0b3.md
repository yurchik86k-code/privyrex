# Preparation QA — 0.5.0b3

## Baseline and scope

P1–P4 discovery work on the Community beta following 0.5.0b2. Runtime
transformations and dependency declarations remain unchanged in this release
preparation. Context and custom detectors are part of the existing merged P4
source. Package metadata, documentation and release validation are updated.
This document records historical development evidence and the required release
gates; it does not certify a production deployment.

## Development-stage evidence

Windows local QA logs supplied by the maintainer:

| Stage | Regression tests passed |
| --- | ---: |
| P1 — Core Discovery | 253 |
| P2 — Semantic Discovery | 380 |
| P3 — Context-aware Discovery | 466 |
| P4 — Custom Detector Foundation | 547 + 69 subtests |

P4 custom detector demo and standard synthetic demos passed. P4 Windows and
Linux local tests included the tested database adapter unit contracts.
The maintainer reported all P4 CI jobs green and merged. Do not treat this
as release-candidate CI; the release commit must pass independently.

P3/P4 A/B (100 synthetic rows, three repetitions; Windows):

| Fixture | P3 raw F1 | P4 raw F1 |
| --- | ---: | ---: |
| Named schema | 94.12% | 94.12% |
| Opaque schema | 87.50% | 87.50% |
| Context challenge | 76.19% | 76.19% |

Full default reports including context evidence and candidate metrics matched
exactly. Custom plus built-in detection and suppress-all draft passed.
Independent authoring runs on 100 and 1000 synthetic rows also passed the
same parity checks. These small synthetic fixture scores are not independent
production accuracy estimates, a performance guarantee, or a comparison to
Presidio. Review queues are not a separate detection accuracy metric or an
automatic release authorization.

## Release-specific gates

- 549 regression cases (547 inherited + 2 release contract tests) and 69
  subtests expected with the tested dependency set.
- Local synthetic transformation, discovery and custom-detector demos.
- All four CI jobs on the actual release commit, including live database labs.
- Sdist and wheel module equality, metadata and SHA256 checks.
- Strict Twine check, isolated installed-wheel transform and discovery demo,
  public dependency snapshot and advisory audit; any failed or unavailable
  mandatory gate blocks publication.
- Confirm exact TestPyPI distribution hashes and fresh install before PyPI.
  Verify production registry files and independent installation after upload.

See [RELEASE.md](RELEASE.md). No publication, independent security audit,
production validation or formal compliance assurance is implied.
