"""Dependency-free (apart from core PyYAML) contract and orchestration tests."""
import os
import unittest
from unittest.mock import patch
from contextlib import contextmanager
from datetime import date
from decimal import Decimal

from privyrex import DataError, PrivacyEngine, PostgresAdapter, TableRef
from privyrex.postgres import _build_plan, _transform_batch, _start_transaction


def rule(method, **opts):
    return {"classification": "non_pii" if method == "keep" else "pii",
            "method": method, **opts}


class Provider:
    calls = 0

    def get_key(self, ref, version):
        self.calls += 1
        return bytes(range(32))


def engine(**rules):
    return PrivacyEngine.from_dict({"policy_id": "pg.test", "version": "1",
        "key": {"env": "PRX_TEST_KEY", "version": "1"}, "columns": rules}, Provider())


class TestPostgresContracts(unittest.TestCase):
    def test_invalid_table_refs(self):
        for name in ["", "x;DROP", "a.b", "a b", "a"*64]:
            with self.subTest(name=name), self.assertRaises(DataError):
                TableRef("source", name)
        for schema in ["pg_catalog", "pg_temp", "information_schema"]:
            with self.subTest(schema=schema), self.assertRaises(DataError):
                TableRef(schema, "t")

    def test_invalid_adapter(self):
        for size in [True, 0, -1, 10001, 1.2]:
            with self.subTest(size=size), self.assertRaises(DataError):
                PostgresAdapter("PRX_SOURCE", batch_size=size)
        with self.assertRaises(DataError):
            PostgresAdapter("postgresql://untrusted")

    def test_no_write_by_default(self):
        e = engine(id=rule("suppress"))
        with patch("privyrex.postgres._connection") as conn:
            with self.assertRaises(DataError):
                PostgresAdapter("PRX_SOURCE").export_to_table(
                    TableRef("raw", "t"), TableRef("safe", "t"), e,
                    destination_dsn_env="PRX_TARGET")
            conn.assert_not_called()

    def test_separate_schema(self):
        with patch("privyrex.postgres._connection") as conn:
            with self.assertRaises(DataError):
                PostgresAdapter("PRX_SOURCE").export_to_table(
                    TableRef("raw", "t"), TableRef("raw", "other"), engine(id=rule("keep")),
                    destination_dsn_env="PRX_TARGET", allow_write=True)
            conn.assert_not_called()

    def test_plan_preserves_policy_order(self):
        e = engine(id=rule("hmac_sha256", domain="customer"), age=rule("generalize_int", width=5),
                   amount=rule("keep"), born=rule("date_generalize", granularity="year"))
        p = _build_plan(e, (("amount",1700),("born",1082),("id",20),("age",21)))
        self.assertEqual([c.name for c in p.columns], ["id","age","amount","born"])
        self.assertEqual([c.target_type for c in p.columns], ["text","bigint","numeric","text"])
        self.assertTrue(p.key_required)
        self.assertEqual(e._provider.calls, 0)
        self.assertTrue(p.to_dict()["schema_only"])

    def test_fail_closed_schema(self):
        e = engine(id=rule("keep"))
        for desc in [(("id",20),("secret",25)), (), (("id",20),("id",20)), (("id",3802),)]:
            with self.subTest(desc=desc), self.assertRaises(DataError):
                _build_plan(e, desc)

    def test_rule_type_mismatch(self):
        for method, opts, oid in [
            ("hmac_sha256", {"domain":"x"}, 701), ("hmac_sha256", {"domain":"x"}, 1700),
            ("mask", {"keep_first":1,"keep_last":1}, 20),
            ("generalize_int", {"width":5}, 25), ("date_generalize", {"granularity":"year"}, 1700)]:
            with self.subTest(method=method), self.assertRaises(DataError):
                _build_plan(engine(x=rule(method,**opts)), (("x",oid),))

    def test_canonical_hmac_and_exact_decimal(self):
        e = engine(id=rule("hmac_sha256", domain="customer"), amount=rule("keep"),
                   born=rule("date_generalize",granularity="month"))
        desc=(("born",1082),("amount",1700),("id",20))
        key=e._resolve_key()
        val=Decimal("12345678901234567890.123456789")
        out=_transform_batch(e, desc, [(date(2000,2,29),val,17),(None,None,None)], key)
        reference=engine(id=rule("hmac_sha256",domain="customer")).transform_records([{"id":17}]).data[0]["id"]
        self.assertEqual(out, [(reference,val,"2000-02"),(None,None,None)])
        self.assertEqual(e._provider.calls, 1)

    def test_typed_null_redaction_and_numeric(self):
        e = engine(x=rule("suppress"), y=rule("redact"), z=rule("keep"))
        r = _transform_batch(e, (("x",1082),("y",1700),("z",1082)),
                             [(date(2000,1,1),Decimal("0.00"),date(2020,1,1)),(None,None,None)], None)
        self.assertEqual(r, [(None,"[REDACTED]",date(2020,1,1)),(None,None,None)])

    def test_nonfinite_and_overflow(self):
        e=engine(x=rule("keep"))
        self.assertEqual(_transform_batch(e,(("x",701),),[(float("nan"),)],None), [(None,)])
        for oid,val in [(701,float("inf")),(1700,Decimal("NaN"))]:
            with self.subTest(oid=oid), self.assertRaises(DataError):
                _transform_batch(e, (("x",oid),), [(val,)],None)
        e=engine(x=rule("generalize_int",width=5))
        with self.assertRaises(DataError):
            _transform_batch(e, (("x",20),), [(-(2**63),)],None)

    def test_raw_error_sanitized(self):
        @contextmanager
        def fail(*args):
            raise RuntimeError("postgres://secret-dsn")
            yield
        with patch("privyrex.postgres._read_session", fail):
            with self.assertRaises(DataError) as cm:
                PostgresAdapter("PRX_SOURCE").dry_run(TableRef("raw","t"),engine(id=rule("keep")))
        self.assertNotIn("secret-dsn", str(cm.exception))
        self.assertTrue(cm.exception.__suppress_context__)

    def test_read_transaction_before_query(self):
        from unittest.mock import MagicMock
        c=MagicMock()
        _start_transaction(c,read_only=True)
        self.assertEqual(c.execute.call_args_list[0].args[0],
                         "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        self.assertIn("search_path",c.execute.call_args_list[-1].args[0])

    def test_dry_run_does_not_resolve_key(self):
        @contextmanager
        def session(*args):
            yield None,None,None,(("id",20),)
        e=engine(id=rule("hmac_sha256",domain="customer"))
        with patch("privyrex.postgres._read_session",session):
            p=PostgresAdapter("PRX_SOURCE").dry_run(TableRef("raw","t"),e)
        self.assertTrue(p.key_required)
        self.assertEqual(e._provider.calls,0)

    def test_sample_report_not_total_or_values(self):
        from unittest.mock import MagicMock
        conn=MagicMock()
        cur=conn.cursor.return_value.__enter__.return_value
        cur.fetchmany.return_value=[("sample@example.invalid",),(None,)]
        sql=MagicMock()
        @contextmanager
        def session(*args):
            yield conn,sql,"table",(("email",25),)
        with patch("privyrex.postgres._read_session",session):
            report=PostgresAdapter("PRX_SOURCE").scan(TableRef("raw","t"),max_rows=2)
        data=report.summary()
        self.assertIsNone(data["total_rows"])
        self.assertEqual(data["sampled_rows"],2)
        self.assertEqual(data["sampling"],"unordered_sample")
        self.assertEqual(data["columns"][0]["findings"][0]["matches"],1)
        self.assertNotIn("sample@example.invalid",repr(report)+repr(data))
        self.assertEqual(report.generate_policy()["columns"]["email"]["method"],"suppress")

    def _mock_export(self, fail=False):
        from unittest.mock import MagicMock
        events=[]
        source=MagicMock()
        sink=MagicMock()
        src_cursor=source.cursor.return_value.__enter__.return_value
        dst_cursor=sink.cursor.return_value.__enter__.return_value
        # Two bounded batches, then EOF.
        src_cursor.fetchmany.side_effect=[[(1,)],[(2,)],[]]
        if fail:
            dst_cursor.executemany.side_effect=[None,RuntimeError("private failure")]
        @contextmanager
        def source_session(*args):
            events.append("read_enter")
            try:
                yield source,MagicMock(),"qualified",(("id",20),)
            finally:
                events.append("read_exit")
        @contextmanager
        def transaction():
            events.append("write_enter")
            try:
                yield
            except Exception:
                events.append("rollback")
                raise
            else:
                events.append("commit")
        sink.transaction.side_effect=transaction
        sink.__enter__.return_value=sink
        e=engine(id=rule("hmac_sha256",domain="customer"))
        adapter=PostgresAdapter("PRX_SOURCE",batch_size=1)
        with patch("privyrex.postgres._connection",return_value=sink), patch("privyrex.postgres._read_session",source_session):
            def export():
                return adapter.export_to_table(TableRef("raw","t"),TableRef("safe","t"),e,
                                               destination_dsn_env="PRX_TARGET",allow_write=True)
            if fail:
                with self.assertRaises(DataError) as cm:
                    export()
                self.assertNotIn("private failure",str(cm.exception))
            else:
                self.assertEqual(export().rows_processed,2)
                payloads=[v.args[1] for v in dst_cursor.executemany.call_args_list]
                self.assertTrue(all(v[0][0].startswith("prx1_") for v in payloads))
                self.assertEqual(src_cursor.fetchmany.call_count,3)
        self.assertEqual(e._provider.calls,1)
        self.assertEqual(events,["write_enter","read_enter","read_exit","rollback" if fail else "commit"])

    def test_export_source_closed_before_commit(self):
        self._mock_export()

    def test_export_rollback_on_late_error(self):
        self._mock_export(fail=True)

    def test_missing_dsn_fails_without_driver(self):
        from privyrex.postgres import _connection
        with patch.dict(os.environ,{},clear=True), self.assertRaises(DataError):
            _connection("PRX_SOURCE",read_only=True)


if __name__ == "__main__":
    unittest.main()
