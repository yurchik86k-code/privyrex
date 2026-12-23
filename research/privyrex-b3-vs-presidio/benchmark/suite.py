"""Pre-registered synthetic-v2 families. No external inputs or real records."""
import hashlib
import json
import random

FAMILIES = ("english", "multilingual", "sparse", "ambiguous", "mixed", "negative")
SCHEMAS = ("named", "opaque")
SEEDS = (17, 73)
CARDS = ("4111111111111111", "5555555555554444", "378282246310005")
# Intentionally fabricated names, street names and identifiers; example domains,
# reserved documentation IPs, fictional phone ranges and public card test values.
EN_NAMES = ("Alice Alderexample", "John Birchsample", "Sarah Cedarfiction", "Michael Demoson",
            "Elizabeth Firtest", "David Gableexample", "Ruth Maplesample", "Zoe Fiction")
MM_NAMES = ("Алексей Учебный", "Наталья Примерова", "Мария Образцова", "Сергей Тестов",
            "Айгерім Мысал", "Аружан Сынақ", "Ерлан Үлгі", "Данияр Мысал", "Élodie Exemple", "李 示例")
EN_ADDR = ("37 Fictional Street, Exampletown", "218 Sample Avenue, Demoville",
           "9 Training Road, Testborough", "45 Placeholder Lane, Examplecity")
MM_ADDR = ("ул. Синтетическая, 28, Алматы", "Үлгі көшесі, 17, Астана",
           "д. 7, ул. Учебная, Астана", "Сынақ даңғылы, 9, Алматы",
           "15 rue Exemple, Ville Test", "示例路 12 号")

# Labels reflect semantic purpose, not whether a real individual exists.
# Mixed has multiple true types, intentionally incompatible with single-label selection.
SPECS = {
    "english": (("contact_email", ("EMAIL",)), ("mobile", ("PHONE",)),
                ("customer_name", ("PERSON_NAME",)), ("shipping_address", ("ADDRESS",)),
                ("dob", ("BIRTH_DATE",)), ("payment_card", ("PAYMENT_CARD",)),
                ("client_ip", ("IP_ADDRESS",)), ("department", ()), ("total", ()),
                ("invoice_no", ()), ("dispatch_date", ()), ("empty", ())),
    "multilingual": (("имя_клиента", ("PERSON_NAME",)), ("мекенжай", ("ADDRESS",)),
                     ("электронная_почта", ("EMAIL",)), ("телефон", ("PHONE",)),
                     ("дата_рождения", ("BIRTH_DATE",)), ("session_ip", ("IP_ADDRESS",)),
                     ("отдел", ()), ("дата_события", ()), ("organization", ()),
                     ("категория", ())),
    "sparse": (("backup_contact", ("EMAIL",)), ("callback", ("PHONE",)),
               ("payment_ref", ("PAYMENT_CARD",)), ("contact_person", ("PERSON_NAME",)),
               ("delivery_location", ("ADDRESS",)), ("previous_ip", ("IP_ADDRESS",)),
               ("email_status", ()), ("phone_count", ()), ("notes_status", ()),
               ("all_null", ())),
    "ambiguous": (("order_id", ("PAYMENT_CARD",)), ("patient_id", ("PERSON_ID",)),
                  ("operator_name", ("PERSON_NAME",)), ("private_email", ("EMAIL",)),
                  ("received_on", ("BIRTH_DATE",)), ("invoice_number", ()),
                  ("product_code", ()), ("company_name", ()), ("build_version", ()),
                  ("event_date", ()), ("phone_verified", ()), ("public_address", ())),
    "mixed": (("contact", ("EMAIL", "PHONE")), ("identity", ("PERSON_NAME", "PERSON_ID")),
              ("connection", ("IP_ADDRESS", "EMAIL")), ("location_or_name", ("ADDRESS", "PERSON_NAME")),
              ("batch_ref", ()), ("category", ()), ("event_date", ())),
    "negative": (("email_status", ()), ("phone_verified", ()), ("birth_date_count", ()),
                 ("reference_code", ()), ("software_version", ()), ("company_name", ()),
                 ("public_address", ()), ("job_state", ()), ("event_date", ()), ("empty", ())),
}


def gen(family, rows, seed, schema):
    if family not in FAMILIES or schema not in SCHEMAS or rows < 20:
        raise ValueError("Invalid suite settings")
    specs = SPECS[family]
    # Separate seeded choices for sparse positions and synthetic values;
    # both header modes consume exactly the same random stream.
    rng = random.Random(seed)
    sparse_positions = [rng.randrange(rows) for _ in specs]
    columns = [c if schema == "named" else f"f_{i+1:02d}"
               for i, (c, _) in enumerate(specs)]
    truth = {c: list(k) for c, (_, k) in zip(columns, specs, strict=True)}
    records = []
    for i in range(rows):
        card = rng.choice(CARDS)
        name = rng.choice(MM_NAMES if family == "multilingual" else EN_NAMES)
        addr = rng.choice(MM_ADDR if family == "multilingual" else EN_ADDR)
        email = f"fixture{seed}.{i}@example.org"
        phone = f"+1 202 555 01{rng.randrange(100):02d}"
        ip = f"2001:db8::{i+1:x}" if i % 2 else f"198.51.100.{i%254+1}"
        dob = f"19{70+i%30:02d}-{1+i%12:02d}-{1+i%28:02d}"
        event = f"2025-03-{1+i%28:02d}"
        status = ("scheduled", "pending", "verified")[i%3]
        ref = f"DEMO-{seed}-{i:06d}"
        personid = f"SYNTH-PER-{seed}-{i:06d}"
        if family == "english":
            values = [email,phone,name,addr,dob,card,ip,"Operations",str(100+i),ref,event,None]
        elif family == "multilingual":
            values = [name,addr,email,phone,dob,ip,"учебный отдел",event,"Мысал ТОО","учебный",]
        elif family == "sparse":
            candidates = [email,phone,card,name,addr,ip]
            values = [v if i == sparse_positions[j] else (None if i%3==0 else "not available")
                      for j,v in enumerate(candidates)]
            values += [status, str(i%4), "done", None]
        elif family == "ambiguous":
            values = [card, personid, name, email, dob, card, card, name,
                      "192.0.2.4", event, status, addr]
        elif family == "mixed":
            values = [email if i%2 else phone, name if i%2 else personid,
                      ip if i%2 else email, addr if i%2 else name, ref,"demo",event]
        else:
            values = [status,status,str(i%3),card,"192.0.2.4",name,addr,"complete",event,None]
        # Missing values only on non-sparse positive fixtures, retain first two examples.
        if family in ("english","multilingual","ambiguous","mixed") and i>1:
            for j,(_, kinds) in enumerate(specs):
                if kinds and (i+j)%23==0:
                    values[j] = None
        records.append(dict(zip(columns, values, strict=True)))
    payload = {"fixture": "synthetic-v2", "family":family,"seed":seed,"schema":schema,
               "records":records,"truth":truth}
    digest = hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,
                            separators=(",",":")).encode()).hexdigest()
    return columns, records, truth, digest


def fixture(family, rows, seed, schema):
    if family == "legacy":
        from datasets import generate
        return generate(rows, seed, schema)
    return gen(family, rows, seed, schema)
