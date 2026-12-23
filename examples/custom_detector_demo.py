"""Synthetic Community extension demo. No input data or identifiers are logged."""
import re
from privyrex import Detector, PIIScanner

PATTERN = re.compile(r"PT-[0-9]{6}")
patient_code = Detector(
    "ORG_PATIENT_CODE",
    lambda value: PATTERN.fullmatch(value) is not None,
    ("patient_code", "код_пациента"),
)
rows = [
    {"email": "demo@example.invalid", "field_01": "PT-000001"},
    {"email": None, "field_01": "PT-000002"},
]
report = PIIScanner(extra_detectors=[patient_code]).scan_records(rows)
columns = {c["name"]: c for c in report.summary(include_context=True)["columns"]}
assert columns["email"]["findings"][0]["kind"] == "EMAIL"
assert columns["field_01"]["findings"] == [
    {"kind": "ORG_PATIENT_CODE", "matches": 2, "header_hint": False, "match_rate": 1.0}
]
assert columns["field_01"]["context"]["standard_kinds"] == ["ORG_PATIENT_CODE"]
assert all(c["method"] == "suppress" for c in report.generate_policy()["columns"].values())
print("Custom detector + default email detector: PASS")
print("Conservative policy draft: PASS")
print("PRIVYREX CUSTOM DETECTOR DEMO: PASS")
