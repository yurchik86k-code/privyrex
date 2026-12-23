# Public beta release checklist — 0.5.0b3

No repository, TestPyPI or PyPI publish action is performed by the QA scripts.
Do not upload the development ZIP itself to PyPI.

## Local candidate

- [ ] Create a dedicated release worktree from reviewed P4 main.
- [ ] Run scripts/Test-Privyrex.ps1 (expected 549 tests and 69 subtests with
      the tested dependency set; includes all three synthetic demos).
- [ ] Review dependency snapshot and provenance; no private index or credentials.
- [ ] Run scripts/Test-Release.ps1. All steps must pass; audit unavailability,
      values skipped or findings are blocking, not green.
- [ ] Review generated wheel/sdist checksums and matching version 0.5.0b3.
- [ ] Confirm distribution content includes the semantic and context modules,
      required docs and synthetic tests; no private or generated data.
- [ ] Confirm DB smoke on candidate (prefer CI runner rather than repeating
      resource-heavy laptop labs). Historical integration success is not candidate CI.

## Repository

- [ ] Confirm package/project ownership and intended GitHub URLs.
- [ ] Inspect release diff for credentials, internal references and real personal data.
- [ ] Maintain branch protection and private vulnerability reporting.
- [ ] Verify Actions pins and review dependency updates separately.
      CI has read-only token and no publishing job.
- [ ] Require all four checks on the release PR and the merged main commit.
- [ ] Tag the exact reviewed merge commit as v0.5.0b3 only after green CI.
      Rebuild from a clean checkout of that commit, then run the release gate.
      Do not publish an artifact from a pre-merge or dirty checkout.

## Publication (separate authorized step)

1. Verify ownership of the existing Privyrex project on the intended PyPI
   and TestPyPI accounts, enable MFA and confirm 0.5.0b3 has not been uploaded.
2. Test the final two distributions in TestPyPI with its own credentials.
   Never add TestPyPI as an extra index for resolving ordinary dependencies.
   Install dependencies from public PyPI, then install the exact TestPyPI
   wheel with --no-deps in a fresh venv. Verify both remote SHA256 values.
3. Prefer PyPI Trusted Publishing (OIDC) via a separate manually approved
   publishing workflow/environment, restricted to intended repository,
   workflow and release ref. Otherwise use a narrowly scoped project token
   through a prompt, not shell history. Never share tokens.
4. Upload the exact reviewed distributions (same SHA256 as TestPyPI) to PyPI.
   Verify registry metadata, both checksums and independent installation from
   production PyPI. Create a GitHub pre-release for v0.5.0b3.
5. Announce beta status honestly. No guarantees of anonymization or regulatory
   compliance and no unsupported performance claims.

References:
- https://packaging.python.org/en/latest/guides/using-testpypi/
- https://docs.pypi.org/trusted-publishers/
- https://github.com/pypa/pip-audit
