"""Deterministic synthetic fixtures; never read external data."""
import random
import hashlib
import json

SCHEMA_VERSION = "synthetic-v1"
COMMON = frozenset({"EMAIL", "PHONE", "PAYMENT_CARD"})

# Labels reflect fixture semantics, not whether a real person exists.
# The payment cards are public test values; phone ranges and domains are fictional.
SPECS = (
    ("email", "EMAIL"), ("contact_phone", "PHONE"),
    ("card_number", "PAYMENT_CARD"), ("rare_contact", "EMAIL"),
    ("full_name", "PERSON_NAME"), ("home_address", "ADDRESS"),
    ("birth_date", "BIRTH_DATE"), ("ip_address", "IP_ADDRESS"),
    ("order_amount", None), ("product_code", None),
    ("email_status", None), ("job_status", None),
    ("reference_code", None), ("event_date", None),
    ("empty_column", None),
)
NAMES = ("Alice Example", "Robert Example", "Mary Sample", "David Sample",
         "Иван Примеров", "Анна Примерова", "Айдана Мысал", "Ерлан Мысал")
ADDRESSES = ("10 Example Street, London", "20 Sample Avenue, New York",
             "ул. Учебная, 10, Алматы", "Мысал көшесі, 20, Астана")
CARDS = ("4111111111111111", "5555555555554444", "378282246310005")


def generate(rows: int, seed: int, schema: str):
    if rows < 1 or schema not in ("named", "opaque"):
        raise ValueError("Invalid fixture settings")
    rng = random.Random(seed)
    columns = [name if schema == "named" else f"field_{i+1:02d}"
               for i, (name, _) in enumerate(SPECS)]
    truth = {c: [kind] if kind else [] for c, (_, kind) in zip(columns, SPECS)}
    records = []
    for i in range(rows):
        number = rng.randrange(100)
        phone = f"+1 202 555 01{number:02d}" if i % 2 else f"+44 7700 900{number:03d}"
        values = [
            f"test{i}@example.com", phone, CARDS[i % len(CARDS)],
            f"rare{i}@example.org" if i == rows-1 or i % 100 == 99 else "not provided",
            NAMES[i % len(NAMES)], ADDRESSES[i % len(ADDRESSES)],
            f"199{(i % 10)}-04-{1+i%28:02d}", f"192.0.2.{1+i%254}",
            str(rng.randrange(1, 100000)), f"SKU-{i:08d}",
            "verified" if i % 2 else "pending", "complete",
            # A non-personal reference with deliberately card-like morphology:
            # this creates a semantic false-positive challenge.
            CARDS[i % len(CARDS)], f"2024-06-{1+i%28:02d}", None,
        ]
        # Preserve the first and last positive examples; test nulls and blanks.
        if 0 < i < rows-1:
            if i % 11 == 0:
                values[0] = None
            if i % 17 == 0:
                values[1] = ""
            if i % 19 == 0:
                values[2] = None
        records.append(dict(zip(columns, values, strict=True)))
    payload = {"fixture": SCHEMA_VERSION, "seed": seed, "schema": schema,
               "records": records, "truth": truth}
    digest = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
    return columns, records, truth, digest


def transformation_fixture(rows, seed, schema):
    columns, records, truth, digest = generate(rows, seed, schema)
    # A separate non-null fixture with a fixed ground-truth policy.
    # Both engines replace exactly these 3 columns with the same marker.
    selected = [columns[i] for i in (0, 1, 2)]
    output = []
    for i, row in enumerate(records):
        clean = {c: (v if v is not None else "") for c, v in row.items()}
        for c in selected:
            if clean[c] == "":
                clean[c] = "synthetic placeholder"
        output.append(clean)
    return columns, output, selected
