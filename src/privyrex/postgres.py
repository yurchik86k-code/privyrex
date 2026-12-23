"""Opt-in PostgreSQL adapter for trusted local infrastructure (psycopg 3).

No driver import at package import time. All SQL identifiers are quoted by
psycopg, values bound as parameters, and write operations require an explicit
opt-in. No source data or DSN is returned in errors or reports.
"""
from __future__ import annotations

import os
import re
import math
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from types import MappingProxyType

from .discovery import PIIScanner, ScanReport
from .engine import AuditReport, PrivacyEngine
from .errors import DataError, PrivacyError
from .transforms import apply_rule

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,62}\Z")
_ENV = re.compile(r"[A-Z_][A-Z0-9_]{0,127}\Z")
# PostgreSQL built-in scalar type OIDs. No user-defined type coercion.
_TYPES = {16: "boolean", 20: "bigint", 21: "smallint", 23: "integer",
          25: "text", 1043: "varchar", 700: "real", 701: "double precision",
          1082: "date", 1700: "numeric"}
_STRING = {25, 1043}
_INTEGER = {20, 21, 23}
_FLOAT = {700, 701}
_TEXT_METHODS = {"redact", "mask", "hmac_sha256", "date_generalize"}
_BIGINT_MIN, _BIGINT_MAX = -(2**63), 2**63-1


@dataclass(frozen=True, slots=True)
class TableRef:
    schema: str
    table: str

    def __post_init__(self):
        if any(type(x) is not str or not _NAME.fullmatch(x) for x in (self.schema, self.table)):
            raise DataError("Invalid PostgreSQL table reference.")
        if self.schema.lower() in {"information_schema", "pg_catalog"} or self.schema.lower().startswith("pg_"):
            raise DataError("System schemas are not supported.")


@dataclass(frozen=True, slots=True)
class ColumnPlan:
    name: str
    source_type: str
    target_type: str
    method: str
    classification: str


@dataclass(frozen=True, slots=True)
class PostgresPlan:
    policy_id: str
    policy_version: str
    columns: tuple[ColumnPlan, ...]
    key_required: bool

    def to_dict(self):
        return {"policy_id": self.policy_id, "policy_version": self.policy_version,
                "key_required": self.key_required, "schema_only": True,
                "columns": [{"name": c.name, "source_type": c.source_type,
                             "target_type": c.target_type, "method": c.method,
                             "classification": c.classification} for c in self.columns]}


@dataclass(frozen=True, slots=True)
class PostgresDiscovery:
    """Sample only. No COUNT(*) scan and no claim about table population."""
    _sample: ScanReport = field(repr=False)
    sample_limit: int

    def summary(self, *, include_context=False):
        report = self._sample.summary(include_context=include_context)
        report["total_rows"] = None
        report["sampling"] = "unordered_sample"
        report["sample_limit"] = self.sample_limit
        return report

    def generate_policy(self, policy_id="discovery.draft", version="1"):
        return self._sample.generate_policy(policy_id, version)

    def generate_yaml(self, policy_id="discovery.draft", version="1"):
        return self._sample.generate_yaml(policy_id, version)


def _driver():
    try:
        import psycopg
        from psycopg import sql
        return psycopg, sql
    except ImportError:
        raise DataError("Install privyrex[postgres] for PostgreSQL support.") from None


def _check_env(name):
    if type(name) is not str or not _ENV.fullmatch(name):
        raise DataError("Invalid DSN environment variable reference.")


def _check_ref(ref):
    if type(ref) is not TableRef:
        raise DataError("Expected a PostgreSQL TableRef.")


def _check_batch(size):
    if type(size) is not int or not 1 <= size <= 10000:
        raise DataError("Invalid PostgreSQL batch size.")


def _connection(env_name, *, read_only):
    _check_env(env_name)
    dsn = os.environ.get(env_name)
    if not dsn or len(dsn) > 16384:
        raise DataError("PostgreSQL DSN is missing or invalid.")
    driver, _ = _driver()
    # Explicit transaction settings below; disable arbitrary driver row factories.
    return driver.connect(dsn, autocommit=True, connect_timeout=5,
                          application_name="privyrex_read" if read_only else "privyrex_write")


def _start_transaction(conn, *, read_only):
    if read_only:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
    else:
        conn.execute("SET TRANSACTION READ WRITE")
    conn.execute("SET LOCAL lock_timeout = '5s'")
    conn.execute("SET LOCAL statement_timeout = '120s'")
    conn.execute("SET LOCAL idle_in_transaction_session_timeout = '120s'")
    conn.execute("SET LOCAL search_path = pg_catalog")


