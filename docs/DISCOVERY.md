# Discovery design notes

- Whole-cell detection; deterministic prefix sample, 1,000 rows by default, 512 characters per cell. Scan does not mutate inputs. Twelve built-in detectors: KZ_IIN, KZ_BIN, RU_INN, RU_SNILS, PAYMENT_CARD, KZ_IBAN, EMAIL, PHONE, IP_ADDRESS, PERSON_NAME, ADDRESS, BIRTH_DATE.
- Candidate classes can overlap. Header evidence is independent of checksum or format. Counts/rates are not calibrated probabilities or legal classification.
- KZ checksum: Kazakhstan IIN formation rules, order 521 (2023), https://old.adilet.zan.kz/rus/docs/V2300032942 ; BIN formation rules, order 423 (2023), https://adilet.zan.kz/rus/docs/V2300032918 ; shared checksum description https://www.adilet.zan.kz/rus/docs/P070000352_. The IIN detector uses checksum only rather than enforcing historical birth date encodings. BIN includes structural hints, not registration verification.
- RU INN arithmetic: https://www.kholenkov.ru/data-validation/inn/ ; SNILS algorithm: https://www.consultant.ru/document/cons_doc_LAW_124607/68ac3b2d1745f9cc7d4332b63c2818ca5d5d20d0/ . Legacy SNILS below the checksum threshold are not value-matched.
- KZ IBAN: SWIFT IBAN registry (KZ length 20, 3-digit bank code, MOD 97); https://www.swift.com/standards/data-standards/iban-international-bank-account-number . Other countries not implemented.
- Payment card Luhn, ASCII email and phone shape heuristics. No registry, network or telemetry. A match is not proof of identity, validity, assignment or card issuer.
- Threat model extension: reports expose column names, counts and candidate categories; treat them as restricted metadata. Input data exists in process memory. Do not run untrusted custom detectors, which can execute arbitrary code. No samples in report or detector error message; Python debuggers/tracebacks with local-variable capture can still expose data. No guarantee against memory inspection or malicious callers.
- Conservative policy draft suppresses every column, including unknowns; human review needed before using keep or HMAC. No formal anonymization or privacy guarantee. Core's existing scalar and ASCII column constraints remain. No free-text/NER, random sampling, nested detection, automated risk score, or production security review.

## Discovery Core (P1, unreleased)

- Adds ninth built-in candidate type, `IP_ADDRESS`: strict whole-cell IPv4/IPv6 literals via Python's standard library, including IPv4-mapped IPv6. CIDR, scoped IPv6, bracketed host/port, URLs and lists are not matched. A dotted software version can be indistinguishable from an IPv4 address; a match does not establish personal-data status.
- Recognizes explicit network-address headers (for example `ip_address`, `IPAddress`, `client_ip`) without confusing network or explicit email-address phrases with a physical-address hint. Independent physical-address hints elsewhere in a column name remain candidates.
- Recognizes camelCase/acronym header boundaries and normalizes repeated underscores. For built-in EMAIL/PHONE only, specific terminal metadata suffixes (for example `status`, `verified`, `delivery_status`, `count`) no longer count as standalone header evidence. Whole-cell value matches always remain candidates. Custom detector hint behavior is unchanged apart from normalization.
- The report schema and conservative suppress-everything policy stay unchanged. An unknown or metadata-like status column is not certified safe. Semantic detection of names, physical addresses and birth dates is not implemented in P1.


## Semantic Discovery (P2, unreleased)

- Adds whole-cell PERSON_NAME and ADDRESS value evidence, including for opaque column names. PERSON_NAME uses a finite starter lexicon of common Russian, Kazakh and English given names (including selected transliterations), capitalization, Unicode script, name shape and limited surname/patronymic cues. It misses unfamiliar names, lowercase names, initials and unsupported scripts. Business names and ordinary phrases can still collide. It is not NER or identity verification.
- ADDRESS requires a recognizable street designator and a house number in selected English, Russian or Kazakh address forms. It does not geocode or verify addresses; city-only, postcode-only, many international forms, abbreviations and free text are unsupported. A public or business address can match.
- BIRTH_DATE requires a recognized birth-date header (e.g. dob, dateOfBirth, дата рождения, туған күні). Dates in opaque fields or ordinary event columns do not establish DOB evidence. Valid non-future calendar dates in YYYY-MM-DD, YYYY/MM/DD, DD.MM.YYYY, DD-MM-YYYY and slash-separated day-first or month-first formats provide value evidence, without choosing an interpretation of ambiguous slash dates. Native dates and midnight timestamps (including pandas Timestamp) are eligible in this context; time-bearing native datetimes and textual timestamps are not. A matching date does not prove anyone's age or identity.
- Header-only fallback for custom detector configurations remains, including additional semantic aliases. Explicit terminal metadata suffixes no longer establish standalone hints for the three default semantic detectors. Names and address values can still match despite these suffixes. Birth-date detection deliberately requires the header hint. Reports retain the same structure; built-in semantic findings with eligible values report measured match rates (including 0.0), rather than a header-only null rate.
- No new runtime dependencies, network, model downloads or value samples in reports. Candidate labels are heuristic; an unknown column is not certified safe. The generated policy continues to suppress every column pending review.
- The original deterministic synthetic-v1 fixture is used for a P1/P2 column-level A/B regression, not an independent real-world accuracy estimate. Date-only recall is intentionally incomplete in opaque schemas. No comparative claim against Presidio follows from this regression.


