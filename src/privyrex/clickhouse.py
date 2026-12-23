"""Experimental, local-first ClickHouse adapter (ClickHouse Connect HTTP).

Only trusted, stable single-node Atomic/MergeTree tables. A read-only role and
separate restricted staging database are mandatory. No direct writes to a final
table, transactional rollback claim, or overwrite. Driver imports are optional.
"""
from __future__ import annotations

import json
import math
import os
import re
import uuid
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, localcontext
from itertools import islice
from types import MappingProxyType

from .discovery import PIIScanner, ScanReport
from .engine import AuditReport, PrivacyEngine
from .errors import DataError, PrivacyError
from .transforms import apply_rule

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]{0,127}\Z")
_INT = re.compile(r"(U?)Int(8|16|32|64)\Z")
_DEC = re.compile(r"Decimal\(([1-9][0-9]?),\s*([0-9]{1,2})\)\Z")
_PRIMITIVES = {"String", "Bool", "Float32", "Float64", "Date", "Date32"}
_TEXT_METHODS = {"redact", "mask", "hmac_sha256", "date_generalize"}
_STAGE_PREFIX = "prx_stage_"


def _identifier(name):
    if type(name) is not str or not _NAME.fullmatch(name):
        raise DataError("Invalid ClickHouse identifier.")
    return "`" + name + "`"


def _database(name):
    _identifier(name)
    if name.lower() in {"system", "information_schema", "information_schema_legacy"}:
        raise DataError("System databases are not supported.")


@dataclass(frozen=True, slots=True)
class ClickHouseTableRef:
    database: str
    table: str

    def __post_init__(self):
        _database(self.database)
        _identifier(self.table)


@dataclass(frozen=True, slots=True)
class ClickHouseColumnPlan:
    name: str
    source_type: str
    target_type: str
    method: str
    classification: str


@dataclass(frozen=True, slots=True)
class ClickHousePlan:
    policy_id: str
    policy_version: str
    columns: tuple[ClickHouseColumnPlan, ...]
    key_required: bool

    def to_dict(self):
        return {"policy_id": self.policy_id, "policy_version": self.policy_version,
                "schema_only": True, "key_required": self.key_required,
                "columns": [{"name": c.name, "source_type": c.source_type,
                             "target_type": c.target_type, "method": c.method,
                             "classification": c.classification} for c in self.columns]}


@dataclass(frozen=True, slots=True)
class ClickHouseDiscovery:
    _sample: ScanReport = field(repr=False)
    sample_limit: int

    def summary(self, *, include_context=False):
        result = self._sample.summary(include_context=include_context)
        result.update(total_rows=None, sampling="unordered_sample", sample_limit=self.sample_limit)
        return result

    def generate_policy(self, policy_id="discovery.draft", version="1"):
        return self._sample.generate_policy(policy_id, version)

    def generate_yaml(self, policy_id="discovery.draft", version="1"):
        return self._sample.generate_yaml(policy_id, version)


def _ref(ref):
    if type(ref) is not ClickHouseTableRef:
        raise DataError("Expected ClickHouseTableRef.")
    return _identifier(ref.database) + "." + _identifier(ref.table)


def _env(name):
    if type(name) is not str or not _ENV.fullmatch(name):
        raise DataError("Invalid ClickHouse configuration environment reference.")


def _batch(size):
    if type(size) is not int or not 1 <= size <= 65536:
        raise DataError("Invalid ClickHouse batch size.")


def _unique(pairs):
    out = {}
    for name, value in pairs:
        if name in out:
            raise ValueError
        out[name] = value
    return out