def _qualified(sql, ref):
    return sql.Identifier(ref.schema, ref.table)


@contextmanager
def _read_session(env_name, ref):
    _check_ref(ref)
    _, sql = _driver()
    with _connection(env_name, read_only=True) as conn:
        with conn.transaction():
            _start_transaction(conn, read_only=True)
            # Only ordinary/partitioned tables in a trusted source schema.
            # Hold ACCESS SHARE against concurrent ALTER/DROP through the read.
            q = _qualified(sql, ref)
            conn.execute(sql.SQL("LOCK TABLE {} IN ACCESS SHARE MODE").format(q))
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT c.relkind FROM pg_catalog.pg_class c "
                    "JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace "
                    "WHERE n.nspname=%s AND c.relname=%s", (ref.schema, ref.table))
                row = cur.fetchone()
                if row is None or row[0] not in ("r", "p"):
                    raise DataError("Source must be an ordinary or partitioned table.")
                cur.execute(sql.SQL("SELECT * FROM {} LIMIT 0").format(q))
                desc = tuple((c.name, c.type_code) for c in cur.description)
            if not desc or len(desc) > 1024:
                raise DataError("Unsupported PostgreSQL schema.")
            yield conn, sql, q, desc


def _build_plan(engine, desc):
    if not isinstance(engine, PrivacyEngine):
        raise DataError("A validated PrivacyEngine is required.")
    policy = engine._policy
    names = [name for name, _ in desc]
    if len(set(names)) != len(names) or set(names) != set(policy.columns):
        raise DataError("Input schema does not exactly match privacy policy.")
    types = dict(desc)
    cols = []
    for name, rule in policy.columns.items():
        oid = types[name]
        if oid not in _TYPES:
            raise DataError("Unsupported PostgreSQL scalar type.")
        m = rule.method
        if ((m == "mask" and oid not in _STRING)
            or (m == "hmac_sha256" and oid not in _STRING | _INTEGER)
            or (m == "generalize_int" and oid not in _INTEGER)
            or (m == "date_generalize" and oid not in _STRING | {1082})):
            raise DataError("PostgreSQL type does not match privacy rule.")
        target = ("text" if m in _TEXT_METHODS else "bigint" if m == "generalize_int"
                  else "text" if oid in _STRING else "double precision" if oid in _FLOAT
                  else _TYPES[oid])
        # PostgreSQL integer generalization is widened; unchanged smallint/int retain width.
        cols.append(ColumnPlan(name, _TYPES[oid], target, m, rule.classification))
    return PostgresPlan(policy.policy_id, policy.version, tuple(cols),
                        any(c.method == "hmac_sha256" for c in cols))


def _transform_value(value, oid, rule, key, version):
    if value is not None:
        if oid in _INTEGER and type(value) is not int:
            raise DataError("Unexpected PostgreSQL scalar value.")
        if oid in _STRING and type(value) is not str:
            raise DataError("Unexpected PostgreSQL scalar value.")
        if oid == 16 and type(value) is not bool:
            raise DataError("Unexpected PostgreSQL scalar value.")
        if oid in _FLOAT:
            if type(value) is not float:
                raise DataError("Unexpected PostgreSQL scalar value.")
            if math.isnan(value):
                value = None
        elif oid == 1700:
            if type(value) is not Decimal or not value.is_finite():
                raise DataError("Invalid PostgreSQL numeric value.")
            if rule.method == "keep":
                return value  # Exact decimal, no float conversion.
            if rule.method == "suppress":
                return None
            if rule.method == "redact":
                return "[REDACTED]"
            raise DataError("PostgreSQL type does not match privacy rule.")
        elif oid == 1082:
            if type(value) is not date:
                raise DataError("Unexpected PostgreSQL date value.")
            if rule.method == "keep":
                return value
            value = value.isoformat()
    out = apply_rule(value, rule, key, version)
    if rule.method == "generalize_int" and out is not None and not _BIGINT_MIN <= out <= _BIGINT_MAX:
        raise DataError("Generalized integer exceeds PostgreSQL bigint.")
    return out


def _transform_batch(engine, desc, rows, key):
    policy = engine._policy
    indices = {name: (i, oid) for i, (name, oid) in enumerate(desc)}
    order = [(indices[name], rule) for name, rule in policy.columns.items()]
    result = []
    for row in rows:
        if len(row) != len(desc):
            raise DataError("Input schema mismatch.")
        result.append(tuple(_transform_value(row[i], oid, rule, key, policy.key_version)
                            for (i, oid), rule in order))
    return result


