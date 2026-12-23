import unittest
from types import SimpleNamespace
import sqlite3
from pipeline import plan_batches,view_sql,snapshot_queries,run_pipeline,physical_name
from p1_fixture import fixture,TABLES,engine,analytics
from db_integrity import canonical_rows,SQL_TYPES

class ReplayDenied(Exception):pass
class PipelineTests(unittest.TestCase):
    def test_plan(self):
        raw=fixture(20,17)
        parts,late=plan_batches(raw)
        self.assertEqual(len(parts),3)
        self.assertGreater(late[1],0)
        self.assertGreater(late[2],0)
        self.assertEqual(parts[1]["customers"],[])
        for t in TABLES:self.assertEqual(canonical_rows(raw[t]),canonical_rows([r for s in parts for r in s[t]]))
    def test_view_guard(self):
        with self.assertRaises(RuntimeError):view_sql("raw","orders",1,[1])
        with self.assertRaises(RuntimeError):physical_name("orders;drop",0)
    def test_pipeline_oracle(self):
        raw=fixture(20,17)
        key=b'x'*32
        with sqlite3.connect(":memory:") as c:
            for ns in ("raw","protected"):c.execute(f"ATTACH DATABASE ':memory:' AS {ns}")
            created=set()
            def insert(ns,t,name,rows):
                cols=TABLES[t]
                defs=",".join(f"{k} {typ}" for k,typ in zip(cols,SQL_TYPES[t],strict=True))
                c.execute(f"CREATE TABLE {ns}.{name} ({defs})")
                c.executemany(f"INSERT INTO {ns}.{name} VALUES ({','.join('?' for _ in cols)})",
                              [tuple(r[k] for k in cols) for r in rows])
            def collect(ns,t,name):
                cols=TABLES[t]
                return [dict(zip(cols,r,strict=True)) for r in c.execute(f"SELECT {','.join(cols)} FROM {ns}.{name}")]
            def export(t,name,allow):
                if name in created:raise ReplayDenied
                rows=engine(t,key).transform_records(collect("raw",t,name)).data
                insert("protected",t,name,rows)
                created.add(name)
                return SimpleNamespace(rows_processed=len(rows))
            def query(q,ddl=False):
                res=c.execute(q)
                if not ddl:return res.fetchall()
            steps=run_pipeline(raw,key,lambda t,n,r:insert("raw",t,n,r),export,query,collect,lambda:None,ReplayDenied)
        self.assertEqual(len(steps),3)
        self.assertTrue(all(len(s["queries"])==12 and all(q["equal"] for q in s["queries"]) for s in steps))
        self.assertEqual(steps[-1]["cumulative_rows"],{t:len(v) for t,v in raw.items()})
        self.assertEqual({q["query"]:q["protected"] for q in steps[-1]["queries"]},analytics(raw))
if __name__=="__main__":unittest.main()
