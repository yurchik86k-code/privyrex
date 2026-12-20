"""Local Parquet batch pipeline, no overwrite, single key resolution per file."""
import os
import tempfile
from pathlib import Path
from .columnar import arrow_modules, transform_arrow, _audit
from .errors import DataError, PrivacyError


def transform_parquet(engine, source, destination, *, batch_size=65536):
    pa, _ = arrow_modules()
    import pyarrow.parquet as pq
    if type(batch_size) is not int or not 1 <= batch_size <= 1000000:
        raise DataError('Invalid Parquet batch size.')
    temp = None
    published = False
    try:
        src, dst = Path(source), Path(destination)
        if src.resolve() == dst.resolve() or os.path.lexists(dst):
            raise DataError('Destination must be a new file.')
        key = engine._resolve_key()
        rows = 0
        # Use same directory for atomic no-clobber publication by hard link.
        # Parent must already exist and be access-controlled by the caller.
        with pq.ParquetFile(src) as reader:
            empty = pa.Table.from_batches([], schema=reader.schema_arrow)
            schema = transform_arrow(engine, empty, key=key, chunk_size=batch_size).data.schema
            fd, temp = tempfile.mkstemp(prefix='.privyrex-', suffix='.parquet.tmp', dir=dst.parent)
            os.close(fd)
            with pq.ParquetWriter(temp, schema, compression='snappy') as writer:
                for batch in reader.iter_batches(batch_size=batch_size):
                    out = transform_arrow(engine, batch, key=key, chunk_size=batch_size).data
                    writer.write_table(out)
                    rows += out.num_rows
                    del out, batch
        os.link(temp, dst)  # Atomic no overwrite; fail closed if FS lacks hard links.
        published = True
        return _audit(engine, rows)
    except PrivacyError:
        raise
    except Exception:
        raise DataError('Parquet transformation failed.') from None
    finally:
        if temp is not None:
            _cleanup_temp(temp, published=published)


def _cleanup_temp(temp, *, published):
    """Do not leak private paths or misrepresent the publication outcome."""
    try:
        os.unlink(temp)
    except FileNotFoundError:
        return
    except OSError:
        if published:
            raise DataError("Parquet output published, but temporary cleanup failed; verify destination and private staging directory.") from None
        raise DataError("Parquet temporary cleanup failed; inspect the private staging directory.") from None
