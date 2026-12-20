from __future__ import annotations
import hashlib
import hmac
import json
import math
import re
from datetime import date
from .errors import DataError
from .policy import Rule

def scalar(value):
    if value is None or type(value) in (str, int, bool):
        return value
    if type(value) is float and math.isfinite(value):
        return value
    raise DataError("Unsupported or non-finite scalar value.")

def apply_rule(value, rule: Rule, key: bytes | None, key_version: str | None):
    value = scalar(value)
    if value is None:
        return None
    method, opts = rule.method, rule.options
    if method == "keep":
        return value
    if method == "suppress":
        return None
    if method == "redact":
        return "[REDACTED]"
    if method == "mask":
        if type(value) is not str:
            raise DataError("Masking requires a string.")
        first, last = opts["keep_first"], opts["keep_last"]
        if len(value) <= first + last:
            return "*" * len(value)
        return value[:first] + "*" * (len(value)-first-last) + (value[-last:] if last else "")
    if method == "hmac_sha256":
        if type(value) not in (str, int) or key is None:
            raise DataError("HMAC requires a string or integer and a valid key.")
        # Typed, unambiguous encoding. No implicit trimming or normalization.
        try:
            payload = json.dumps(["privyrex:hmac:v1", key_version, opts["domain"], type(value).__name__, value], ensure_ascii=True, separators=(",", ":")).encode("ascii")
        except (ValueError, UnicodeError, OverflowError):
            raise DataError("Unable to encode identifier.") from None
        return "prx1_" + hmac.new(key, payload, hashlib.sha256).hexdigest()
    if method == "generalize_int":
        if type(value) is not int:
            raise DataError("Integer generalization requires an integer.")
        return (value // opts["width"]) * opts["width"]
    if method == "date_generalize":
        if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise DataError("Date generalization requires an ISO date string.")
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            raise DataError("Invalid ISO date.") from None
        return f"{parsed.year:04d}" if opts["granularity"] == "year" else f"{parsed.year:04d}-{parsed.month:02d}"
    raise DataError("Unsupported transformation.")
