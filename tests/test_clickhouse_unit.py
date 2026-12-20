"""Driver-independent tests for ClickHouse contracts and failure orchestration."""
import json
import os
import unittest
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from privyrex import (ClickHouseAdapter, ClickHouseTableRef, DataError, PrivacyEngine)
from privyrex.clickhouse import (_config, _plan, _rows, _type, _scalar, _stream,
                                _require_read_only, _schema)


def rule(method, **opts):
    return {"classification": "non_pii" if method == "keep" else "pii",
            "method": method, **opts}


class Provider:
    def __init__(self):
        self.calls = 0

    def get_key(self, ref, version):
        self.calls += 1
        return bytes(range(32))


def engine(**columns):
    return PrivacyEngine.from_dict({"policy_id": "ch.test", "version": "1",
        "key": {"env":"PRX_TEST_KEY", "version":"1"}, "columns": columns}, Provider())


SRC = ClickHouseTableRef("raw", "customers")
DST = ClickHouseTableRef("protected", "customers")


class TestClickHouse(unittest.TestCase):
    def test_invalid_names(self):
        for bad in ("", "x;DROP", "a.b", "`bad", "a b", "x"*64):
            with self.subTest(bad=bad), self.assertRaises(DataError):
                ClickHouseTableRef("raw", bad)
        for db in ("system", "INFORMATION_SCHEMA"):
            with self.subTest(db=db), self.assertRaises(DataError):
                ClickHouseTableRef(db, "t")

    def test_invalid_batch_env(self):
        for bad in (True, 0, -1, 65537, 4.0):
            with self.subTest(bad=bad), self.assertRaises(DataError):
                ClickHouseAdapter("PRX_SRC", batch_size=bad)
        with self.assertRaises(DataError):
            ClickHouseAdapter("https://example.invalid")

    def test_configuration_tls(self):
        valid = {"host":"127.0.0.1", "port":8123, "username":"reader",
                 "password":"dummy", "secure":False}
        with patch.dict(os.environ, {"PRX_SRC":json.dumps(valid)}):
            self.assertEqual(_config("PRX_SRC"), valid)
        for change in ({"host":"remote.example.invalid"},{"port":True},
                       {"secure":"false"},{"password":""},{"verify":False}):
            with self.subTest(change=change), patch.dict(os.environ, {"PRX_SRC":json.dumps(valid | change)}):
                with self.assertRaises(DataError) as cm:
                    _config("PRX_SRC")
                self.assertNotIn("dummy",str(cm.exception))
        with patch.dict(os.environ, {"PRX_SRC":json.dumps(valid | {"host":"server.example.invalid","secure":True})}):
            self.assertTrue(_config("PRX_SRC")["secure"])

    def test_type_rejections(self):
        for typ in ("Array(String)", "FixedString(10)", "DateTime", "LowCardinality(String)",
                    "Map(String,String)", "Decimal(39, 2)", "Decimal(3,4)", "Nullable(Nullable(String))",
                    "UInt128", "String); DROP TABLE t"):
            with self.subTest(typ=typ), self.assertRaises(DataError):
                _type(typ)

    def test_schema_and_policy_order(self):
        e=engine(id=rule("hmac_sha256",domain="customer"),
                 amount=rule("keep"), age=rule("generalize_int",width=5))
        p=_plan(e,(("age","UInt8"),("amount","Decimal(25,8)"),("id","UInt64")))
        self.assertEqual([c.name for c in p.columns],["id","amount","age"])
        self.assertEqual([c.target_type for c in p.columns],["Nullable(String)","Nullable(Decimal(25, 8))","Nullable(UInt64)"])
        self.assertTrue(p.key_required)
        self.assertTrue(p.to_dict()["schema_only"])
        self.assertEqual(e._provider.calls,0)

    def test_missing_extra_duplicate_schema(self):
        e=engine(id=rule("keep"))
        for desc in ((),(("id","UInt64"),("secret","String")),(("id","UInt64"),("id","UInt64")),
                     (("id","Array(String)"),)):
            with self.subTest(desc=desc), self.assertRaises(DataError):
                _plan(e,desc)

    def test_type_mismatch(self):
        for method, opts, typ in (("hmac_sha256",{"domain":"x"},"Bool"),
                                  ("mask",{"keep_first":1,"keep_last":1},"UInt8"),
                                  ("date_generalize",{"granularity":"year"},"Decimal(10, 2)"),
                                  ("generalize_int",{"width":5},"String")):
            with self.subTest(method=method), self.assertRaises(DataError):
                _plan(engine(x=rule(method,**opts)),(("x",typ),))

    def test_hmac_and_exact_decimal(self):
        e=engine(id=rule("hmac_sha256",domain="customer"), amount=rule("keep"),
                 born=rule("date_generalize",granularity="month"))
        desc=(("born","Nullable(Date32)"),("amount","Decimal(25, 8)"),("id","UInt64"))
        value=Decimal("12345678901234567.12345678")
        out=_rows(e,desc,[(date(2000,2,29),value,17)],e._resolve_key())
        reference=engine(id=rule("hmac_sha256",domain="customer")).transform_records([{"id":17}]).data[0]["id"]
        self.assertEqual(out,[(reference,value,"2000-02")])

    def test_null_and_utf8(self):
        e=engine(x=rule("mask",keep_first=1,keep_last=1), y=rule("suppress"))
        desc=(("x","Nullable(String)"),("y","Nullable(UInt64)"))
        self.assertEqual(_rows(e,desc,[("абвг".encode(),4),(None,None)],None),[("а**г",None),(None,None)])
        with self.assertRaises(DataError):
            _scalar(b"\xff","String")
        with self.assertRaises(DataError):
            _scalar(None,"String")
        with self.assertRaises(DataError):
            _scalar("unexpected driver format","String")

    def test_nan_overflow(self):
        self.assertIsNone(_scalar(float("nan"),"Float64"))
        for value, typ in ((float("inf"), "Float64"), (Decimal("NaN"), "Decimal(10,2)"),
                           (256, "UInt8"), (True, "UInt8"), (Decimal("1.234"), "Decimal(4,2)"),
                           (Decimal("123.45"), "Decimal(4,2)")):
            with self.subTest(typ=typ),self.assertRaises(DataError):
                _scalar(value,typ)
        with self.assertRaises(DataError):
            _rows(engine(x=rule("generalize_int",width=5)),(("x","Int64"),),[(-(2**63),)],None)
        self.assertEqual(_rows(engine(x=rule("generalize_int",width=5)),(("x","UInt64"),),[(2**64-1,)],None),[(2**64-1,)])

    def test_read_only(self):
        c=MagicMock()
        c.query.return_value.result_rows=[(1,"throw","throw","throw")]
        _require_read_only(c)
        for row in [(0,"throw","throw","throw"),(1,"break","throw","throw"),(1,"throw","break","throw")]:
            c.query.return_value.result_rows=[row]
            with self.assertRaises(DataError):
                _require_read_only(c)

    def test_stream_metadata(self):
        c=MagicMock()
        s=c.query_rows_stream.return_value
        s.source=SimpleNamespace(column_names=("id",),column_types=[SimpleNamespace(name="UInt64")])
        s.__enter__.return_value=iter([(1,)])
        with _stream(c,SRC,(("id","UInt64"),)) as rows:
            self.assertEqual(list(rows),[(1,)])
        s.__exit__.assert_called_once()
        with self.assertRaises(DataError):
            with _stream(c,SRC,(("id","UInt8"),)):
                self.fail("Changed schema accepted")

    def test_empty_stream_missing_metadata_verified(self):
        c=MagicMock()
        stream=c.query_rows_stream.return_value
        stream.source=SimpleNamespace(column_names=(),column_types=())
        stream.__enter__.return_value=iter(())
        def verify_probe(*args,**kwargs):
            stream.__exit__.assert_called_once()
            return SimpleNamespace(result_rows=[(0,)])
        c.query.side_effect=verify_probe
        with _stream(c,SRC,(("id","UInt64"),)) as rows:
            self.assertEqual(list(rows),[])
        self.assertIn("SELECT count() FROM (SELECT 1 FROM",c.query.call_args.args[0])

    def test_nonempty_stream_without_metadata_rejected(self):
        c=MagicMock()
        stream=c.query_rows_stream.return_value
        stream.source=SimpleNamespace(column_names=(),column_types=())
        stream.__enter__.return_value=iter([(1,)])
        with self.assertRaises(DataError):
            with _stream(c,SRC,(("id","UInt64"),)):
                self.fail("Unvalidated row accepted")
        c.query.assert_not_called()

    def test_empty_stream_probe_and_partial_metadata_fail_closed(self):
        for names, types, count in [((),(),1), (("id",),(),0), ((),(),None)]:
            with self.subTest(names=names,count=count):
                c=MagicMock()
                stream=c.query_rows_stream.return_value
                stream.source=SimpleNamespace(column_names=names,column_types=types)
                stream.__enter__.return_value=iter(())
                c.query.return_value.result_rows=[] if count is None else [(count,)]
                with self.assertRaises(DataError):
                    with _stream(c,SRC,(("id","UInt64"),)):
                        self.fail("Unverified empty stream accepted")

    def test_schema_computed_rejected(self):
        c=MagicMock()
        c.query.side_effect=[SimpleNamespace(result_rows=[("Atomic",)]),
            SimpleNamespace(result_rows=[("01234567-89ab-cdef-0123-456789abcdef","MergeTree")]),
            SimpleNamespace(result_rows=[("id","UInt64","MATERIALIZED")])]
        with self.assertRaises(DataError):
            _schema(c,SRC)

    def test_no_write_and_distinct_databases(self):
        with patch("privyrex.clickhouse._client") as c:
            for allow, staging in ((False,"staging"),(True,"raw"),(True,"protected")):
                with self.assertRaises(DataError):
                    ClickHouseAdapter("PRX_SRC").export_to_table(SRC,DST,engine(id=rule("keep")),
                       destination_config_env="PRX_DST",staging_database=staging,allow_write=allow)
            c.assert_not_called()

    def test_dry_run_no_key_or_rows(self):
        c=MagicMock()
        @contextmanager
        def conn(env):
            yield c
        e=engine(id=rule("hmac_sha256",domain="customer"))
        with patch("privyrex.clickhouse._client",conn),patch("privyrex.clickhouse._require_read_only"),patch("privyrex.clickhouse._schema",return_value=("uuid",(("id","UInt64"),))):
            self.assertTrue(ClickHouseAdapter("PRX_SRC").dry_run(SRC,e).key_required)
        self.assertEqual(e._provider.calls,0)
        c.query_rows_stream.assert_not_called()
        c.command.assert_not_called()

    def test_discovery_no_samples_or_total(self):
        @contextmanager
        def conn(env):
            yield object()
        @contextmanager
        def stream(*args,**kw):
            self.assertEqual(kw["limit"],2)
            yield iter([(b"a@example.invalid",),(None,)])
        with patch("privyrex.clickhouse._client",conn),patch("privyrex.clickhouse._require_read_only"),patch("privyrex.clickhouse._schema",return_value=("uuid",(("email","Nullable(String)"),))),patch("privyrex.clickhouse._stream",stream):
            report=ClickHouseAdapter("PRX_SRC").scan(SRC,max_rows=2)
        self.assertIsNone(report.summary()["total_rows"])
        self.assertEqual(report.summary()["sampled_rows"],2)
        self.assertNotIn("a@example.invalid",repr(report)+repr(report.summary()))
        self.assertEqual(report.generate_policy()["columns"]["email"]["method"],"suppress")

    def _export(self, mode):
        src,dst=MagicMock(),MagicMock()
        events=[]
        @contextmanager
        def conn(env):
            events.append(env+"-open")
            try:
                yield src if env=="PRX_SRC" else dst
            finally:
                events.append(env+"-close")
        @contextmanager
        def stream(*args):
            yield iter([(1,),(2,)] if mode!="empty" else [])
        def command(sql):
            events.append(sql.split()[0])
            if sql.startswith("EXISTS"):
                return 1 if mode=="exists" else 0
            if sql.startswith("CREATE") and mode=="create-fail":
                raise RuntimeError("private server error")
            if sql.startswith("RENAME") and mode=="rename-fail":
                raise RuntimeError("private server error")
            if sql.startswith("DROP") and mode=="cleanup-fail":
                raise RuntimeError("private server error")
        def insert(*args,**kw):
            events.append("INSERT")
            if mode in ("late-fail","cleanup-fail") and events.count("INSERT")==2:
                raise RuntimeError("private server error")
        dst.command.side_effect=command
        dst.insert.side_effect=insert
        e=engine(id=rule("hmac_sha256",domain="customer"))
        with patch("privyrex.clickhouse._client",conn),patch("privyrex.clickhouse._require_read_only"),patch("privyrex.clickhouse._atomic"),patch("privyrex.clickhouse._schema",return_value=("uuid",(("id","UInt64"),))),patch("privyrex.clickhouse._stream",stream),patch("privyrex.clickhouse._query",return_value=[(0 if mode=="empty" else 3 if mode=="count-fail" else 2,)]):
            def run():
                return ClickHouseAdapter("PRX_SRC",batch_size=1).export_to_table(SRC,DST,e,
                    destination_config_env="PRX_DST",staging_database="staging",allow_write=True)
            if mode in ("ok","empty"):
                self.assertEqual(run().rows_processed,0 if mode=="empty" else 2)
                self.assertLess(events.index("PRX_SRC-close"),events.index("RENAME"))
                self.assertEqual(e._provider.calls,1)
                self.assertNotIn("DROP",events)
                for call in dst.insert.call_args_list:
                    self.assertTrue(call.args[0].startswith("prx_stage_"))
                    self.assertTrue(call.args[1][0][0].startswith("prx1_"))
                    self.assertEqual(call.kwargs["database"],"staging")
                    self.assertEqual(call.kwargs["settings"],{"async_insert":0})
            else:
                with self.assertRaises(DataError) as cm:
                    run()
                self.assertNotIn("private server error",str(cm.exception))
                if mode in ("create-fail","rename-fail","cleanup-fail"):
                    self.assertIn("outcome uncertain",str(cm.exception))
                if mode in ("late-fail","count-fail","cleanup-fail"):
                    self.assertIn("DROP",events)
                    self.assertNotIn("RENAME",events)
                if mode in ("create-fail","rename-fail","exists"):
                    self.assertNotIn("DROP",events)
                if mode=="exists":
                    self.assertNotIn("CREATE",events)
                    self.assertEqual(e._provider.calls,0)

    def test_export_success(self): self._export("ok")
    def test_export_empty(self): self._export("empty")
    def test_export_no_overwrite(self): self._export("exists")
    def test_export_late_failure_cleanup(self): self._export("late-fail")
    def test_export_count_mismatch_cleanup(self): self._export("count-fail")
    def test_export_uncertain_create(self): self._export("create-fail")
    def test_export_uncertain_publish(self): self._export("rename-fail")
    def test_export_uncertain_cleanup(self): self._export("cleanup-fail")


if __name__ == "__main__":
    unittest.main()
