"""Read-only evidence verifier. Rebuilds synthetic SQLite references from frozen code."""
from __future__ import annotations
from pathlib import Path
import argparse
import csv
import hashlib
import io
import json
import math
import sys
from functools import lru_cache
from datetime import datetime

ROOT=Path(__file__).resolve().parent
sys.dont_write_bytecode=True
sys.path.insert(0,str(ROOT/'benchmark'/'P3'))
from p1_fixture import fixture,analytics,digest,QUERIES,TABLES,DOMAINS
from pipeline import plan_batches
from db_integrity import CH_SETTINGS

PROFILES={'smoke':(120,(17,)),'full':(1000,(17,73,101)),'scale':(10000,(17,))}
ENGINES={'postgres':('3.3.10','17.12','sha256:f9cf3e1f0066f0eb0c48707d864f0ac5941e9ff454a072077d97a4d278d07d73'),
         'clickhouse':('0.15.1','25.8.33.6','sha256:0152dd511befe6a2c2ef53e930726179669b08116da78500b37c51c96ff5ee77')}
P1_CHECKS={'exact_row_parity','cross_table_tokens','email_suppressed','null_preserved','input_unchanged','no_observed_collisions','records_pandas_parity','incremental_join','order_independent','negative_controls'}
P2_CHECKS={'native_export_matches_records','sqlite_oracle','source_unchanged','source_writer_isolation','explicit_write_opt_in','no_overwrite','all_audit_counts_match'}
P3_CHECKS={'replay_rejected','previous_batches_unchanged','exact_native_records_parity','sqlite_oracle'}
P1_TIMES={'baseline_sql_including_load','protected_sql_including_load','mixed_adapter_transform','records_transform'}

def must(value,msg):
    if not value: raise ValueError(msg)

def keys(obj,expected,label):
    must(type(obj) is dict and set(obj)==set(expected),label+' keys')

def exact(a,b,label):
    # Compare serialized JSON, not loose numeric equality (True != 1).
    must(json.dumps(a,sort_keys=True,separators=(',',':'))==json.dumps(b,sort_keys=True,separators=(',',':')),label)

def checks(obj,expected):
    keys(obj,expected,'invariants')
    must(all(x is True for x in obj.values()),'invariant failure')

def times(obj,expected):
    keys(obj,expected,'timings')
    must(all(type(x) in (int,float) and math.isfinite(x) and x>=0 for x in obj.values()),'invalid timings')

def rows(data):return {t:len(data[t]) for t in TABLES}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def compare_queries(values,reference,native):
    must(type(values) is list and len(values)==len(QUERIES),'query count')
    must([q['query'] for q in values]==list(QUERIES),'query order/coverage')
    for q in values:
        keys(q,{'query','baseline','protected','equal'}|({'sqlite_reference'} if native else set()),'query')
        must(q['equal'] is True,'query flag')
        exact(q['baseline'],reference[q['query']],'baseline vs regenerated SQLite')
        exact(q['protected'],reference[q['query']],'protected vs regenerated SQLite')
        if native:exact(q['sqlite_reference'],reference[q['query']],'recorded SQLite vs regenerated')

@lru_cache(maxsize=5)
def references(n,seed):
    raw=fixture(n,seed)
    reference=analytics(raw)
    samples=[dict(order_id=f'DEMO-NEW{i}',customer_id=c['customer_id'],month='2026-12',amount_cents=12345)
             for i,c in enumerate(raw['customers'][:20])]
    extended=analytics({**raw,'orders':raw['orders']+samples})
    unique={domain:len({row[field] for t in TABLES for row in raw[t]
            for field in DOMAINS if DOMAINS[field]==domain and field in row and row[field] is not None})
            for domain in DOMAINS.values()}
    batches,late=plan_batches(raw)
    cum={t:[] for t in TABLES}
    snapshots=[]
    for b,late_count in zip(batches,late,strict=True):
      for t in TABLES:cum[t].extend(b[t])
      snapshots.append((rows(b),rows(cum),late_count,analytics(cum)))
    exact(snapshots[-1][-1],reference,'final snapshot vs full fixture')
    return rows(raw),digest(raw),unique,reference,extended,snapshots

