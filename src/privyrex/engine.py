from __future__ import annotations
from collections.abc import Mapping, Iterable
from dataclasses import dataclass
from types import MappingProxyType
from .policy import Policy
from .keys import EnvironmentKeyProvider, KeyProvider
from .errors import DataError, KeyError, PolicyError
from .transforms import apply_rule

@dataclass(frozen=True, slots=True)
class AuditReport:
    policy_id: str
    policy_version: str
    key_version: str | None
    rows_processed: int
    column_count: int
    method_counts: Mapping[str, int]

    def to_dict(self):
        return {"policy_id": self.policy_id, "policy_version": self.policy_version,
                "key_version": self.key_version, "rows_processed": self.rows_processed,
                "column_count": self.column_count, "method_counts": dict(self.method_counts)}

@dataclass(frozen=True, slots=True, repr=False)
class TransformResult:
    data: object
    audit: AuditReport

class PrivacyEngine:
    def __init__(self, policy: Policy, key_provider: KeyProvider | None = None):
        if not isinstance(policy, Policy):
            raise PolicyError("A validated policy is required.")
        # Revalidate even a manually constructed Policy; never trust direct dataclass construction.
        try:
            raw = {"policy_id": policy.policy_id, "version": policy.version,
                   "columns": {name: {**dict(rule.options), "classification": rule.classification,
                                      "method": rule.method}
                               for name, rule in policy.columns.items()}}
            if policy.key_env is not None or policy.key_version is not None:
                raw["key"] = {"env": policy.key_env, "version": policy.key_version}
            self._policy = Policy.from_dict(raw)
        except (AttributeError, TypeError, ValueError, PolicyError):
            raise PolicyError("A validated policy is required.") from None
        self._provider = key_provider if key_provider is not None else EnvironmentKeyProvider()

    @classmethod
    def from_file(cls, path, key_provider=None):
        return cls(Policy.from_file(path), key_provider)

    @classmethod
    def from_yaml(cls, path, key_provider=None):
        return cls.from_file(path, key_provider)

    @classmethod
    def from_dict(cls, data, key_provider=None):
        return cls(Policy.from_dict(data), key_provider)

    def _resolve_key(self):
        policy = self._policy
        if not any(r.method == "hmac_sha256" for r in policy.columns.values()):
            return None
        try:
            key = self._provider.get_key(policy.key_env, policy.key_version)
            if type(key) is not bytes or len(key) < 32:
                raise ValueError
            return key
        except Exception:
            raise KeyError("Privacy key resolution failed.") from None

    def transform_records(self, records: Iterable[Mapping]) -> TransformResult:
        policy = self._policy
        key = self._resolve_key()
        output = []
        methods = {}
        for rule in policy.columns.values():
            methods[rule.method] = methods.get(rule.method, 0) + 1
        for row in records:
            if not isinstance(row, Mapping) or row.keys() != policy.columns.keys():
                raise DataError("Input schema does not exactly match privacy policy.")
            output.append({name: apply_rule(row[name], rule, key, policy.key_version)
                           for name, rule in policy.columns.items()})
        report = AuditReport(policy.policy_id, policy.version, policy.key_version,
                             len(output), len(policy.columns), MappingProxyType(methods))
        return TransformResult(output, report)

    def transform_pandas(self, frame) -> TransformResult:
        try:
            import pandas as pd
        except ImportError:
            raise DataError("Install privyrex[pandas] for DataFrame support.") from None
        if not isinstance(frame, pd.DataFrame):
            raise DataError("Expected a pandas DataFrame.")
        columns = list(frame.columns)
        if any(type(name) is not str for name in columns) or len(set(columns)) != len(columns) or set(columns) != set(self._policy.columns):
            raise DataError("Input schema does not exactly match privacy policy.")
        def rows():
            for values in frame.itertuples(index=False, name=None):
                row = {}
                for name, value in zip(columns, values, strict=True):
                    if value is pd.NA or value is pd.NaT:
                        value = None
                    elif type(value) is float and value != value:
                        value = None
                    # numpy scalar to Python scalar; no array or timestamp coercion
                    elif type(value).__module__.startswith("numpy") and hasattr(value, "item") and getattr(value, "ndim", None) == 0 and getattr(getattr(value, "dtype", None), "kind", None) in ("b", "i", "u", "f", "U"):
                        value = value.item()
                        if type(value) is float and value != value:
                            value = None
                    row[name] = value
                yield row
        result = self.transform_records(rows())
        protected = pd.DataFrame(result.data, columns=list(self._policy.columns), dtype=object)
        return TransformResult(protected, result.audit)

    def transform_arrow(self, table, *, chunk_size=65536):
        from .columnar import transform_arrow
        return transform_arrow(self, table, key=self._resolve_key(), chunk_size=chunk_size)

    def transform_polars(self, frame, *, chunk_size=65536):
        from .columnar import transform_polars
        return transform_polars(self, frame, chunk_size=chunk_size)

    def transform_parquet(self, source, destination, *, batch_size=65536):
        from .parquet import transform_parquet
        return transform_parquet(self, source, destination, batch_size=batch_size)

    def transform(self, data):
        """Return data only. Use explicit adapter methods for audit metadata."""
        if type(data) in (list, tuple):
            return self.transform_records(data).data
        return self.transform_pandas(data).data
