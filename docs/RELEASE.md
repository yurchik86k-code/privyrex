# First public beta release checklist

No repository, TestPyPI or PyPI publish action is performed by this project.
Do not upload the development ZIP itself to PyPI.

## Local candidate

- [ ] Extract fresh v0.5.0b1 into a new directory.
- [ ] Run scripts/Test-Privyrex.ps1 (expected 171 test cases plus subtests).
- [ ] Review dependency snapshot and provenance; no private index or credentials.
- [ ] Run scripts/Test-Release.ps1. All steps must pass; audit unavailability,
      values skipped or findings are blocking, not green.
- [ ] Review generated wheel/sdist checksums and version.
- [ ] Confirm source distribution contains only code, docs and synthetic tests.
- [ ] Confirm DB smoke on candidate (prefer CI runner rather than repeating
      resource-heavy laptop labs). Historical 0.4.2 success is not candidate CI.

Run scripts/check_public_name.py with the project Python. Public 404 means
only no visible project in that request; registry reservations, trademarks,
similar names and domains require separate review. Confirm intended GitHub
owner and repo. Use official trademark registries for target markets
(e.g. WIPO Global Brand Database); no legal clearance is supplied.

## Repository

- [ ] Verify license ownership and third-party notices before public commit.
- [ ] Create private repository first; inspect committed files, ensure no
      credentials/internal project references or real personal data.
- [ ] Configure branch protection and private vulnerability reporting.
- [ ] Verify Actions commit SHAs in their official repositories and review
      dependency updates. CI has read-only token and no publishing job.
- [ ] Require all checks to pass on the actual tag/commit to be released.
- [ ] Confirm maintainer/project URLs and update the project metadata before
      final packaging; no fabricated URLs are in this candidate.

## Publication (separate authorized step)

1. Enable MFA on the intended GitHub and PyPI accounts. Verify package-name
   ownership/availability and the proposed project owner.
2. Test in TestPyPI using its own account/credentials. Never add TestPyPI as
   an extra index for resolving normal dependencies. Smoke-install the test
   artifact in a fresh venv after installing dependencies from public PyPI
   (or download the exact wheel and install with --no-deps).
3. Prefer PyPI Trusted Publishing (OIDC) via a separate manually approved
   GitHub Actions publishing workflow/environment, restricted to the
   intended repository, workflow and release ref. Configure only after
   repository identity and CI are confirmed.
4. Release the exact reviewed distributions, tag 0.5.0b1, and verify their
   metadata/checksums and independent install.
5. Announce beta status honestly. No guarantees of anonymization or regulatory
   compliance and no unsupported performance claims.

References:
- https://packaging.python.org/en/latest/guides/using-testpypi/
- https://docs.pypi.org/trusted-publishers/
- https://github.com/pypa/pip-audit