class PostgresAdapter:
    """Environment-based DSNs; source calls are always read-only.

    The caller must grant least-privilege roles and select a protected destination
    schema. The adapter does not approve policies or enforce external access rules.
    """
    def __init__(self, source_dsn_env: str, *, batch_size: int = 4096):
        _check_env(source_dsn_env)
        _check_batch(batch_size)
        self._source_env = source_dsn_env
        self._batch_size = batch_size

    def dry_run(self, source: TableRef, engine: PrivacyEngine) -> PostgresPlan:
        """Schema-only validation. No row fetch, no key resolution, no write."""
        try:
            with _read_session(self._source_env, source) as (_, _, _, desc):
                return _build_plan(engine, desc)
        except PrivacyError:
            raise
        except Exception:
            raise DataError("PostgreSQL schema validation failed.") from None

    def scan(self, source: TableRef, *, max_rows=1000,
             extra_detectors=None) -> PostgresDiscovery:
        """Restricted sample. Discovery does not establish anonymity."""
        _check_batch(max_rows)
        scanner = PIIScanner(max_rows=max_rows, extra_detectors=extra_detectors)
        try:
            with _read_session(self._source_env, source) as (conn, sql, q, desc):
                with conn.cursor() as cur:
                    cur.execute(sql.SQL("SELECT * FROM {} LIMIT %s").format(q), (max_rows,))
                    rows = cur.fetchmany(max_rows)
                names = [n for n, _ in desc]
                if any(len(row) != len(names) for row in rows):
                    raise DataError("Input schema mismatch.")
                return PostgresDiscovery(scanner._scan(names, rows, len(rows)), max_rows)
        except PrivacyError:
            raise
        except Exception:
            raise DataError("PostgreSQL discovery failed.") from None

    def export_to_table(self, source: TableRef, destination: TableRef,
                        engine: PrivacyEngine, *, destination_dsn_env: str,
                        allow_write: bool = False) -> AuditReport:
        """Create a new protected table and insert bounded batches atomically.

        No APPEND, UPDATE, DROP, TRUNCATE, or CREATE IF NOT EXISTS. The target
        transaction commits only after the source snapshot has closed.
        """
        _check_ref(source)
        _check_ref(destination)
        if allow_write is not True:
            raise DataError("PostgreSQL write requires explicit opt-in.")
        if source.schema == destination.schema:
            raise DataError("Use a separate protected destination schema.")
        _check_env(destination_dsn_env)
        if not isinstance(engine, PrivacyEngine):
            raise DataError("A validated PrivacyEngine is required.")
        try:
            count = 0
            with _connection(destination_dsn_env, read_only=False) as dst:
                with dst.transaction():
                    _start_transaction(dst, read_only=False)
                    with _read_session(self._source_env, source) as (src, sql, q, desc):
                        plan = _build_plan(engine, desc)
                        key = engine._resolve_key()
                        target = _qualified(sql, destination)
                        definitions = sql.SQL(", ").join(
                            sql.SQL("{} {}").format(sql.Identifier(c.name), sql.SQL(c.target_type))
                            for c in plan.columns)
                        dst.execute(sql.SQL("CREATE TABLE {} ({})").format(target, definitions))
                        # Does not replace ACL review: named-role default grants may remain.
                        dst.execute(sql.SQL("REVOKE ALL ON TABLE {} FROM PUBLIC").format(target))
                        cols = sql.SQL(", ").join(sql.Identifier(c.name) for c in plan.columns)
                        args = sql.SQL(", ").join(sql.Placeholder() for _ in plan.columns)
                        insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(target, cols, args)
                        with src.cursor(name="privyrex_batch") as cur, dst.cursor() as sink:
                            cur.execute(sql.SQL("SELECT * FROM {}").format(q))
                            while rows := cur.fetchmany(self._batch_size):
                                protected = _transform_batch(engine, desc, rows, key)
                                sink.executemany(insert, protected)
                                count += len(protected)
                                del protected, rows
                    p = engine._policy
                    report = AuditReport(p.policy_id, p.version, p.key_version, count,
                                         len(p.columns), MappingProxyType(dict(Counter(c.method for c in plan.columns))))
            return report
        except PrivacyError:
            raise
        except Exception:
            raise DataError("PostgreSQL protected export failed; verify target state before retrying.") from None
