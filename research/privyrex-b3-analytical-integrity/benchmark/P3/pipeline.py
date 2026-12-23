"""Synthetic P3: independently published native batches, cumulative SQL views."""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import platform
import re
import secrets
import sys
import time
from datetime import datetime,timezone
from importlib.metadata import version
from uuid import uuid4

from db_integrity import (lab,wait_connection,SQL_TYPES,CH_TYPES,CH_SETTINGS,
    sql_queries,normalize,canonical_rows,expected_records,compare)
from p1_fixture import TABLES,QUERIES,fixture,digest,engine,require,analytics

ROOT=Path(__file__).resolve().parent
PROFILES={"smoke":(120,(17,)), "full":(1000,(17,73,101)), "scale":(10000,(17,))}
STEPS=3

def plan_batches(raw):
    # All customer dimension in step 0. Split orders by synthetic identity.
    ordered=sorted(r["order_id"] for r in raw["orders"])
    order_step={oid:min(2, i*STEPS//len(ordered)) for i,oid in enumerate(ordered)}
    batches=[{t:[] for t in TABLES} for _ in range(STEPS)]
    batches[0]["customers"]=list(raw["customers"])
    for row in raw["orders"]:
        batches[order_step[row["order_id"]]]["orders"].append(row)
    late=[0]*STEPS
    for i,row in enumerate(raw["refunds"]):
        original=order_step.get(row["order_id"],STEPS-1)
        # Delay a deterministic subset exactly one batch; no future-order refund.
        target=min(STEPS-1,original+int(i%3==0))
        if target>original:late[target]+=1
        batches[target]["refunds"].append(row)
    for t in TABLES:
        require(canonical_rows(raw[t])==canonical_rows([r for b in batches for r in b[t]]),"partition exact parity "+t)
    require(all(b["orders"] and b["refunds"] for b in batches),"nonempty fact batches")
    require(late[1]>0 and late[2]>0,"late refund coverage")
    return batches,late

def physical_name(table,step):
    require(table in TABLES and type(step) is int and 0<=step<STEPS,"batch identifier")
    return f"{table}_b{step}"

def view_name(table,step):
    require(table in TABLES and type(step) is int and 0<=step<STEPS,"snapshot identifier")
    return f"{table}_v{step}"

def qualified(ns):
    require(ns in ("raw","protected"),"namespace")
    return ns

def view_sql(ns,t,step,parts):
    qualified(ns)
    cols=",".join(TABLES[t])
    require(parts==list(range(step+1)) or (t=="customers" and parts==[0]),"snapshot batch coverage")
    return (f"CREATE VIEW {ns}.{view_name(t,step)} AS "+
            " UNION ALL ".join(f"SELECT {cols} FROM {ns}.{physical_name(t,b)}" for b in parts))

def snapshot_queries(ns,step):
    qualified(ns)
    return {q:re.sub(rf"\b{ns}\.(customers|orders|refunds)\b",
                     lambda m:ns+"."+view_name(m[1],step),s) for q,s in sql_queries(ns).items()}

def run_pipeline(raw,key,create,export,query,collect,stage_empty,error_type):
    batches,late=plan_batches(raw)
    expected=expected_records(raw,key)
    # Pre-compute exact record oracle per batch without depending on server output.
    expected_by_batch=[{t:engine(t,key).transform_records(rows).data for t,rows in b.items()} for b in batches]
    for t in TABLES:
        require(canonical_rows(expected[t])==canonical_rows([r for b in expected_by_batch for r in b[t]]),"record batch independence "+t)
    active={t:[] for t in TABLES}
    cumulative={t:[] for t in TABLES}
    steps=[]
    for step,batch in enumerate(batches):
        t0=time.perf_counter()
        audits={}
        for t,rows in batch.items():
            if not rows: continue
            name=physical_name(t,step)
            create(t,name,rows)
            audits[t]=export(t,name,True).rows_processed
            require(audits[t]==len(rows),"native audit "+name)
            active[t].append(step)
            cumulative[t].extend(rows)
        # Repeat an already published batch; adapters must reject overwrite.
        try: export("orders",physical_name("orders",step),True)
        except error_type: pass
        else: raise RuntimeError("Replay unexpectedly overwrote a batch")
        stage_empty()
        export_seconds=time.perf_counter()-t0
        for ns in ("raw","protected"):
            for t in TABLES:query(view_sql(ns,t,step,active[t]),ddl=True)
        # Verify every published physical table, including prior steps.
        for t in TABLES:
            for b in active[t]:
                name=physical_name(t,b)
                require(canonical_rows(collect("raw",t,name))==canonical_rows(batches[b][t]),"source batch unchanged "+name)
                require(canonical_rows(collect("protected",t,name))==canonical_rows(expected_by_batch[b][t]),"protected batch unchanged "+name)
        expected_cumulative={t:[r for b in active[t] for r in expected_by_batch[b][t]] for t in TABLES}
        actual={t:collect("protected",t,view_name(t,step)) for t in TABLES}
        baseline={q:normalize(query(s)) for q,s in snapshot_queries("raw",step).items()}
        protected={q:normalize(query(s)) for q,s in snapshot_queries("protected",step).items()}
        checks=compare(cumulative,expected_cumulative,actual,baseline,protected)
        steps.append({"step":step+1,"new_rows":{t:len(v) for t,v in batch.items()},
             "cumulative_rows":{t:len(v) for t,v in cumulative.items()},"late_refunds":late[step],
             "audit_rows":audits,"queries":checks,
             "checks":{"replay_rejected":True,"previous_batches_unchanged":True,
                       "exact_native_records_parity":True,"sqlite_oracle":True},
             "seconds":{"load_export_and_replay":export_seconds}})
        print(f"  Batch {step+1}/3: 12/12 SQL checks PASS; late refunds={late[step]}",flush=True)
    for t in TABLES:require(canonical_rows(cumulative[t])==canonical_rows(raw[t]),"end-to-end source parity "+t)
    return steps

def pg(config,raw,key):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from privyrex import PostgresAdapter,TableRef,DataError
    dsn=make_conninfo(host="127.0.0.1",port=config["port"],dbname=config["marker"],
                     user="postgres",password=config["password"],sslmode="disable")
    def check(c):require(c.execute("SELECT current_database()").fetchone()[0]==config["marker"],"PG marker")
    admin=wait_connection(lambda:psycopg.connect(dsn,autocommit=True,connect_timeout=5),check)
    pw=secrets.token_hex(24)
    with admin:
        server=admin.execute("SHOW server_version").fetchone()[0]
        for ns in ("raw","protected"):admin.execute("CREATE SCHEMA "+ns)
        for role in ("prx_reader","prx_writer"):
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(pw)))
        admin.execute("GRANT USAGE ON SCHEMA raw TO prx_reader")
        admin.execute("GRANT USAGE, CREATE ON SCHEMA protected TO prx_writer")
        os.environ["PRX_JOIN_SOURCE"]=make_conninfo(dsn,user="prx_reader",password=pw)
        os.environ["PRX_JOIN_TARGET"]=make_conninfo(dsn,user="prx_writer",password=pw)
        adapter=PostgresAdapter("PRX_JOIN_SOURCE",batch_size=512)
        def create(t,name,rows):
            cols=TABLES[t]
            defs=", ".join(f"{c} {typ}" for c,typ in zip(cols,SQL_TYPES[t],strict=True))
            admin.execute(f"CREATE TABLE raw.{name} ({defs})")
            with admin.cursor() as cursor:
                with cursor.copy(f"COPY raw.{name} ({','.join(cols)}) FROM STDIN") as copy:
                    for row in rows:copy.write_row(tuple(row[c] for c in cols))
            admin.execute(f"GRANT SELECT ON raw.{name} TO prx_reader")
            require(admin.execute("SELECT has_table_privilege('prx_reader',%s,'INSERT'),has_table_privilege('prx_writer',%s,'SELECT')",(f"raw.{name}",f"raw.{name}")).fetchone()==(False,False),"PG reader/writer isolation")
        def query(q,ddl=False):
            c=admin.execute(q)
            if not ddl:return c.fetchall()
        def collect(ns,t,name):
            cols=TABLES[t]
            return [dict(zip(cols,r,strict=True)) for r in query(f"SELECT {','.join(cols)} FROM {ns}.{name}")]
        def export(t,name,allow):
            return adapter.export_to_table(TableRef("raw",name),TableRef("protected",name),
                   engine(t,key),destination_dsn_env="PRX_JOIN_TARGET",allow_write=allow)
        return str(server),run_pipeline(raw,key,create,export,query,collect,lambda:None,DataError)