def _config(env):
    _env(env)
    try:
        raw = os.environ[env]
        if len(raw) > 16384:
            raise ValueError
        c = json.loads(raw, object_pairs_hook=_unique)
        if type(c) is not dict or set(c) != {"host", "port", "username", "password", "secure"}:
            raise ValueError
        if (any(type(c[k]) is not str or not c[k] for k in ("host", "username", "password"))
            or not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", c["host"])
            or type(c["port"]) is not int or not 1 <= c["port"] <= 65535
            or type(c["secure"]) is not bool
            or (not c["secure"] and c["host"] != "127.0.0.1")):
            raise ValueError
        return c
    except (ValueError, TypeError, KeyError):
        raise DataError("Missing or invalid ClickHouse connection configuration.") from None


@contextmanager
def _client(env):
    config = _config(env)
    try:
        import clickhouse_connect
    except ImportError:
        raise DataError("Install privyrex[clickhouse] for ClickHouse support.") from None
    client = clickhouse_connect.get_client(**config, verify=True, query_limit=0,
                                           connect_timeout=5, send_receive_timeout=120,
                                           query_retries=0, autogenerate_session_id=False)
    try:
        yield client
    finally:
        client.close()


def _query(client, sql, parameters=None):
    return [tuple(row) for row in client.query(sql, parameters=parameters).result_rows]


def _require_read_only(client, *, source=True):
    # Do not try to elevate or mutate a source user's settings.
    rows = _query(client, "SELECT getSetting('readonly'), getSetting('result_overflow_mode'), "
                  "getSetting('read_overflow_mode'), getSetting('timeout_overflow_mode')")
    expected = 1 if source else 0
    if len(rows) != 1 or tuple(rows[0]) != (expected, "throw", "throw", "throw"):
        raise DataError("ClickHouse role or overflow settings do not match adapter contract.")


def _atomic(client, db):
    params = {"db": db}
    rows = _query(client, "SELECT engine FROM system.databases WHERE name = {db:String}", params)
    if len(rows) != 1 or rows[0][0] != "Atomic":
        raise DataError("ClickHouse database must use Atomic engine.")


def _table_uuid(client, ref):
    _ref(ref)
    rows = _query(client, "SELECT toString(uuid), engine FROM system.tables "
                  "WHERE database = {db:String} AND name = {table:String}",
                  {"db": ref.database, "table": ref.table})
    if not rows:
        return None
    if len(rows) != 1:
        raise DataError("Ambiguous ClickHouse table metadata.")
    identity, engine = rows[0]
    try:
        valid_uuid = type(identity) is str and str(uuid.UUID(identity)) == identity.lower() and uuid.UUID(identity).int != 0
    except (ValueError, AttributeError):
        valid_uuid = False
    if engine != "MergeTree" or not valid_uuid:
        raise DataError("Only ordinary ClickHouse MergeTree tables with UUID are supported.")
    return identity


def _type(type_name):
    """Return canonical scalar base and nullable; no nested/alias coercion."""
    if type(type_name) is not str:
        raise DataError("Unsupported ClickHouse scalar type.")
    nullable = type_name.startswith("Nullable(") and type_name.endswith(")")
    base = type_name[9:-1] if nullable else type_name
    if base in _PRIMITIVES or _INT.fullmatch(base):
        return base, nullable
    decimal = _DEC.fullmatch(base)
    if decimal:
        p, s = map(int, decimal.groups())
        # Exact fixed-point types up to Decimal128. Decimal256 is excluded.
        if 1 <= p <= 38 and 0 <= s <= p:
            return f"Decimal({p}, {s})", nullable
    raise DataError("Unsupported ClickHouse scalar type.")


def _canonical(type_name):
    base, nullable = _type(type_name)
    return f"Nullable({base})" if nullable else base


def _schema(client, ref):
    _atomic(client, ref.database)
    identity = _table_uuid(client, ref)
    if identity is None:
        raise DataError("ClickHouse source table does not exist.")
    rows = _query(client, "SELECT name, type, default_kind FROM system.columns "
                  "WHERE database = {db:String} AND table = {table:String} ORDER BY position",
                  {"db": ref.database, "table": ref.table})
    if not rows or len(rows) > 1024:
        raise DataError("Unsupported ClickHouse schema.")
    desc = []
    for name, type_name, default_kind in rows:
        _identifier(name)
        if default_kind:
            raise DataError("Computed/default ClickHouse columns are not supported.")
        desc.append((name, _canonical(type_name)))
    if len({n for n, _ in desc}) != len(desc):
        raise DataError("Duplicate ClickHouse column names.")
    return identity, tuple(desc)


