# Contributing

We welcome bug reports, documentation and carefully scoped privacy-engineering
improvements. Contributions should be compatible with the Apache-2.0 project
license; do not submit code or data you cannot legally share.

1. Discuss breaking API changes and new adapters before implementation.
2. Use Python 3.12, a fresh virtual environment, and public/approved dependency
   indexes. Install local source with `pip install -e '.[all,test]'`.
3. Include regression tests, synthetic fixtures only and documented
   limitations. Preserve the canonical HMAC format and fail-closed behavior.
4. Run `python -m pytest -ra`, `python -m pip check` and synthetic demos.
   Run isolated database labs for adapter changes.
5. Never commit credentials, local dependency reports, raw datasets, private
   policy identifiers, environment files or build output.
6. Submit a focused pull request; describe risks, tests and docs.

Security findings should be reported privately, per [SECURITY.md](SECURITY.md).
