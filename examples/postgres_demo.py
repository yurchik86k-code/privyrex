"""Destructive setup ONLY in the fresh, randomly named, disposable local QA DB."""
import base64
from decimal import Decimal
from datetime import date
import os
import re
import secrets
import sys

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from privyrex import PostgresAdapter, TableRef, PrivacyEngine, DataError
from privyrex.postgres import _read_session


def rule(method, **options):
    return {"classification":"non_pii" if method=="keep" else "pii",
            "method":method, **options}


def expect_failure(fn):
    try:
        fn()
    except DataError:
        return
    raise RuntimeError("Expected fail-closed behavior.")


def main():
    dsn=os.environ["PRX_LAB_DSN"]
    info=conninfo_to_dict(dsn)
    # This lab is intentionally not a general database setup tool.
    if (os.environ.get("PRX_LAB_CONFIRM")!="ephemeral-local-only"
        or info.get("host")!="127.0.0.1"
        or not re.fullmatch(r"privyrex_lab_[0-9a-f]{12}",info.get("dbname",""))):
        raise RuntimeError("Disposable local lab required.")
    pw=secrets.token_hex(24)
    with psycopg.connect(dsn,autocommit=True) as admin:
        if admin.execute("SELECT current_database()").fetchone()[0]!=info["dbname"]:
            raise RuntimeError("Unexpected database.")
        admin.execute("CREATE SCHEMA raw")
        admin.execute("CREATE SCHEMA protected")
        for role in ("privyrex_reader","privyrex_writer"):
            admin.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(sql.Identifier(role),sql.Literal(pw)))
        admin.execute("GRANT USAGE ON SCHEMA raw TO privyrex_reader")
        admin.execute("GRANT USAGE, CREATE ON SCHEMA protected TO privyrex_writer")
        admin.execute("CREATE TABLE raw.customers (id bigint, email text, born date, amount numeric(25,8))")
        admin.execute("INSERT INTO raw.customers VALUES (1,'one@example.invalid','2000-02-29',12345678901234567.12345678),(2,NULL,NULL,0.10000000)")
        admin.execute("CREATE TABLE raw.orders (id bigint, amount numeric(20,2))")
        admin.execute("INSERT INTO raw.orders VALUES (1,2.50),(1,3.50),(2,4.00)")
        admin.execute("CREATE TABLE raw.invalid (x text)")
        admin.execute("INSERT INTO raw.invalid VALUES ('2020-01-01'), ('invalid-synthetic-date')")
        admin.execute("CREATE TABLE raw.empty (id bigint)")
        admin.execute("CREATE TABLE raw.unsupported (x jsonb)")
        admin.execute("GRANT SELECT ON ALL TABLES IN SCHEMA raw TO privyrex_reader")
        assert admin.execute("SELECT has_table_privilege('privyrex_reader','raw.customers','INSERT')").fetchone()==(False,)
        assert admin.execute("SELECT has_table_privilege('privyrex_writer','raw.customers','SELECT')").fetchone()==(False,)
        os.environ["PRX_LAB_SOURCE"]=make_conninfo(dsn,user="privyrex_reader",password=pw)
        os.environ["PRX_LAB_TARGET"]=make_conninfo(dsn,user="privyrex_writer",password=pw)
        os.environ["PRX_LAB_KEY"]=base64.b64encode(secrets.token_bytes(32)).decode("ascii")

        def engine(**columns):
            return PrivacyEngine.from_dict({"policy_id":"pg.lab","version":"1",
                "key":{"env":"PRX_LAB_KEY","version":"1"},"columns":columns})

        adapter=PostgresAdapter("PRX_LAB_SOURCE",batch_size=1)
        source=TableRef("raw","customers")
        target=TableRef("protected","customers")
        customer_policy=engine(id=rule("hmac_sha256",domain="customer"),
            email=rule("suppress"),born=rule("date_generalize",granularity="year"),amount=rule("keep"))

        with _read_session("PRX_LAB_SOURCE",source) as (conn,_,_,_):
            assert conn.execute("SHOW transaction_read_only").fetchone()==("on",)
            assert conn.execute("SHOW transaction_isolation").fetchone()==("repeatable read",)
        print("Source transaction read-only: PASS")
        assert adapter.dry_run(source,customer_policy).key_required
        report=adapter.scan(source,max_rows=2)
        assert report.summary()["sampled_rows"]==2
        assert report.summary()["total_rows"] is None
        assert any(f["kind"]=="EMAIL" and f["matches"]==1
                   for c in report.summary()["columns"] if c["name"]=="email" for f in c["findings"])
        assert all(r["method"]=="suppress" for r in report.generate_policy()["columns"].values())
        print("Dry-run + discovery: PASS")

        def export(src,dst,policy,allow=True):
            return adapter.export_to_table(src,dst,policy,destination_dsn_env="PRX_LAB_TARGET",allow_write=allow)

        expect_failure(lambda:export(source,target,customer_policy,False))
        assert admin.execute("SELECT to_regclass('protected.customers')").fetchone()==(None,)
        assert export(source,target,customer_policy).rows_processed==2
        order_policy=engine(id=rule("hmac_sha256",domain="customer"),amount=rule("keep"))
        assert export(TableRef("raw","orders"),TableRef("protected","orders"),order_policy).rows_processed==3
        assert admin.execute("SELECT count(*),sum(o.amount) FROM protected.orders o JOIN protected.customers c USING (id)").fetchone()==(3,Decimal("10.00"))
        expected=customer_policy._resolve_key()
        from privyrex.transforms import apply_rule
        token=apply_rule(1,customer_policy._policy.columns["id"],expected,"1")
        assert admin.execute("SELECT email,born,amount FROM protected.customers WHERE id=%s",(token,)).fetchone()==(None,"2000",Decimal("12345678901234567.12345678"))
        assert admin.execute("SELECT email,born,amount FROM raw.customers WHERE id=1").fetchone()==("one@example.invalid",date(2000,2,29),Decimal("12345678901234567.12345678"))
        print("Batched transfer + cross-table HMAC + exact numeric: PASS")
        expect_failure(lambda:export(source,target,customer_policy))
        assert admin.execute("SELECT count(*) FROM protected.customers").fetchone()==(2,)
        expect_failure(lambda:export(TableRef("raw","invalid"),TableRef("protected","invalid"),engine(x=rule("date_generalize",granularity="year"))))
        assert admin.execute("SELECT to_regclass('protected.invalid')").fetchone()==(None,)
        expect_failure(lambda:adapter.dry_run(TableRef("raw","unsupported"),engine(x=rule("suppress"))))
        expect_failure(lambda:adapter.dry_run(source,engine(id=rule("suppress"))))
        assert export(TableRef("raw","empty"),TableRef("protected","empty"),engine(id=rule("suppress"))).rows_processed==0
        assert admin.execute("SELECT count(*) FROM protected.empty").fetchone()==(0,)
        print("No overwrite + rollback + strict schema + empty table: PASS")
        print("PRIVYREX POSTGRES INTEGRATION: PASS")


if __name__=="__main__":
    try:
        main()
    except Exception:
        # No driver error/SQL values/credentials on stdout; local debugger only
        # with synthetic data and controlled access if troubleshooting needed.
        print("PRIVYREX POSTGRES INTEGRATION: FAIL",file=sys.stderr)
        sys.exit(1)
    finally:
        for name in ("PRX_LAB_SOURCE","PRX_LAB_TARGET","PRX_LAB_KEY"):
            os.environ.pop(name,None)