def _plan(engine, desc):
    if not isinstance(engine, PrivacyEngine):
        raise DataError("A validated PrivacyEngine is required.")
    p = engine._policy
    types = dict(desc)
    if len(types) != len(desc) or set(types) != set(p.columns):
        raise DataError("Input schema does not exactly match privacy policy.")
    cols = []
    for name, rule in p.columns.items():
        _identifier(name)
        source = _canonical(types[name])
        base, _ = _type(source)
        m = rule.method
        integer = _INT.fullmatch(base)
        if ((m == "mask" and base != "String") or
            (m == "hmac_sha256" and base != "String" and not integer) or
            (m == "generalize_int" and not integer) or
            (m == "date_generalize" and base not in ("String", "Date", "Date32"))):
            raise DataError("ClickHouse type does not match privacy rule.")
        target = ("String" if m in _TEXT_METHODS else
                  ("UInt64" if integer.group(1) else "Int64") if m == "generalize_int" else base)
        # Uniform nullable sink supports null preservation, NaN normalization and suppression.
        cols.append(ClickHouseColumnPlan(name, source, f"Nullable({target})", m, rule.classification))
    return ClickHousePlan(p.policy_id, p.version, tuple(cols), any(c.method == "hmac_sha256" for c in cols))


def _int_range(base):
    spec = _INT.fullmatch(base)
    bits = int(spec.group(2))
    return (0, 2**bits-1) if spec.group(1) else (-(2**(bits-1)), 2**(bits-1)-1)


def _scalar(value, type_name):
    base, nullable = _type(type_name)
    if value is None:
        if not nullable:
            raise DataError("Unexpected NULL in non-nullable ClickHouse column.")
        return None
    if base == "String":
        # Request bytes from the driver and decode strictly; no lossy replacement.
        if type(value) is bytes:
            try:
                return value.decode("utf-8", "strict")
            except UnicodeError:
                raise DataError("Invalid UTF-8 ClickHouse String.") from None
        # A decoder returning str could already have replaced invalid bytes.
        # Refuse unexpected formats instead of silently changing identifiers.
    elif _INT.fullmatch(base):
        lo, hi = _int_range(base)
        if type(value) is int and lo <= value <= hi:
            return value
    elif base == "Bool":
        if type(value) is bool:
            return value
    elif base in ("Float32", "Float64"):
        if type(value) is float:
            if math.isnan(value):
                return None
            if math.isfinite(value):
                return value
    elif base in ("Date", "Date32"):
        if type(value) is date:
            return value
    elif _DEC.fullmatch(base):
        if type(value) is Decimal and value.is_finite():
            precision, scale = map(int, _DEC.fullmatch(base).groups())
            # Reject unrepresentable values instead of letting an insert round.
            parts = value.as_tuple()
            digits = parts.digits
            exponent = parts.exponent
            if value.is_zero():
                return value
            while digits and digits[-1] == 0:
                digits = digits[:-1]
                exponent += 1
            if exponent >= -scale and len(digits) + exponent <= precision - scale:
                return value
    raise DataError("Unexpected or non-finite ClickHouse scalar value.")


