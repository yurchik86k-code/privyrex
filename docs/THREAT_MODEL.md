# Threat model — beta 0.5.0b3

## Trust model

Assets: raw records, source and destination systems, policies, HMAC keys,
protected outputs (still potentially personal data), runtime memory and audit
metadata. Trusted: caller, policy/key provider, local filesystem/directory
owners, source/destination operators and driver code. The library is not a
sandbox for untrusted Python objects, custom detectors or malicious database
servers. Core operates locally; explicitly invoked DB adapters connect only
to configured sources and destinations. No telemetry or hosted processing.

## Controls implemented

- Exact column matching, explicit policy methods, allowlisted rule options;
  keep only with operator-declared non_pii. YAML safe loader, duplicate key
  rejection, tags/aliases blocked and bounded policy file size.
- Canonical typed HMAC-SHA256, key version and domain separation, at least
  32 decoded secret bytes. Key entropy/lifecycle are the operator's responsibility.
- Discovery is bounded and conservative; no raw cell examples in reports.
  Optional context review preserves candidates; conflict queues are not
  safe/non-PII classifications. Draft suppresses every column. Unknown is not
  automatically safe.
- Additive custom detectors cannot replace built-in kind names. Registration
  and per-cell inputs are bounded; a trusted synchronous callable must return
  bool. Callback exceptions abort discovery with generic error messages.
- Arrow output drops schema metadata; Parquet creates a private temporary
  output and publishes without overwriting. Cleanup errors are sanitized and
  indicate whether the output was published.
- PostgreSQL reader uses repeatable-read read-only transaction, strict type
  validation, bound values/quoted identifiers, separate destination transaction.
- ClickHouse requires source readonly=1, throwing overflow modes, validated
  schema/UUID, strict scalar inputs and protected staging/count check.
  Single-table RENAME cannot replace an existing target. Empty stream without
  metadata requires a separate emptiness probe and stable catalog checks.
- Both DB adapters require explicit write opt-in and distinct namespaces.
  ClickHouse requires TLS verified by the driver except for literal loopback.
  PostgreSQL uses caller DSN; enforce sslmode=verify-full for remote use.
- Built-in audit reports are metadata-only. No automatic outbound telemetry.

## Residual risks and operational obligations

- HMAC is pseudonymization, not verified anonymization; linkage, frequency,
  small domains and external datasets can reveal identities. Partial masks
  preserve length and fragments. Review risk and applicable law with experts.
- A misclassified field may pass through unchanged. A credentialed token oracle
  or compromised key permits guessing. Use high-entropy keys, approved domain
  design, narrow access and an external key lifecycle/rotation process.
- Raw inputs and secrets exist in Python and driver memory, query/server logs,
  process environment, backups and possibly swap. Python cannot promise
  zeroization. External drivers and custom callbacks may emit diagnostics.
  Protect logs, environment injection, debug tools, ACLs and network paths.
- Custom predicates can execute arbitrary Python, perform I/O, retain values
  or run indefinitely. Validation does not sandbox them or bound execution
  time. Invoke only reviewed trusted code; avoid raw values in diagnostics.
- Prefix sampling and finite heuristic coverage miss uncommon and late-row
  PII. Context conflicts and no-match findings do not establish safe release.
- Reports disclose technical names/counts. Never use raw personal values as
  identifiers, policy labels, or column names.
- Server roles and ACLs are external enforcement. Destination default grants
  may remain in PostgreSQL; restrict named-role grants. ClickHouse requires
  an exclusive private staging DB and restricted destination; no automatic
  access grant review. Source operators and data pipelines must remain trusted.
- ClickHouse uses one stream, not a distributed snapshot, and checks schema
  before/after. Concurrent writes/DDL/TTL, remote failures or unknown commit
  outcomes can affect correctness. Freeze incompatible changes, inspect
  uncertain states, and never blindly retry or drop.
- Parquet requires a trusted directory and a local hard-link-capable FS.
  Crashes or failed cleanup can leave protected temporary files; inspect paths
  and ACLs. No definitive durability/transaction or shared-filesystem guarantee.
- Row batching is not a hard byte limit. Wide cells, driver blocks or malicious
  data/policy may cause resource exhaustion. Bound resource usage externally.
- No nested values, NER/free-text extraction, Vault/KMS implementation,
  certification, differential privacy, statistical risk scoring, independent
  audit, centrally signed policies or enterprise access platform. No
  legal-compliance guarantee.

## Before handling real personal data

Perform security and data owner review, threat-model review for your deployment,
dependency/vulnerability and supply-chain review, integration and load
testing, HMAC-key lifecycle design, secure credential/TLS setup, logging and
ACL review, risk assessment and documented approval. This beta is intended
for synthetic/approved test data and engineering evaluation.
