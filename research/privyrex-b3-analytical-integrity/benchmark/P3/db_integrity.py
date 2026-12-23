"""Run synthetic analytical integrity checks in disposable local Docker labs."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from decimal import Decimal
from importlib.metadata import version
import json
import os
from pathlib import Path
import platform
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
import uuid

from p1_fixture import TABLES, QUERIES, fixture, analytics, digest, engine, require, verify_rows

ROOT = Path(__file__).resolve().parent
PROFILES = {"smoke":(120,(17,)), "full":(1000,(17,73,101))}
IMAGES = {"postgres":"postgres:17-alpine", "clickhouse":"clickhouse/clickhouse-server:25.8"}
SQL_TYPES = {
    "customers": ("text","text","text","text"),
    "orders": ("text","text","text","bigint"),
    "refunds": ("text","text","text","bigint"),
}
CH_TYPES = {
    "customers": ("String","String","String","Nullable(String)"),
    "orders": ("String","Nullable(String)","String","Int64"),
    "refunds": ("String","String","Nullable(String)","Int64"),
}
CH_SETTINGS = {"join_use_nulls":1,"join_default_strictness":"ALL",
               "count_distinct_implementation":"uniqExact","max_threads":2}

def sql_queries(namespace):
    require(re.fullmatch(r"[a-z][a-z0-9_]{0,62}",namespace) is not None,"SQL namespace")
    # Only qualify the known source-table references; keep the refund CTE intact.
    result={}
    for name, query in QUERIES.items():
        if name=="refund_order_customer":
            # Equivalent INNER JOIN predicate, legal across sequential joins.
            query=query.replace("ON r.customer_id=c.customer_id AND o.customer_id=c.customer_id",
                                "ON o.customer_id=c.customer_id WHERE r.customer_id=c.customer_id")
        result[name]=re.sub(r"\b(FROM|JOIN) (customers|orders|refunds)\b",
                            lambda m:f"{m[1]} {namespace}.{m[2]}",query)
    return result

def normalize(rows):
    def scalar(v):
        if isinstance(v,Decimal):
            require(v.is_finite() and v==v.to_integral_value(),"exact integer SQL aggregate")
            return int(v)
        require(v is None or type(v) in (int,str),"SQL aggregate unexpected type")
        return v
    return [[scalar(v) for v in row] for row in rows]

def canonical_rows(rows):
    return sorted(json.dumps(r,sort_keys=True,separators=(",",":")) for r in rows)

def expected_records(raw,key):
    protected={t:engine(t,key).transform_records(rows).data for t,rows in raw.items()}
    verify_rows(raw,protected)
    return protected

def compare(raw, expected, actual, raw_sql, protected_sql):
    # Exact full synthetic rows, irrespective of server read order.
    for t in TABLES:
        require(canonical_rows(expected[t])==canonical_rows(actual[t]),"native export parity "+t)
    reference=analytics(raw)
    require(reference==raw_sql,"native baseline vs independent SQLite")
    require(raw_sql==protected_sql,"native baseline vs protected")
    return [{"query":q,"sqlite_reference":reference[q],"baseline":raw_sql[q],
             "protected":protected_sql[q],"equal":True} for q in QUERIES]

class Docker:
    def __init__(self):
        # Never honor an arbitrary remote endpoint; use only a selected local context.
        require(not os.environ.get("DOCKER_HOST") and not os.environ.get("DOCKER_CONTEXT"),
                "unset DOCKER_HOST and DOCKER_CONTEXT before running this local lab")
        self.context=self.call("context","show",context=False)
        endpoint=self.call("context","inspect",self.context,"--format","{{.Endpoints.docker.Host}}",context=False)
        require(endpoint.startswith("npipe:////./pipe/") or endpoint.startswith("unix:///"),
                "local Docker endpoint required")
        require(self.call("info","--format","{{.OSType}}")=="linux","Linux Docker containers required")
    def call(self,*args,context=True,env=None,timeout=180):
        cmd=["docker"]+(["--context",self.context] if context else [])+list(args)
        try:
            p=subprocess.run(cmd,capture_output=True,text=True,env=env,timeout=timeout)
        except (OSError,subprocess.TimeoutExpired):
            raise RuntimeError("Docker command unavailable or timed out") from None
        if p.returncode:
            raise RuntimeError("Docker command failed: "+args[0])
        return p.stdout.strip()

@contextmanager
def lab(kind):
    import psutil
    minimum=3 if kind=="clickhouse" else 2
    require(psutil.virtual_memory().available>=minimum*1024**3,
            f"need {minimum} GiB available host RAM")
    d=Docker()
    image_id=d.call("image","inspect",IMAGES[kind],"--format","{{.Id}}")
    require(re.fullmatch(r"sha256:[0-9a-f]{64}",image_id) is not None,"local image ID")
    marker="prx_join_"+uuid.uuid4().hex[:12]
    name=marker.replace("_","-")
    password=secrets.token_hex(32)
    env=dict(os.environ)
    common=["run","--pull=never","--detach","--rm","--name",name,
            "--label","privyrex.join="+marker,"--cpus","1"]
    if kind=="postgres":
        env["POSTGRES_PASSWORD"]=password
        port=5432
        args=["--memory","384m","--memory-swap","384m","--pids-limit","128",
              "--tmpfs","/var/lib/postgresql/data:rw,size=192m",
              "--env","POSTGRES_PASSWORD","--env","POSTGRES_DB="+marker]
    else:
        env["CLICKHOUSE_PASSWORD"]=password
        port=8123
        args=["--memory","1280m","--memory-swap","1280m","--pids-limit","512",
              "--ulimit","nofile=262144:262144",
              "--tmpfs","/var/lib/clickhouse:rw,size=512m",
              "--tmpfs","/var/log/clickhouse-server:rw,size=64m",
              "--mount",f"type=bind,source={ROOT/'scripts/clickhouse-lab-config.xml'},target=/etc/clickhouse-server/config.d/privyrex-qa.xml,readonly",
              "--env","CLICKHOUSE_PASSWORD","--env","CLICKHOUSE_USER=prx_lab_admin",
              "--env","CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1","--env","CLICKHOUSE_DB="+marker]
    cid=None
    try:
        print(f"Starting disposable {kind}: {name}",flush=True)
        cid=d.call(*common,*args,"--publish",f"127.0.0.1::{port}",image_id,env=env)
        require(re.fullmatch(r"[0-9a-f]{64}",cid) is not None,"container ID")
        mapped=d.call("port",cid,f"{port}/tcp")
        m=re.fullmatch(r"127\.0\.0\.1:(\d+)",mapped)
        require(m is not None,"loopback-only published port")
        yield {"marker":marker,"port":int(m[1]),"password":password,"image_id":image_id}
    finally:
        # Verify ownership even if startup timed out. Never stop an unrelated container.
        try:
            label=d.call("inspect",name,"--format",'{{index .Config.Labels "privyrex.join"}}')
            require(label==marker,"container ownership label")
            d.call("stop","--time","20",name,timeout=60)
            print("Disposable container stopped.",flush=True)
        except Exception:
            # A vanished --rm container normally needs no cleanup; fail closed if still present.
            names=d.call("ps","-a","--filter","name=^/"+name+"$","--format","{{.Names}}")
            if names:
                print("Cleanup not confirmed; inspect only "+name,file=sys.stderr)
                raise RuntimeError("Disposable cleanup not confirmed") from None

def wait_connection(factory,check):
    for _ in range(60):
        conn=None
        try:
            conn=factory()
            check(conn)
            return conn
        except Exception:
            if conn:
                try: conn.close()
                except Exception: pass
            time.sleep(2)
    raise RuntimeError("Disposable database was not ready")

def pg_case(config, raw, key):
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo
    from privyrex import PostgresAdapter, TableRef, DataError
    dsn=make_conninfo(host="127.0.0.1",port=config["port"],dbname=config["marker"],
                      user="postgres",password=config["password"],sslmode="disable")
    def check(c):
        require(c.execute("SELECT current_database()").fetchone()[0]==config["marker"],"PG marker")
    admin=wait_connection(lambda:psycopg.connect(dsn,autocommit=True,connect_timeout=5),check)
    pw=secrets.token_hex(24)
    with admin:
        server=admin.execute("SHOW server_version").fetchone()[0]
        # Fresh, random container per seed; no existing schemas.
        for ns in ("raw","protected"):
            admin.execute("CREATE SCHEMA "+ns)
        for role in ("prx_reader","prx_writer"):
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(pw)))
        admin.execute("GRANT USAGE ON SCHEMA raw TO prx_reader")
        admin.execute("GRANT USAGE, CREATE ON SCHEMA protected TO prx_writer")
        for t,cols in TABLES.items():
            defs=", ".join(f"{c} {typ}" for c,typ in zip(cols,SQL_TYPES[t],strict=True))
            admin.execute(f"CREATE TABLE raw.{t} ({defs})")
            with admin.cursor() as cursor:
                with cursor.copy(f"COPY raw.{t} ({','.join(cols)}) FROM STDIN") as copy:
                    for row in raw[t]:
                        copy.write_row(tuple(row[c] for c in cols))
        admin.execute("GRANT SELECT ON ALL TABLES IN SCHEMA raw TO prx_reader")
        require(admin.execute("SELECT has_table_privilege('prx_reader','raw.customers','INSERT'),has_table_privilege('prx_writer','raw.customers','SELECT')").fetchone()==(False,False),"PG permissions")
        os.environ["PRX_JOIN_SOURCE"]=make_conninfo(dsn,user="prx_reader",password=pw)
        os.environ["PRX_JOIN_TARGET"]=make_conninfo(dsn,user="prx_writer",password=pw)
        adapter=PostgresAdapter("PRX_JOIN_SOURCE",batch_size=512)
        def query(q):return admin.execute(q).fetchall()
        def collect(ns):
            return {t:[dict(zip(cols,r,strict=True)) for r in query(f"SELECT {','.join(cols)} FROM {ns}.{t}")] for t,cols in TABLES.items()}
        def export(t,allow):
            return adapter.export_to_table(TableRef("raw",t),TableRef("protected",t),engine(t,key),destination_dsn_env="PRX_JOIN_TARGET",allow_write=allow)
        return execute_case(raw,key,server,collect,query,export,DataError,
                            lambda:None)

def ch_case(config,raw,key):
    import clickhouse_connect
    from privyrex import ClickHouseAdapter,ClickHouseTableRef,DataError
    cfg={"host":"127.0.0.1","port":config["port"],"username":"prx_lab_admin","password":config["password"],"secure":False}
    def check(c):
        require(c.query("SELECT count() FROM system.databases WHERE name={db:String}",parameters={"db":config["marker"]}).result_rows[0][0]==1,"CH marker")
    admin=wait_connection(lambda:clickhouse_connect.get_client(**cfg,query_limit=0,connect_timeout=5,send_receive_timeout=120,query_retries=0,autogenerate_session_id=False),check)
    pw=secrets.token_hex(24)
    try:
        server=admin.server_version
        for ns in ("raw","stage","protected"):
            admin.command(f"CREATE DATABASE {ns} ENGINE=Atomic")
        admin.command(f"CREATE USER prx_reader IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS readonly=1,max_threads=2,max_block_size=8192")
        admin.command(f"CREATE USER prx_writer IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS max_threads=2")
        for t in ("databases","tables","columns","settings"):
            for role in ("prx_reader","prx_writer"):
                admin.command(f"GRANT SELECT ON system.{t} TO {role}")
        admin.command("GRANT SELECT ON raw.* TO prx_reader")
        for ns in ("stage","protected"):
            admin.command(f"GRANT CREATE TABLE,DROP TABLE,SELECT,INSERT ON {ns}.* TO prx_writer")
        for t,cols in TABLES.items():
            defs=", ".join(f"{c} {typ}" for c,typ in zip(cols,CH_TYPES[t],strict=True))
            admin.command(f"CREATE TABLE raw.{t} ({defs}) ENGINE=MergeTree ORDER BY tuple()")
            admin.insert(t,[tuple(r[c] for c in cols) for r in raw[t]],database="raw",column_names=list(cols))
        os.environ["PRX_JOIN_SOURCE"]=json.dumps(cfg|{"username":"prx_reader","password":pw})
        os.environ["PRX_JOIN_TARGET"]=json.dumps(cfg|{"username":"prx_writer","password":pw})
        from privyrex.clickhouse import _client,_require_read_only
        from clickhouse_connect.driver.exceptions import DatabaseError
        with _client("PRX_JOIN_SOURCE") as reader:
            _require_read_only(reader)
            try: reader.command("INSERT INTO raw.customers VALUES ('a','A','North',NULL)")
            except DatabaseError: pass
            else: raise RuntimeError("CH reader write was allowed")
        with _client("PRX_JOIN_TARGET") as writer:
            try: writer.query("SELECT * FROM raw.customers")
            except DatabaseError: pass
            else: raise RuntimeError("CH writer raw read was allowed")
        adapter=ClickHouseAdapter("PRX_JOIN_SOURCE",batch_size=512)
        def query(q):return admin.query(q,settings=CH_SETTINGS).result_rows
        def collect(ns):
            return {t:[dict(zip(cols,r,strict=True)) for r in query(f"SELECT {','.join(cols)} FROM {ns}.{t}")] for t,cols in TABLES.items()}
        def export(t,allow):
            return adapter.export_to_table(ClickHouseTableRef("raw",t),ClickHouseTableRef("protected",t),
               engine(t,key),destination_config_env="PRX_JOIN_TARGET",staging_database="stage",allow_write=allow)
        def stage_empty():
            require(query("SELECT count() FROM system.tables WHERE database='stage'")[0][0]==0,"CH stage cleanup")
        return execute_case(raw,key,server,collect,query,export,DataError,stage_empty)
    finally:
        admin.close()

def execute_case(raw,key,server,collect,query,export,error_type,stage_empty):
    expected=expected_records(raw,key)
    initial=collect("raw")
    for t in TABLES: require(canonical_rows(initial[t])==canonical_rows(raw[t]),"native fixture load "+t)
    baseline={q:normalize(query(s)) for q,s in sql_queries("raw").items()}
    def denied(t,allow):
        try: export(t,allow)
        except error_type: return
        raise RuntimeError("Expected adapter denial")
    denied("customers",False)
    stage_empty()
    t0=time.perf_counter()
    audits={t:export(t,True).rows_processed for t in TABLES}
    elapsed=time.perf_counter()-t0
    require(audits=={t:len(rows) for t,rows in raw.items()},"native audit row counts")
    stage_empty()
    denied("customers",True) # no overwrite
    stage_empty()
    actual=collect("protected")
    raw_after=collect("raw")
    for t in TABLES: require(canonical_rows(raw_after[t])==canonical_rows(raw[t]),"source unchanged "+t)
    protected={q:normalize(query(s)) for q,s in sql_queries("protected").items()}
    checks=compare(raw,expected,actual,baseline,protected)
    return {"server_version":str(server),"audit_rows":audits,"queries":checks,
            "checks":{"native_export_matches_records":True,"sqlite_oracle":True,"source_unchanged":True,
                      "source_writer_isolation":True,"explicit_write_opt_in":True,"no_overwrite":True,
                      "all_audit_counts_match":True},
            "seconds":{"native_export_three_tables":elapsed}}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--engine",choices=IMAGES,required=True)
    parser.add_argument("--profile",choices=PROFILES,default="smoke")
    args=parser.parse_args()
    require(version("privyrex")=="0.5.0b3","exact Privyrex version")
    n,seeds=PROFILES[args.profile]
    out=ROOT/"reports"/(args.engine+"-"+args.profile+"-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])/"report.json"
    out.parent.mkdir(parents=True)
    report={"status":"INCOMPLETE","engine":args.engine,"profile":args.profile,"synthetic_only":True,
            "created_utc":datetime.now(timezone.utc).isoformat(),
            "versions":{"privyrex":version("privyrex"),"python":platform.python_version(),
                        "os":platform.system(),"driver":version("psycopg" if args.engine=="postgres" else "clickhouse-connect")},
            "clickhouse_query_settings":CH_SETTINGS if args.engine=="clickhouse" else None,"runs":[]}
    try:
        for seed in seeds:
            raw=fixture(n,seed)
            with lab(args.engine) as config:
                result=(pg_case if args.engine=="postgres" else ch_case)(config,raw,secrets.token_bytes(32))
                result.update(seed=seed,rows={t:len(rows) for t,rows in raw.items()},
                              fixture_sha256=digest(raw),image_id=config["image_id"])
            report["runs"].append(result)
            print(f"Seed {seed}: {len(QUERIES)}/12 native raw/protected/SQLite SQL comparisons: PASS",flush=True)
        report["status"]="PASS"
    finally:
        for k in ("PRX_JOIN_SOURCE","PRX_JOIN_TARGET"):os.environ.pop(k,None)
        out.write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
        print("Report:",out,flush=True)
    print("PRIVYREX NATIVE DATABASE ANALYTICAL INTEGRITY: PASS",flush=True)

if __name__=="__main__":
    try: main()
    except Exception as exc:
        # Driver errors may contain connection details; only controlled invariants are printed.
        msg=str(exc)
        print("P2 FAILED:",type(exc).__name__,msg if type(exc) is RuntimeError else "",file=sys.stderr)
        sys.exit(1)
