"""Synthetic, local-only benchmark; timing is not a production SLA."""
import argparse
import base64
import os
import secrets
import tempfile
import time
from pathlib import Path
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import polars as pl
import psutil
from privyrex import PrivacyEngine


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--rows',type=int,default=10000)
    parser.add_argument('--batch-size',type=int,default=65536)
    args=parser.parse_args()
    if not 1 <= args.rows <= 10000000 or not 1 <= args.batch_size <= 1000000:
        parser.error('Invalid benchmark size')
    os.environ['PRX_BENCH_KEY']=base64.b64encode(secrets.token_bytes(32)).decode()
    e=PrivacyEngine.from_dict({'policy_id':'benchmark','version':'1','key':{'env':'PRX_BENCH_KEY','version':'1'},'columns':{'id':{'classification':'pii','method':'hmac_sha256','domain':'customer'},'amount':{'classification':'non_pii','method':'keep'}}})
    proc=psutil.Process()
    def measure(name, fn):
        before=proc.memory_info().rss
        start=time.perf_counter(); out=fn(); elapsed=time.perf_counter()-start
        after=proc.memory_info().rss
        print(f'{name}: {args.rows/ max(elapsed,1e-9):,.0f} rows/s | {elapsed:.3f}s | RSS before/after {before/2**20:.1f}/{after/2**20:.1f} MiB')
        return out
    # In-memory comparisons are capped; Parquet input is generated in bounded batches.
    if args.rows<=1000000:
        ids=list(range(args.rows)); amounts=[1]*args.rows
        table=pa.table({'id':ids,'amount':amounts})
        a=measure('Arrow',lambda:e.transform_arrow(table,chunk_size=args.batch_size)).data
        b=measure('Polars',lambda:e.transform_polars(pl.from_arrow(table),chunk_size=args.batch_size)).data
        c=measure('Pandas',lambda:e.transform_pandas(pd.DataFrame({'id':ids,'amount':amounts}))).data
        if a['id'].to_pylist()!=b['id'].to_list() or a['id'].to_pylist()!=c['id'].tolist():
            raise RuntimeError('Cross-engine mismatch')
        print('Cross-engine HMAC: PASS')
        del a,b,c,table,ids,amounts
    with tempfile.TemporaryDirectory() as tmp:
        source,dest=Path(tmp)/'in.parquet',Path(tmp)/'out.parquet'
        schema=pa.schema([('id',pa.int64()),('amount',pa.int64())])
        with pq.ParquetWriter(source,schema) as w:
            for i in range(0,args.rows,args.batch_size):
                n=min(args.batch_size,args.rows-i)
                w.write_table(pa.table({'id':range(i,i+n),'amount':[1]*n},schema=schema))
        audit=measure('Parquet batch',lambda:e.transform_parquet(source,dest,batch_size=args.batch_size))
        with pq.ParquetFile(dest) as r:
            total=sum(sum(b.column(1).to_pylist()) for b in r.iter_batches(batch_size=args.batch_size))
        if audit.rows_processed!=args.rows or total!=args.rows:
            raise RuntimeError('Parquet benchmark validation failed')
        print('Parquet batch: PASS')
    print('PERFORMANCE DEMO: PASS')

if __name__=='__main__': main()
