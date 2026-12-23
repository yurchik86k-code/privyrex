# Development QA (not a comparative benchmark)

Validation on Linux / Python 3.12.16 using a locally built Privyrex 0.5.0b3 wheel and copied matching pandas 2.3.3 / psutil 7.2.2 dependencies in a fresh venv:

- pip check: PASS.
- Unit suite: 16 tests PASS (legacy digest, paired rows, sparse cases, metric arithmetic, missing/duplicate/wrong-digest rejection, frozen matrix).
- 10 real Privyrex smoke worker cases: PASS (4 legacy and 6 new fixture cases).
- 24 real Privyrex quality cases: PASS (all family/seed/header combinations).
- 4 real Privyrex 1,000-row discovery/transformation cases: PASS.
- One additional real controller-launched Privyrex worker with RSS sampler: PASS.
- Publication validation and Markdown generation exercised with temporary artificial unit-test records (not benchmark data); missing run rejected. Temporary records not shipped.
- Presidio was not installed in the development environment. Its API calls are retained from the previous successfully executed lab; expanded fixtures and Windows launchers still require live smoke validation with the user's existing Presidio environment. No direct comparison measurements are included with this kit.

The user's previous report used seed 42, synthetic-v1; its dataset digest is tested. The old library version and one-repetition timings are explicitly excluded from new results. No source changes in either product repository, no publication, no real data.