## Context-aware Discovery (P3, unreleased)

Context is a second, opt-in view over the existing findings, not a filtering or
release-authorization step. The default `to_dict()` and `summary()` structure
is unchanged. PostgreSQL and ClickHouse discovery results accept
`summary(include_context=True)` and retain unordered-sample metadata. Extended role-specific aliases can add schema candidates:
`patient_id`, `employee_id`, `student_id`, `client_id`, `patient_name`,
`employee_name` and selected RU/KZ equivalents. A personal identifier hint is
schema evidence only; arbitrary identifier values have no validation rule.
No new default value detector or dependency is introduced.

`report.to_dict(include_context=True)` adds a `context` object to each column,
with `standard_kinds`, `conflict_kinds`, `findings` (kind, review_queue and
explainable signals), `multiple_candidates` and `review_required`. The union
of both queues is exactly the original findings; unknown columns also require
review before release. Neither queue implies a security severity level or a
safe/unsafe classification.

For example, a public card-test value in a column named `reference_code` retains
its PAYMENT_CARD finding but is placed in the `context_conflict` queue because
its name suggests a business identifier. A product or company name resembling a
personal name is treated similarly. Narrow normalized terminal phrases are used
rather than arbitrary substrings. An explicit matching kind hint or a recognized
personal-subject token takes precedence over these business-context rules.
Schema-only PERSON_ID hints with explicit metadata suffixes are also flagged
for conflict review. Unknown or opaque headers do not establish business
context. Multiple candidate classes indicate coexistence at the column level,
not necessarily overlap on the same row; none is silently resolved. A false
or misleading column name can place actual PII in the conflict queue, so
both queues **must** be reviewed, not just standard findings.

```python
report = PIIScanner().scan_records([
    {"order_id": "4111111111111111", "patient_id": "SYNTH-A001"},
])
for column in report.to_dict(include_context=True)["columns"]:
    print(column["name"], column["context"])
# Still a suppress-all draft; no release permission is implied.
draft = report.generate_policy()
```

The context view consumes only existing aggregate findings and normalized
column names, not input values. Its signals are deterministic explanations,
not confidence scores. Reports remain sensitive metadata. DOB inference still
requires explicit context; no automatic inference of identity, semantic safety,
cross-table relationships, compliance or re-identification risk is provided.
Raw candidate metrics and review-queue-only metrics must be distinguished:
moving a candidate to conflict review is not removing a false positive, and
the standard queue alone can omit true PII.


## Custom Detector Foundation (P4, unreleased)

Community supports caller-supplied, trusted synchronous Python predicates via
the existing public `Detector` class, with an additive registration mode:

```python
import re
from privyrex import Detector, PIIScanner

pattern = re.compile(r"PT-[0-9]{6}")
patient_code = Detector(
    "ORG_PATIENT_CODE",
    lambda value: pattern.fullmatch(value) is not None,
    ("patient_code", "код_пациента"),
)
report = PIIScanner(extra_detectors=[patient_code]).scan_records([
    {"email": "demo@example.invalid", "field_01": "PT-000001"},
])
print(report.summary(include_context=True))
```

All defaults remain active. Additional detectors also receive eligible
whole-cell values independently of their header aliases; aliases are separate
schema hints, not a filter. A header hint alone may yield a candidate even
without a value match. Kind names follow `[A-Z][A-Z0-9_]{0,63}`; built-in,
schema-only and duplicate kind names are rejected in additive mode. Use a
project-specific prefix such as ORG_. A maximum of 64 value detectors total
(currently 12 built-ins + 52 extras) is accepted. A detector has at most
64 custom aliases (tuple of nonempty strings, up to 128 characters each,
not empty or duplicate after normalization). Empty alias tuples are allowed.
The iterable is consumed only up to the limit plus one and snapshotted.
These are registration bounds, not a total dataset-size restriction.

The legacy explicit `detectors=[...]` mode preserves replacement semantics
and its previous alias contract; passing both collection parameters is
rejected. Existing reports, `summary(include_context=True)` and policy drafts
keep their semantics. `PostgresAdapter.scan` and `ClickHouseAdapter.scan`
also accept `extra_detectors=[...]`; their sampling and read-only contracts
are unchanged and registration is validated before connection.

Callbacks receive trimmed strings that passed existing sampling, type and
character limits (including eligible integers converted to strings).
Ordinary coroutine/generator predicates are rejected at registration; a
callback must return a Python bool, not a coroutine, number or NumPy boolean.
Exceptions and non-bool returns abort discovery instead of being interpreted
as negative detections. Error messages do not include callback exception text
or raw cell values. Traceback local variables, instrumentation and callbacks
themselves can still expose input data. Only pass code you trust; there is no
sandbox, time limit, I/O restriction, guarantee of deterministic behavior or
protection against a malicious or slow callback. Use pure bounded predicates.
No package entry-point discovery, configuration-driven imports, dynamic code
execution from configuration, regex rule engine, marketplace or enterprise
registry is included. No new runtime dependencies.

Custom kinds are normal candidates with the same context-review and
suppress-all draft requirements. A match is not identity verification, and
absence of a match never authorizes releasing the data.