def design():
    for p in PROFILES:yield 'P1','sqlite',p
    for stage in ('P2','P3'):
      for engine in ENGINES:
        for p in PROFILES:
          if stage=='P2' and p=='scale':continue
          yield stage,engine,p

def verify():
    paths={f"{s}-"+(e+'-' if s!='P1' else '')+p+'.json':(s,e,p) for s,e,p in design()}
    must(set(x.name for x in (ROOT/'reports').iterdir())==set(paths),'13 report files')
    exact(sha(ROOT/'benchmark/P1/integrity.py'),sha(ROOT/'benchmark/P2/p1_fixture.py'),'fixture source P1/P2')
    exact(sha(ROOT/'benchmark/P2/p1_fixture.py'),sha(ROOT/'benchmark/P3/p1_fixture.py'),'fixture source P2/P3')
    exact(sha(ROOT/'benchmark/P2/db_integrity.py'),sha(ROOT/'benchmark/P3/db_integrity.py'),'P2/P3 runner')
    runs=[];steps=[];query_checks=[]
    for name,(stage,e,p) in paths.items():
        d=json.loads((ROOT/'reports'/name).read_bytes())
        keys(d,{'status','profile','synthetic_only','created_utc','versions','runs'}|
             ({'engine','clickhouse_query_settings'} if stage!='P1' else set())|
             ({'stage'} if stage=='P3' else set()),name)
        must(d['status']=='PASS' and d['synthetic_only'] is True and d['profile']==p,name)
        stamp=datetime.fromisoformat(d['created_utc'])
        must(stamp.tzinfo is not None and stamp.date().isoformat()=='2026-12-23',name+' timestamp')
        v={'privyrex':'0.5.0b3','python':'3.12.10','os':'Windows'}
        if stage=='P1':v|={'sqlite':'3.49.1','pandas':'2.3.3','machine':'AMD64'}
        else:
            v['driver']=ENGINES[e][0]
            exact(d['engine'],e,'engine')
            exact(d['clickhouse_query_settings'],CH_SETTINGS if e=='clickhouse' else None,'query settings')
            if stage=='P3':exact(d['stage'],'P3','stage')
        exact(d['versions'],v,'environment '+name)
        n,seeds=PROFILES[p]
        exact([r['seed'] for r in d['runs']],list(seeds),'seed matrix')
        for r in d['runs']:
            seed=r['seed']; rr,h,unique,ref,ext,snaps=references(n,seed)
            exact(r['rows'],rr,'fixture rows')
            exact(r['fixture_sha256'],h,'fixture digest')
            out={'stage':stage,'engine':e,'profile':p,'seed':seed,**rr,'initial_fixture_rows':sum(rr.values()),
                 'fixture_sha256':h,'report':name,'created_utc':d['created_utc'],'server_version':'','image_id':'',
                 'sql_comparisons':0,'late_refunds':'','status':'PASS'}
            common={'seed','rows','fixture_sha256'}
            if stage=='P1':
                keys(r,common|{'audit_rows','observed_unique_identifiers','queries','incremental_queries','checks','negative_controls_matched_rows','seconds'},'P1 run')
                exact(r['audit_rows'],rr,'P1 audit')
                exact(r['observed_unique_identifiers'],unique,'distinct identifiers')
                checks(r['checks'],P1_CHECKS)
                exact(r['negative_controls_matched_rows'],{'same_key_domain_version':20,'different_key':0,'different_domain':0,'different_key_version':0},'negative control')
                times(r['seconds'],P1_TIMES)
                compare_queries(r['queries'],ref,False);compare_queries(r['incremental_queries'],ext,False)
                out['sql_comparisons']=24
                phases=[('initial',r['queries']),('incremental_20_orders',r['incremental_queries'])]
            elif stage=='P2':
                keys(r,common|{'server_version','image_id','audit_rows','queries','checks','seconds'},'P2 run')
                exact(r['audit_rows'],rr,'P2 audit')
                checks(r['checks'],P2_CHECKS);times(r['seconds'],{'native_export_three_tables'})
                compare_queries(r['queries'],ref,True)
                out['sql_comparisons']=12
                phases=[('native_export',r['queries'])]
            else:
                keys(r,common|{'server_version','image_id','steps'},'P3 run')
                exact([s['step'] for s in r['steps']],[1,2,3],'step matrix')
                phases=[]
                for step,(new,cum,late,expected) in zip(r['steps'],snaps,strict=True):
                    keys(step,{'step','new_rows','cumulative_rows','late_refunds','audit_rows','queries','checks','seconds'},'P3 step')
                    exact(step['new_rows'],new,'batch rows')
                    exact(step['cumulative_rows'],cum,'cumulative rows')
                    exact(step['late_refunds'],late,'late refund count')
                    exact(step['audit_rows'],{k:v for k,v in new.items() if v},'batch audit')
                    checks(step['checks'],P3_CHECKS);times(step['seconds'],{'load_export_and_replay'})
                    compare_queries(step['queries'],expected,True)
                    steps.append({'engine':e,'profile':p,'seed':seed,'step':step['step'],
                                  **{'new_'+k:v for k,v in new.items()},**{'cumulative_'+k:v for k,v in cum.items()},
                                  'late_refunds':late,'sql_comparisons':12,'status':'PASS','report':name})
                    phases.append((f"batch_{step['step']}",step['queries']))
                out['sql_comparisons']=36;out['late_refunds']=sum(s[2] for s in snaps)
            if stage!='P1':
                exact((r['server_version'],r['image_id']),ENGINES[e][1:],'native server/image')
                out.update(server_version=r['server_version'],image_id=r['image_id'])
            for phase,qs in phases:
                for q in qs:
                    query_checks.append({'stage':stage,'engine':e,'profile':p,'seed':seed,'phase':phase,
                                         'query':q['query'],'result_rows':len(q['baseline']),'equal':True,'report':name})
            runs.append(out)
        print(name,'PASS',flush=True)
    must(len(runs)==23 and len(steps)==30 and len(query_checks)==576,'matrix totals')
    must(sum(r['initial_fixture_rows'] for r in runs)==672623,'summed initial fixture rows')
    must(sum(r['late_refunds'] for r in runs if r['stage']=='P3')==21948,'delayed refund events')
    return runs,steps,query_checks

