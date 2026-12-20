"""Integration test: synthetic data ONLY, fresh disposable Docker lab."""
import base64
from datetime import date
from decimal import Decimal
import json
import os
import re
import secrets
import sys

import clickhouse_connect

from privyrex import ClickHouseAdapter, ClickHouseTableRef, DataError, PrivacyEngine
from privyrex.clickhouse import _client, _config, _require_read_only


def rule(method, **opts):
    return {"classification": "non_pii" if method == "keep" else "pii",
            "method": method, **opts}


def expect_data_error(fn):
    try:
        fn()
    except DataError:
        return
    raise RuntimeError("Expected fail-closed behavior.")


def expect_db_error(fn):
    from clickhouse_connect.driver.exceptions import DatabaseError
    try:
        fn()
    except DatabaseError:
        return
    raise RuntimeError("Expected database permission denial.")


def main():
    if not __debug__:
        raise RuntimeError("QA requires enabled assertions.")
    cfg = _config("PRX_CH_LAB_ADMIN")
    marker = os.environ.get("PRX_CH_LAB_MARKER", "")
    if (os.environ.get("PRX_CH_LAB_CONFIRM") != "ephemeral-local-only"
        or cfg["host"] != "127.0.0.1" or cfg["secure"] is not False
        or cfg["username"] != "prx_lab_admin"
        or not re.fullmatch(r"privyrex_ch_lab_[0-9a-f]{12}", marker)):
        raise RuntimeError("Disposable local lab required.")
    # Only proceed if the randomly created marker DB is present.
    with _client("PRX_CH_LAB_ADMIN") as admin:
        assert admin.query("SELECT count() FROM system.databases WHERE name={db:String}",
                           parameters={"db":marker}).result_rows[0][0] == 1
        print("Server version:", admin.server_version)
        for db in ("prx_raw","prx_stage","prx_protected"):
            admin.command(f"CREATE DATABASE {db} ENGINE = Atomic")
        # All names fixed, password generated as hex; no user-controlled SQL.
        pw=secrets.token_hex(32)
        admin.command(f"CREATE USER prx_reader IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS readonly=1, max_threads=2, max_block_size=8192")
        admin.command(f"CREATE USER prx_writer IDENTIFIED WITH sha256_password BY '{pw}' SETTINGS max_threads=2")
        for name in ("databases","tables","columns","settings"):
            for user in ("prx_reader","prx_writer"):
                admin.command(f"GRANT SELECT ON system.{name} TO {user}")
        admin.command("GRANT SELECT ON prx_raw.* TO prx_reader")
        for db in ("prx_stage","prx_protected"):
            admin.command(f"GRANT CREATE TABLE, DROP TABLE, SELECT, INSERT ON {db}.* TO prx_writer")
        admin.command("CREATE TABLE prx_raw.customers (id UInt64, email Nullable(String), born Nullable(Date), amount Decimal(25,8)) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.orders (id UInt64, amount Decimal(20,2)) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.invalid (x String) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.empty (id UInt64) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.unsupported (x Array(String)) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.texts (id UInt64, x Nullable(String)) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("CREATE TABLE prx_raw.binary (x String) ENGINE=MergeTree ORDER BY tuple()")
        admin.command("INSERT INTO prx_raw.binary SELECT unhex('FF')")
        admin.insert("texts",[(2**64-1,"абвг"),(1,None)],database="prx_raw",column_names=["id","x"])
        exact = Decimal("12345678901234567.12345678")
        admin.insert("customers", [(1,"one@example.invalid",date(2000,2,29),exact),
            (2,None,None,Decimal("0.10000000"))], database="prx_raw",
            column_names=["id","email","born","amount"])
        admin.insert("orders", [(1,Decimal("2.50")),(1,Decimal("3.50")),(2,Decimal("4.00"))],
                     database="prx_raw",column_names=["id","amount"])
        admin.insert("invalid",[("2020-01-01",),("not-a-date",)],database="prx_raw",column_names=["x"])
        os.environ["PRX_CH_LAB_SOURCE"] = json.dumps(cfg | {"username":"prx_reader","password":pw})
        os.environ["PRX_CH_LAB_TARGET"] = json.dumps(cfg | {"username":"prx_writer","password":pw})
        os.environ["PRX_CH_LAB_KEY"]=base64.b64encode(secrets.token_bytes(32)).decode("ascii")

        def engine(**columns):
            return PrivacyEngine.from_dict({"policy_id":"ch.lab","version":"1",
                "key":{"env":"PRX_CH_LAB_KEY","version":"1"},"columns":columns})

        def source(table): return ClickHouseTableRef("prx_raw",table)
        def target(table): return ClickHouseTableRef("prx_protected",table)
        adapter=ClickHouseAdapter("PRX_CH_LAB_SOURCE",batch_size=1)

        def export(table, dest, policy, allow=True):
            return adapter.export_to_table(source(table),target(dest),policy,
                destination_config_env="PRX_CH_LAB_TARGET",staging_database="prx_stage",allow_write=allow)

        def exists(table):
            return int(admin.command("EXISTS TABLE prx_protected."+table)) == 1

        def stage_count():
            return admin.query("SELECT count() FROM system.tables WHERE database='prx_stage'").result_rows[0][0]

        with _client("PRX_CH_LAB_SOURCE") as reader:
            _require_read_only(reader)
            expect_db_error(lambda:reader.command("INSERT INTO prx_raw.orders VALUES (99,1)"))
        with _client("PRX_CH_LAB_TARGET") as writer:
            expect_db_error(lambda:writer.query("SELECT * FROM prx_raw.customers"))
        print("Source readonly + writer isolation: PASS")

        cp=engine(id=rule("hmac_sha256",domain="customer"),email=rule("suppress"),
                  born=rule("date_generalize",granularity="year"),amount=rule("keep"))
        plan=adapter.dry_run(source("customers"),cp)
        assert plan.key_required and stage_count()==0
        meta=adapter.scan(source("customers"),max_rows=2)
        assert meta.summary()["sampled_rows"]==2 and meta.summary()["total_rows"] is None
        assert any(f["kind"]=="EMAIL" and f["matches"]==1 for c in meta.summary()["columns"] if c["name"]=="email" for f in c["findings"])
        assert all(r["method"]=="suppress" for r in meta.generate_policy()["columns"].values())
        print("Dry-run + discovery: PASS")

        expect_data_error(lambda:export("customers","customers",cp,False))
        assert not exists("customers") and stage_count()==0
        assert export("customers","customers",cp).rows_processed==2
        op=engine(id=rule("hmac_sha256",domain="customer"),amount=rule("keep"))
        assert export("orders","orders",op).rows_processed==3
        join=admin.query("SELECT count(), sum(o.amount) FROM prx_protected.orders o INNER JOIN prx_protected.customers c ON o.id=c.id").result_rows[0]
        assert tuple(join)==(3,Decimal("10.00"))
        token=engine(id=rule("hmac_sha256",domain="customer")).transform_records([{"id":1}]).data[0]["id"]
        value=admin.query("SELECT email,born,amount FROM prx_protected.customers WHERE id={token:String}",
                          parameters={"token":token}).result_rows[0]
        assert tuple(value)==(None,"2000",exact)
        original=admin.query("SELECT email,born,amount FROM prx_raw.customers WHERE id=1").result_rows[0]
        assert tuple(original)==("one@example.invalid",date(2000,2,29),exact)
        print("Streaming + cross-table HMAC + exact Decimal: PASS")
        assert export("texts","texts",engine(id=rule("keep"),x=rule("mask",keep_first=1,keep_last=1))).rows_processed==2
        masked=admin.query("SELECT x FROM prx_protected.texts WHERE id={id:UInt64}",parameters={"id":2**64-1}).result_rows[0][0]
        assert masked=="а**г"
        expect_data_error(lambda:export("binary","binary",engine(x=rule("keep"))))
        assert not exists("binary") and stage_count()==0
        print("UTF-8 + UInt64 + binary rejection: PASS")

        expect_data_error(lambda:export("customers","customers",cp))
        assert admin.query("SELECT count() FROM prx_protected.customers").result_rows[0][0]==2
        expect_data_error(lambda:export("invalid","invalid",engine(x=rule("date_generalize",granularity="year"))))
        assert not exists("invalid") and stage_count()==0
        expect_data_error(lambda:export("customers","partial",engine(id=rule("keep"))))
        expect_data_error(lambda:export("unsupported","unsupported",engine(x=rule("suppress"))))
        assert not exists("partial") and not exists("unsupported") and stage_count()==0
        assert export("empty","empty",engine(id=rule("keep"))).rows_processed==0
        assert exists("empty") and admin.query("SELECT count() FROM prx_protected.empty").result_rows[0][0]==0
        assert stage_count()==0
        print("No overwrite + stage cleanup + strict schema + empty table: PASS")
        print("PRIVYREX CLICKHOUSE INTEGRATION: PASS")


if __name__=="__main__":
    try:
        main()
    except Exception as exc:
        # Never print driver messages, connection config, SQL or raw data.
        print("CLICKHOUSE QA FAILED:", type(exc).__name__, file=sys.stderr)
        if isinstance(exc,DataError):
            print(str(exc),file=sys.stderr)
        if isinstance(exc,AssertionError):
            import traceback
            print("Failed assertion line:", traceback.extract_tb(exc.__traceback__)[-1].lineno,file=sys.stderr)
        sys.exit(1)
    finally:
        for n in ("PRX_CH_LAB_SOURCE","PRX_CH_LAB_TARGET","PRX_CH_LAB_KEY"):
            os.environ.pop(n,None)