def ch(config,raw,key):
    import clickhouse_connect
    from privyrex import ClickHouseAdapter,ClickHouseTableRef,DataError
    cfg={"host":"127.0.0.1","port":config["port"],"username":"prx_lab_admin","password":config["password"],"secure":False}
    def check(c):require(c.query("SELECT count() FROM system.databases WHERE name={db:String}",parameters={"db":config["marker"]}).result_rows[0][0]==1,"CH marker")
    admin=wait_connection(lambda:clickhouse_connect.get_client(**cfg,query_limit=0,connect_timeout=5,send_receive_timeout=120,query_retries=0,autogenerate_session_id=False),check)
    pw=secrets.token_hex(24)
    try:
        server=admin.server_version
        for ns in ("raw","stage","protected"):admin.command(f"CREATE DATABASE {ns} ENGINE=Atomic")
        admin.command(f"CREATE USER prx_reader IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS readonly=1,max_threads=2,max_block_size=8192")
        admin.command(f"CREATE USER prx_writer IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS max_threads=2")
        for t in ("databases","tables","columns","settings"):
            for role in ("prx_reader","prx_writer"):admin.command(f"GRANT SELECT ON system.{t} TO {role}")
        admin.command("GRANT SELECT ON raw.* TO prx_reader")
        for ns in ("stage","protected"):admin.command(f"GRANT CREATE TABLE,DROP TABLE,SELECT,INSERT ON {ns}.* TO prx_writer")
        os.environ["PRX_JOIN_SOURCE"]=json.dumps(cfg|{"username":"prx_reader","password":pw})
        os.environ["PRX_JOIN_TARGET"]=json.dumps(cfg|{"username":"prx_writer","password":pw})
        adapter=ClickHouseAdapter("PRX_JOIN_SOURCE",batch_size=512)
        def create(t,name,rows):
            cols=TABLES[t]
            defs=", ".join(f"{c} {typ}" for c,typ in zip(cols,CH_TYPES[t],strict=True))
            admin.command(f"CREATE TABLE raw.{name} ({defs}) ENGINE=MergeTree ORDER BY tuple()")
            admin.insert(name,[tuple(r[c] for c in cols) for r in rows],database="raw",column_names=list(cols))
        def query(q,ddl=False):
            if ddl:return admin.command(q)
            return admin.query(q,settings=CH_SETTINGS).result_rows
        def collect(ns,t,name):
            cols=TABLES[t]
            return [dict(zip(cols,r,strict=True)) for r in query(f"SELECT {','.join(cols)} FROM {ns}.{name}")]
        def export(t,name,allow):
            return adapter.export_to_table(ClickHouseTableRef("raw",name),ClickHouseTableRef("protected",name),
                   engine(t,key),destination_config_env="PRX_JOIN_TARGET",staging_database="stage",allow_write=allow)
        def stage_empty():require(query("SELECT count() FROM system.tables WHERE database='stage'")[0][0]==0,"CH stage cleanup")
        return str(server),run_pipeline(raw,key,create,export,query,collect,stage_empty,DataError)
    finally:admin.close()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",choices=("postgres","clickhouse"),required=True)
    parser.add_argument("--profile",choices=PROFILES,default="smoke")
    args=parser.parse_args()
    require(version("privyrex")=="0.5.0b3","exact version")
    n,seeds=PROFILES[args.profile]
    out=ROOT/"reports"/(args.engine+"-"+args.profile+"-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:8])/"report.json"
    out.parent.mkdir(parents=True)
    report={"status":"INCOMPLETE","stage":"P3","engine":args.engine,"profile":args.profile,
            "synthetic_only":True,"created_utc":datetime.now(timezone.utc).isoformat(),
            "versions":{"privyrex":version("privyrex"),"python":platform.python_version(),"os":platform.system(),
                        "driver":version("psycopg" if args.engine=="postgres" else "clickhouse-connect")},
            "clickhouse_query_settings":CH_SETTINGS if args.engine=="clickhouse" else None,"runs":[]}
    try:
        for seed in seeds:
            print("Seed",seed,flush=True)
            raw=fixture(n,seed)
            with lab(args.engine) as config:
                server,steps=(pg if args.engine=="postgres" else ch)(config,raw,secrets.token_bytes(32))
                run={"seed":seed,"server_version":server,"image_id":config["image_id"],
                    "rows":{t:len(v) for t,v in raw.items()},"fixture_sha256":digest(raw),"steps":steps}
            report["runs"].append(run)
        report["status"]="PASS"
    finally:
        for k in ("PRX_JOIN_SOURCE","PRX_JOIN_TARGET"):os.environ.pop(k,None)
        out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print("Report:",out,flush=True)
    print("PRIVYREX P3 INCREMENTAL PIPELINE INTEGRITY: PASS",flush=True)

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("P3 FAILED:",type(exc).__name__,str(exc) if type(exc) is RuntimeError else "",file=sys.stderr)
        sys.exit(1)
