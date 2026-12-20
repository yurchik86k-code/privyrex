# Security policy

Privyrex is a beta, not an independently audited production security product.

Use synthetic datasets in bug reports and proof-of-concept material. Never
include raw personal data, HMAC keys, connection strings, tokens, internal
hostnames or production logs in a public issue.

## Reporting a suspected vulnerability

Once the project repository is established, use its private vulnerability
reporting feature if enabled (Security tab > Report a vulnerability).
Until a private channel is confirmed, contact the maintainer privately and
do not publish sensitive details. The maintainer must enable and test this
channel before announcing the beta. No response-time SLA is promised.

Include affected version, adapter, synthetic reproduction, expected/actual
behavior and impact. We aim to investigate and coordinate fixes before public
disclosure. Do not test against systems you do not control or have permission
to test.

## Supported versions

During beta, maintenance focuses on the newest beta candidate. Older
development archives are historical and should not be assumed supported.
See [threat model](docs/THREAT_MODEL.md) for the limits of protection and
[release checklist](docs/RELEASE.md) for mandatory validation steps.
