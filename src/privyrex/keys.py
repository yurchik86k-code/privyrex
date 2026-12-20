from __future__ import annotations
import base64
import binascii
import os
from typing import Protocol
from .errors import KeyError

class KeyProvider(Protocol):
    def get_key(self, reference: str, version: str) -> bytes: ...

class EnvironmentKeyProvider:
    """Resolve a base64-encoded secret. Rotation is managed by the caller."""
    def get_key(self, reference: str, version: str) -> bytes:
        try:
            encoded = os.environ[reference]
            if len(encoded) > 4096:
                raise ValueError
            key = base64.b64decode(encoded, validate=True)
            if len(key) < 32:
                raise ValueError
            return key
        except (LookupError, ValueError, binascii.Error):
            raise KeyError("Privacy key is missing or invalid.") from None
