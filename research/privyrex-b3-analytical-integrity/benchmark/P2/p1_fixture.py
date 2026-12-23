"""Synthetic JOIN integrity benchmark; no external databases or data."""
from __future__ import annotations
import argparse
import hashlib
import json
import platform
import random
import secrets
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from datetime import datetime, timezone
from importlib.metadata import version

TABLES = {
    "customers": ("customer_id", "segment", "region", "email"),
    "orders": ("order_id", "customer_id", "month", "amount_cents"),
    "refunds": ("refund_id", "order_id", "customer_id", "refund_cents"),
}
DOMAINS = {"customer_id": "customer", "order_id": "order"}
DDL = """
CREATE TABLE customers(customer_id TEXT PRIMARY KEY, segment TEXT NOT NULL, region TEXT NOT NULL, email TEXT);
CREATE TABLE orders(order_id TEXT PRIMARY KEY, customer_id TEXT, month TEXT NOT NULL, amount_cents INTEGER NOT NULL);
CREATE TABLE refunds(refund_id TEXT PRIMARY KEY, order_id TEXT NOT NULL, customer_id TEXT, refund_cents INTEGER NOT NULL);
CREATE INDEX order_customer ON orders(customer_id);
CREATE INDEX refund_order ON refunds(order_id);
"""
QUERIES = {
    "inner_customer_orders": """SELECT COUNT(*), COALESCE(SUM(o.amount_cents),0)
        FROM customers c JOIN orders o ON c.customer_id=o.customer_id""",
    "left_customer_orders": """SELECT COUNT(*), COUNT(o.order_id), COALESCE(SUM(o.amount_cents),0)
        FROM customers c LEFT JOIN orders o ON c.customer_id=o.customer_id""",
    "unmatched_orders": """SELECT COUNT(*), COALESCE(SUM(o.amount_cents),0)
        FROM orders o LEFT JOIN customers c ON o.customer_id=c.customer_id WHERE c.customer_id IS NULL""",
    "null_foreign_keys": "SELECT COUNT(*) FROM orders WHERE customer_id IS NULL",
    "distinct_customer_ids": "SELECT COUNT(DISTINCT customer_id) FROM orders",
    "order_totals": "SELECT COUNT(*), SUM(amount_cents), MIN(amount_cents), MAX(amount_cents) FROM orders",
    "refund_totals": "SELECT COUNT(*), SUM(refund_cents) FROM refunds",
    "revenue_by_region_month": """SELECT c.region,o.month,COUNT(*),SUM(o.amount_cents)
        FROM orders o JOIN customers c ON c.customer_id=o.customer_id
        GROUP BY c.region,o.month ORDER BY c.region,o.month""",
    "refund_order_customer": """SELECT COUNT(*), SUM(r.refund_cents)
        FROM refunds r JOIN orders o ON r.order_id=o.order_id
        JOIN customers c ON r.customer_id=c.customer_id AND o.customer_id=c.customer_id""",
    "net_revenue_by_segment_month": """WITH refund_by_order AS (
        SELECT order_id, SUM(refund_cents) AS amount FROM refunds GROUP BY order_id)
        SELECT c.segment,o.month,COUNT(*),SUM(o.amount_cents),SUM(COALESCE(r.amount,0)),
        SUM(o.amount_cents - COALESCE(r.amount,0))
        FROM orders o JOIN customers c ON c.customer_id=o.customer_id
        LEFT JOIN refund_by_order r ON r.order_id=o.order_id
        GROUP BY c.segment,o.month ORDER BY c.segment,o.month""",
    "order_refund_left": """SELECT COUNT(*),COUNT(r.refund_id),COALESCE(SUM(r.refund_cents),0)
        FROM orders o LEFT JOIN refunds r ON o.order_id=r.order_id""",
    "orphans_in_refunds": """SELECT COUNT(*) FROM refunds r LEFT JOIN orders o ON r.order_id=o.order_id
        WHERE o.order_id IS NULL""",
}

def require(condition, label):
    if not condition:
        raise RuntimeError("Invariant failed: " + label)