def _transform(value, source_type, rule, key, version):
    value = _scalar(value, source_type)
    if value is not None:
        if type(value) is Decimal:
            if rule.method == "keep":
                return value
            if rule.method == "suppress":
                return None
            if rule.method == "redact":
                return "[REDACTED]"
            raise DataError("ClickHouse type does not match privacy rule.")
        if type(value) is date:
            if rule.method == "keep":
                return value
            value = value.isoformat()
    out = apply_rule(value, rule, key, version)
    if out is not None and rule.method == "generalize_int":
        base, _ = _type(source_type)
        lo, hi = _int_range("UInt64" if base.startswith("U") else "Int64")
        if not lo <= out <= hi:
            raise DataError("Generalized integer exceeds ClickHouse target width.")
    return out


def _rows(engine, desc, rows, key):
    positions = {n: (i, t) for i, (n, t) in enumerate(desc)}
    ordered = [(positions[n], r) for n, r in engine._policy.columns.items()]
    out = []
    for row in rows:
        if len(row) != len(desc):
            raise DataError("Input schema mismatch.")
        out.append(tuple(_transform(row[i], t, r, key, engine._policy.key_version)
                         for (i, t), r in ordered))
    return out


@contextmanager
def _stream(client, source, desc, limit=None):
    # SELECT * is deliberate: reject unexpected added columns rather than ignore them.
    sql = "SELECT * FROM " + _ref(source)
    if limit is not None:
        _batch(limit)
        sql += f" LIMIT {limit}"
    with localcontext(prec=80):
        stream = client.query_rows_stream(sql, query_formats={"String": "bytes"}, use_none=True)
        with stream as rows:
            # A zero-row Native result can lack both metadata tuples.
            names = tuple(stream.source.column_names)
            types = tuple(stream.source.column_types)
            if names or types:
                if len(names) != len(types):
                    raise DataError("ClickHouse response schema changed.")
                response = tuple(zip(names, (_canonical(t.name) for t in types), strict=True))
                if response != desc:
                    raise DataError("ClickHouse response schema changed.")
                yield rows
                return
            # No metadata is acceptable ONLY for a genuinely empty stream.
            sentinel = object()
            if next(iter(rows), sentinel) is not sentinel:
                raise DataError("ClickHouse returned rows without response schema.")
        # The stream is closed. Independently prove emptiness with a scalar
        # result (at most one source row read, no raw values transferred).
        probe = "SELECT count() FROM (SELECT 1 FROM " + _ref(source) + " LIMIT 1)"
        if _query(client, probe) != [(0,)]:
            raise DataError("ClickHouse empty stream could not be verified.")
        # Both callers still verify the source UUID/schema after this context.
        yield iter(())