def csv_bytes(data):
    f=io.StringIO(newline='')
    w=csv.DictWriter(f,fieldnames=list(data[0]),lineterminator='\n')
    w.writeheader();w.writerows(data)
    return f.getvalue().encode('utf-8')

def check_manifest():
    path=ROOT/'SHA256SUMS.json'
    spec=json.loads(path.read_bytes())
    actual={p.relative_to(ROOT).as_posix():sha(p) for p in ROOT.rglob('*')
            if p.is_file() and p!=path and '__pycache__' not in p.parts and '.venv' not in p.parts}
    exact(actual,spec,'publication file manifest')

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--generate-csv',action='store_true',help='maintainer-only: regenerate derived CSV before creating manifest')
    args=parser.parse_args()
    if not args.generate_csv:check_manifest()
    data=verify()
    for name,content in zip(('runs.csv','pipeline-steps.csv','query-checks.csv'),data,strict=True):
        expected=csv_bytes(content)
        if args.generate_csv:(ROOT/name).write_bytes(expected)
        else:must((ROOT/name).read_bytes()==expected,name+' derived bytes')
    print('PUBLICATION EVIDENCE: PASS | 13 reports | 23 runs | 576 SQL comparisons | 672623 initial fixture rows')

if __name__=='__main__':
    main()