def fixture(n, seed):
    if n < 20 or n > 10000:
        raise ValueError("customer count must be 20..10000")
    rng = random.Random(seed)
    ids = [f"DEMO-C{i:06}" for i in range(n)]
    customers = [
        dict(customer_id=x, segment=rng.choice(("A", "B", "C")),
             region=rng.choice(("North", "South", "West")), email=f"person{i}@example.invalid")
        for i, x in enumerate(ids)
    ]
    orders = []
    for i in range(n * 10):
        # Deliberate orphan and NULL keys; leave last 10 customers without orders.
        cid = None if i % 37 == 0 else "DEMO-ORPHAN" if i % 29 == 0 else rng.choice(ids[:-10])
        orders.append(dict(order_id=f"DEMO-O{i:07}", customer_id=cid,
                           month=f"2026-{1+i%12:02}", amount_cents=rng.randrange(100, 100001)))
    refunds = []
    for i, o in enumerate(orders):
        if i % 4 == 0:
            for j in range(2 if i % 8 == 0 else 1):
                refunds.append(dict(refund_id=f"DEMO-R{i:07}-{j}", order_id=o["order_id"],
                                    customer_id=o["customer_id"], refund_cents=o["amount_cents"]//4))
    refunds.append(dict(refund_id="DEMO-R-ORPHAN", order_id="DEMO-O-ORPHAN",
                        customer_id="DEMO-ORPHAN", refund_cents=500))
    # Non-monotonic processing order; fixed seed and bounded batches.
    for rows in (customers, orders, refunds):
        rng.shuffle(rows)
    return {"customers": customers, "orders": orders, "refunds": refunds}

class LocalKey:
    def __init__(self, value):
        self.value = value
    def get_key(self, reference, ver):
        return self.value

def engine(table, key, *, domain_override=None, key_version="1"):
    from privyrex import PrivacyEngine
    rules = {}
    for name in TABLES[table]:
        if name in DOMAINS:
            domain = DOMAINS[name]
            if domain_override and name == "customer_id":
                domain = domain_override
            rules[name] = dict(classification="pii", method="hmac_sha256", domain=domain)
        elif name == "email":
            rules[name] = dict(classification="pii", method="suppress")
        else:
            rules[name] = dict(classification="non_pii", method="keep")
    return PrivacyEngine.from_dict(dict(policy_id="join."+table, version="1",
        key={"env":"PRX_SYNTHETIC_KEY", "version":key_version}, columns=rules), key_provider=LocalKey(key))

def transform(data, key, use_pandas, batch=512):
    import pandas as pd
    protected = {}
    audits = {}
    for name, rows in data.items():
        protected[name] = []
        audits[name] = 0
        for off in range(0, len(rows), batch):
            chunk = rows[off:off+batch]
            # Fresh engine for every batch; separate engines for tables.
            e = engine(name, key)
            if use_pandas and name == "orders":
                frame = pd.DataFrame(chunk, columns=TABLES[name], dtype=object)
                result = e.transform_pandas(frame)
                require(frame.to_dict("records") == chunk, "pandas input unchanged")
                out = result.data.to_dict("records")
            else:
                result = e.transform_records(chunk)
                out = result.data
            require(result.audit.rows_processed == len(chunk), "audit row count")
            protected[name].extend(out)
            audits[name] += result.audit.rows_processed
    return protected, audits

def analytics(data):
    with sqlite3.connect(":memory:") as conn:
        conn.executescript(DDL)
        for table, columns in TABLES.items():
            conn.executemany(f"INSERT INTO {table} VALUES ({','.join('?' for _ in columns)})",
                (tuple(row[c] for c in columns) for row in data[table]))
        return {name:[list(r) for r in conn.execute(sql)] for name,sql in QUERIES.items()}

def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

def verify_rows(raw, protected):
    mappings = {domain:{} for domain in DOMAINS.values()}
    for name, rows in raw.items():
        require(len(rows)==len(protected[name]), "row-count parity")
        for before, after in zip(rows, protected[name], strict=True):
            for field, value in before.items():
                target = after[field]
                if field in DOMAINS:
                    if value is None:
                        require(target is None, "NULL preservation")
                    else:
                        require(type(target) is str and target.startswith("prx1_") and len(target)==69 and target!=value,
                                "identifier pseudonymized")
                        m = mappings[DOMAINS[field]]
                        require(m.setdefault(value,target)==target, "cross-table and batch token equality")
                elif field == "email":
                    require(target is None, "email suppression")
                else:
                    require(type(value) is type(target) and value==target, "non-PII exact parity")
    for m in mappings.values():
        require(len(m)==len(set(m.values())), "no observed collisions")
    return {k:len(v) for k,v in mappings.items()}

def controls(data, protected, key):
    # New orders loaded independently after the dimension; test matched joins.
    chosen = data["customers"][:20]
    samples = [dict(order_id=f"DEMO-NEW{i}", customer_id=c["customer_id"],
                    month="2026-12",amount_cents=12345) for i,c in enumerate(chosen)]
    raw_ids = {c["customer_id"] for c in data["customers"]}
    tokens = {c["customer_id"] for c in protected["customers"]}
    normal = engine("orders",key).transform_records(samples).data
    require(all(x["customer_id"] in raw_ids for x in samples), "valid incremental fixture")
    require(all(x["customer_id"] in tokens for x in normal), "incremental JOIN")
    customer_map = {before["customer_id"]:after["customer_id"] for before,after in
                    zip(data["customers"],protected["customers"],strict=True)}
    require(all(customer_map[a["customer_id"]]==b["customer_id"]
                for a,b in zip(samples,normal,strict=True)), "incremental correct customer mapping")
    extended_raw = {**data, "orders": data["orders"]+samples}
    extended_protected = {**protected, "orders": protected["orders"]+normal}
    before_sql, after_sql = analytics(extended_raw), analytics(extended_protected)
    require(before_sql==after_sql,"incremental SQL parity")
    expected = {r["order_id"]:r["customer_id"] for r in normal}
    reversed_result = engine("orders",key).transform_records(reversed(samples)).data
    require({r["order_id"]:r["customer_id"] for r in reversed_result}==expected,"order independence")
    wrong_key = bytes(x ^ 255 for x in key)
    def joined(e):
        rows=e.transform_records(samples).data
        return sum(x["customer_id"] in tokens for x in rows)
    counts = {"same_key_domain_version":len(samples),
              "different_key":joined(engine("orders",wrong_key)),
              "different_domain":joined(engine("orders",key,domain_override="unrelated")),
              "different_key_version":joined(engine("orders",key,key_version="2"))}
    require(all(counts[x]==0 for x in counts if x!="same_key_domain_version"),"negative JOIN controls")
    return counts, [{"query":k,"baseline":v,"protected":after_sql[k],"equal":True}
                    for k,v in before_sql.items()]

def run(n, seed):
    key = secrets.token_bytes(32)
    raw = fixture(n, seed)
    initial = digest(raw)
    t = time.perf_counter()
    baseline = analytics(raw)
    sql_before = time.perf_counter()-t
    # Fixture must exercise the non-trivial SQL cases.
    require(baseline["unmatched_orders"][0][0]>0,"orphan coverage")
    require(baseline["null_foreign_keys"][0][0]>0,"NULL coverage")
    require(baseline["inner_customer_orders"][0][0]>0,"matched coverage")
    require(baseline["left_customer_orders"][0][0]>baseline["inner_customer_orders"][0][0],"left-only coverage")
    require(baseline["orphans_in_refunds"][0][0]>0,"refund orphan coverage")
    t = time.perf_counter()
    protected, audit = transform(raw,key,True)
    transform_s = time.perf_counter()-t
    unique = verify_rows(raw,protected)
    t = time.perf_counter()
    actual = analytics(protected)
    sql_after = time.perf_counter()-t
    require(baseline==actual,"exact SQL parity")
    t = time.perf_counter()
    records, records_audit = transform(raw,key,False)
    records_s = time.perf_counter()-t
    require(protected==records and audit==records_audit,"adapter equivalence")
    require(initial==digest(raw),"input unchanged")
    negative, incremental = controls(raw,protected,key)
    return {"seed":seed,"rows":{k:len(v) for k,v in raw.items()},
            "fixture_sha256":initial,"audit_rows":audit,"observed_unique_identifiers":unique,
            "queries":[{"query":k,"baseline":v,"protected":actual[k],"equal":True}
                       for k,v in baseline.items()],
            "checks":{"exact_row_parity":True,"cross_table_tokens":True,"email_suppressed":True,
                "null_preserved":True,"input_unchanged":True,"no_observed_collisions":True,
                "records_pandas_parity":True,"incremental_join":True,"order_independent":True,
                "negative_controls":True},
            "incremental_queries":incremental,
            "negative_controls_matched_rows":negative,
            "seconds":{"baseline_sql_including_load":sql_before,"protected_sql_including_load":sql_after,
                "mixed_adapter_transform":transform_s,"records_transform":records_s}}

PROFILES = {"smoke":(120,(17,)), "full":(1000,(17,73,101)), "scale":(10000,(17,))}

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", choices=PROFILES, default="smoke")
    parser.add_argument("--report",type=Path,required=True)
    args=parser.parse_args()
    require(version("privyrex")=="0.5.0b3","exact Privyrex version")
    import psutil
    n,seeds=PROFILES[args.profile]
    report = {"status":"INCOMPLETE","profile":args.profile,"synthetic_only":True,
              "created_utc":datetime.now(timezone.utc).isoformat(),"versions":{
                "privyrex":version("privyrex"),"pandas":version("pandas"),"python":platform.python_version(),
                "sqlite":sqlite3.sqlite_version,"os":platform.system(),"machine":platform.machine()},
              "runs":[]}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    try:
        for seed in seeds:
            require(psutil.virtual_memory().available >= 3*1024**3,"minimum available RAM")
            result=run(n,seed)
            report["runs"].append(result)
            print(f"Seed {seed}: {result['rows']} | {len(QUERIES)} SQL checks: PASS",flush=True)
        report["status"]="PASS"
    finally:
        with args.report.open("x",encoding="utf-8") as f:
            json.dump(report,f,indent=2)
            f.write("\n")
    print("PRIVYREX JOIN & ANALYTICAL INTEGRITY: PASS",flush=True)
    print("Report:",args.report,flush=True)

if __name__=="__main__":
    main()