class ClickHouseAdapter:
    """Read-only discovery/dry-run and streaming protected export. No row quota."""

    def __init__(self, source_config_env: str, *, batch_size: int = 8192):
        _env(source_config_env)
        _batch(batch_size)
        self._source_env = source_config_env
        self._batch_size = batch_size

    def dry_run(self, source: ClickHouseTableRef, engine: PrivacyEngine) -> ClickHousePlan:
        _ref(source)
        try:
            with _client(self._source_env) as client:
                _require_read_only(client)
                _, desc = _schema(client, source)
                return _plan(engine, desc)
        except PrivacyError:
            raise
        except Exception:
            raise DataError("ClickHouse schema validation failed.") from None

    def scan(self, source: ClickHouseTableRef, *, max_rows=1000,
             extra_detectors=None) -> ClickHouseDiscovery:
        _ref(source)
        _batch(max_rows)
        scanner = PIIScanner(max_rows=max_rows, extra_detectors=extra_detectors)
        try:
            with _client(self._source_env) as client:
                _require_read_only(client)
                identity, desc = _schema(client, source)
                sample = []
                with _stream(client, source, desc, limit=max_rows) as rows:
                    for row in rows:
                        if len(row) != len(desc) or len(sample) >= max_rows:
                            raise DataError("ClickHouse sample contract failed.")
                        sample.append(tuple(_scalar(v, t) for v, (_, t) in zip(row, desc, strict=True)))
                if _schema(client, source) != (identity, desc):
                    raise DataError("ClickHouse source schema changed.")
                report = scanner._scan([n for n, _ in desc], sample, len(sample))
                return ClickHouseDiscovery(report, max_rows)
        except PrivacyError:
            raise
        except Exception:
            raise DataError("ClickHouse discovery failed.") from None

    def export_to_table(self, source: ClickHouseTableRef, destination: ClickHouseTableRef,
                        engine: PrivacyEngine, *, destination_config_env: str,
                        staging_database: str, allow_write: bool = False) -> AuditReport:
        """Stage transformed rows, validate count, then RENAME to absent target.

        Staging is private and pre-created by the caller. No source alteration,
        no append to an existing target and no automatic retry after a write.
        """
        _ref(source)
        target = _ref(destination)
        _database(staging_database)
        _env(destination_config_env)
        if allow_write is not True:
            raise DataError("ClickHouse write requires explicit opt-in.")
        if len({source.database, destination.database, staging_database}) != 3:
            raise DataError("Use separate source, staging and destination databases.")
        if destination.table.startswith(_STAGE_PREFIX):
            raise DataError("Reserved ClickHouse stage table name.")
        if not isinstance(engine, PrivacyEngine):
            raise DataError("A validated PrivacyEngine is required.")
        stage = ClickHouseTableRef(staging_database, _STAGE_PREFIX + uuid.uuid4().hex)
        stage_sql = _ref(stage)
        created = False
        create_attempted = False
        rename_attempted = False
        count = 0
        try:
            with _client(destination_config_env) as dst:
                _require_read_only(dst, source=False)
                _atomic(dst, destination.database)
                _atomic(dst, staging_database)
                # EXISTS covers unsupported table engines as well.
                if str(dst.command("EXISTS TABLE " + target)) != "0":
                    raise DataError("ClickHouse destination already exists.")
                try:
                    with _client(self._source_env) as src:
                        _require_read_only(src)
                        source_id, desc = _schema(src, source)
                        plan = _plan(engine, desc)
                        key = engine._resolve_key()
                        definitions = ", ".join(_identifier(c.name) + " " + c.target_type for c in plan.columns)
                        create_attempted = True
                        dst.command(f"CREATE TABLE {stage_sql} ({definitions}) ENGINE = MergeTree ORDER BY tuple()")
                        created = True
                        with _stream(src, source, desc) as rows:
                            while batch := list(islice(rows, self._batch_size)):
                                transformed = _rows(engine, desc, batch, key)
                                dst.insert(stage.table, transformed, database=stage.database,
                                           column_names=[c.name for c in plan.columns],
                                           column_type_names=[c.target_type for c in plan.columns],
                                           settings={"async_insert": 0})
                                count += len(transformed)
                                del batch, transformed
                        if _schema(src, source) != (source_id, desc):
                            raise DataError("ClickHouse source schema changed.")
                    if _query(dst, f"SELECT count() FROM {stage_sql}") != [(count,)]:
                        raise DataError("ClickHouse staged row count mismatch.")
                    p = engine._policy
                    report = AuditReport(p.policy_id, p.version, p.key_version, count,
                                         len(p.columns), MappingProxyType(dict(Counter(c.method for c in plan.columns))))
                    # Server RENAME refuses a conflicting target, including concurrent creation.
                    rename_attempted = True
                    dst.command(f"RENAME TABLE {stage_sql} TO {target}")
                    return report
                except BaseException:
                    if created and not rename_attempted:
                        try:
                            dst.command(f"DROP TABLE {stage_sql} SYNC")
                            create_attempted = False
                        except Exception:
                            pass
                    raise
        except Exception as exc:
            # Unknown network outcomes must not trigger destructive retry/cleanup.
            if create_attempted or rename_attempted:
                raise DataError(f"ClickHouse export outcome uncertain; inspect private stage {stage.table} and destination before retrying.") from None
            if isinstance(exc, PrivacyError):
                raise
            raise DataError("ClickHouse protected export failed; destination was not published by this call.") from None
