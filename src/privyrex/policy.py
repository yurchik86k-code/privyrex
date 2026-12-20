from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from collections.abc import Mapping
import json
import re
import yaml
from .errors import PolicyError

_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\Z")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]{0,127}\Z")
_METHODS = {
    "keep": set(), "suppress": set(), "redact": set(),
    "mask": {"keep_first", "keep_last"},
    "hmac_sha256": {"domain"}, "generalize_int": {"width"},
    "date_generalize": {"granularity"},
}

def _fail():
    raise PolicyError("Invalid privacy policy; check the documented schema.")

def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        _fail()
    return value

def _dict(value, required, optional=frozenset()):
    if not isinstance(value, dict) or not required <= value.keys() or value.keys() - required - optional:
        _fail()
    return value

@dataclass(frozen=True, slots=True)
class Rule:
    method: str
    classification: str
    options: Mapping[str, object]

@dataclass(frozen=True, slots=True)
class Policy:
    policy_id: str
    version: str
    key_env: str | None
    key_version: str | None
    columns: Mapping[str, Rule]

    @classmethod
    def from_dict(cls, data: dict) -> Policy:
        data = _dict(data, {"policy_id", "version", "columns"}, {"key"})
        policy_id, version = _id(data["policy_id"]), _id(data["version"])
        cols = data["columns"]
        if not isinstance(cols, dict) or not cols or len(cols) > 1024:
            _fail()
        rules = {}
        for name, item in cols.items():
            _id(name)
            item = _dict(item, {"classification", "method"}, {"keep_first", "keep_last", "domain", "width", "granularity"})
            method, classification = item["method"], item["classification"]
            if not isinstance(method, str) or method not in _METHODS or classification not in ("pii", "quasi", "non_pii"):
                _fail()
            options = {k:v for k,v in item.items() if k not in ("classification", "method")}
            if options.keys() != _METHODS[method]:
                _fail()
            if method == "keep" and classification != "non_pii":
                _fail()
            if method == "mask" and any(type(v) is not int or not 0 <= v <= 64 for v in options.values()):
                _fail()
            if method == "hmac_sha256":
                _id(options["domain"])
            if method == "generalize_int" and (type(options["width"]) is not int or not 1 <= options["width"] <= 10**9):
                _fail()
            if method == "date_generalize" and options["granularity"] not in ("year", "month"):
                _fail()
            rules[name] = Rule(method, classification, MappingProxyType(options))
        key_env = key_version = None
        if "key" in data:
            key = _dict(data["key"], {"env", "version"})
            key_env, key_version = key["env"], _id(key["version"])
            if not isinstance(key_env, str) or not _ENV.fullmatch(key_env):
                _fail()
        if any(r.method == "hmac_sha256" for r in rules.values()) and key_env is None:
            _fail()
        return cls(policy_id, version, key_env, key_version, MappingProxyType(rules))

    @classmethod
    def from_file(cls, path: str | Path) -> Policy:
        try:
            path = Path(path)
            with path.open("rb") as f:
                raw = f.read(262145)
            if len(raw) > 262144:
                _fail()
            content = raw.decode("utf-8-sig")
            if path.suffix.lower() == ".json":
                data = json.loads(content, object_pairs_hook=_unique)
            elif path.suffix.lower() in (".yaml", ".yml"):
                if any(isinstance(t, (yaml.tokens.AnchorToken, yaml.tokens.AliasToken, yaml.tokens.TagToken)) for t in yaml.scan(content)):
                    _fail()
                data = yaml.load(content, Loader=_StrictLoader)
            else:
                _fail()
            return cls.from_dict(data)
        except (OSError, UnicodeError, ValueError, TypeError, yaml.YAMLError, RecursionError, PolicyError):
            raise PolicyError("Unable to load valid privacy policy.") from None

def _unique(pairs):
    result = {}
    for k,v in pairs:
        if not isinstance(k, str) or k in result:
            _fail()
        result[k] = v
    return result

class _StrictLoader(yaml.SafeLoader):
    pass

def _mapping(loader, node):
    return _unique(loader.construct_pairs(node, deep=True))

_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)
