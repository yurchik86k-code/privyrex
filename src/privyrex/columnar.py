"""Columnar execution; shared scalar semantics, no row dictionaries or pandas bridge."""
from collections import Counter
from types import MappingProxyType
from .engine import AuditReport, TransformResult
from .errors import DataError, PrivacyError
from .transforms import apply_rule


def arrow_modules():
    try:
        import pyarrow as pa
        import pyarrow.compute as pc
    except ImportError:
        raise DataError('Install privyrex[arrow] for Arrow support.') from None
    return pa, pc


def _output_type(pa, typ, rule):
    t = pa.types
    string = t.is_string(typ) or t.is_large_string(typ) or (hasattr(t, 'is_string_view') and t.is_string_view(typ))
    integer = t.is_integer(typ)
    null = t.is_null(typ)
    if not (string or integer or null or t.is_boolean(typ) or t.is_floating(typ)):
        raise DataError('Unsupported columnar scalar type.')
    m = rule.method
    if (m in ('mask', 'date_generalize') and not (string or null)) or (m == 'hmac_sha256' and not (string or integer or null)) or (m == 'generalize_int' and not (integer or null)):
        raise DataError('Columnar type does not match privacy rule.')
    if m in ('redact', 'mask', 'hmac_sha256', 'date_generalize'):
        return pa.large_string()
    if m == 'generalize_int':
        return pa.uint64() if t.is_unsigned_integer(typ) else pa.int64()
    if hasattr(t, 'is_string_view') and t.is_string_view(typ):
        return pa.large_string()
    return typ


def _audit(engine, rows):
    p = engine._policy
    return AuditReport(p.policy_id, p.version, p.key_version, rows, len(p.columns), MappingProxyType(dict(Counter(r.method for r in p.columns.values()))))


def _column(pa, pc, arr, rule, key, version, out_type):
    if pa.types.is_floating(arr.type):
        # Match pandas semantics: NaN -> null; infinity is rejected even for suppression.
        if pc.any(pc.is_inf(arr)).as_py() is True:
            raise DataError('Unsupported or non-finite scalar value.')
        arr = pc.if_else(pc.is_nan(arr), pa.scalar(None, type=arr.type), arr)
    if rule.method == 'keep':
        return arr if arr.type == out_type else pc.cast(arr, out_type)
    if rule.method == 'suppress':
        return pa.nulls(len(arr), type=out_type)
    if rule.method == 'redact':
        return pc.if_else(pc.is_null(arr), pa.scalar(None, type=out_type), pa.scalar('[REDACTED]', type=out_type))
    # HMAC, masking, and dates use the original canonical implementation.
    # Materialize only one chunk of one column; never construct Python rows.
    return pa.array([apply_rule(v, rule, key, version) for v in arr.to_pylist()], type=out_type)


def transform_arrow(engine, table, *, key, chunk_size=65536):
    pa, pc = arrow_modules()
    if type(chunk_size) is not int or not 1 <= chunk_size <= 1000000:
        raise DataError('Invalid column chunk size.')
    if not isinstance(table, (pa.Table, pa.RecordBatch)):
        raise DataError('Expected Arrow Table or RecordBatch.')
    names = table.schema.names
    p = engine._policy
    if len(set(names)) != len(names) or set(names) != set(p.columns):
        raise DataError('Input schema does not exactly match privacy policy.')
    try:
        columns = []
        for name, rule in p.columns.items():
            source = table.column(names.index(name))
            out_type = _output_type(pa, source.type, rule)
            chunks = source.chunks if isinstance(source, pa.ChunkedArray) else [source]
            result = []
            for arr in chunks:
                for offset in range(0, len(arr), chunk_size):
                    result.append(_column(pa, pc, arr.slice(offset, chunk_size), rule, key, p.key_version, out_type))
            columns.append(pa.chunked_array(result, type=out_type))
        # Rebuild schema: never propagate arbitrary input metadata (may contain PII).
        return TransformResult(pa.Table.from_arrays(columns, names=list(p.columns)), _audit(engine, table.num_rows))
    except PrivacyError:
        raise
    except Exception:
        raise DataError('Columnar transformation failed.') from None


def transform_polars(engine, frame, *, chunk_size=65536):
    try:
        import polars as pl
    except ImportError:
        raise DataError('Install privyrex[polars] for Polars support.') from None
    if not isinstance(frame, pl.DataFrame):
        raise DataError('Expected a Polars DataFrame.')
    try:
        result = transform_arrow(engine, frame.to_arrow(), key=engine._resolve_key(), chunk_size=chunk_size)
        return TransformResult(pl.from_arrow(result.data), result.audit)
    except PrivacyError:
        raise
    except Exception:
        raise DataError('Polars transformation failed.') from None
