import unittest
from decimal import Decimal
import sqlite3
from db_integrity import sql_queries, normalize, compare, expected_records, fixture, analytics, QUERIES, TABLES, canonical_rows

class Tests(unittest.TestCase):
    def test_sql_qualification_preserves_semantics(self):
        raw=fixture(20,17)
        with sqlite3.connect(":memory:") as c:
            c.execute("ATTACH DATABASE ':memory:' AS raw")
            for t,columns in TABLES.items():
                types=["integer" if x.endswith("_cents") else "text" for x in columns]
                c.execute(f"CREATE TABLE raw.{t} ({','.join(f'{k} {v}' for k,v in zip(columns,types))})")
                c.executemany(f"INSERT INTO raw.{t} VALUES ({','.join('?' for _ in columns)})",[tuple(row[x] for x in columns) for row in raw[t]])
            actual={q:normalize(c.execute(s).fetchall()) for q,s in sql_queries("raw").items()}
        self.assertEqual(actual,analytics(raw))
    def test_exact_aggregate_normalization(self):
        self.assertEqual(normalize([[Decimal("12345678901234567890"),None,"x",3]]),[[12345678901234567890,None,"x",3]])
        with self.assertRaises(RuntimeError): normalize([[Decimal("0.1")]])
        with self.assertRaises(RuntimeError): normalize([[1.0]])
    def test_match_and_negative(self):
        raw=fixture(20,17)
        expected=expected_records(raw,b"x"*32)
        oracle=analytics(raw)
        actual={k:list(reversed(v)) for k,v in expected.items()}
        self.assertEqual(len(compare(raw,expected,actual,oracle,oracle)),12)
        broken={**oracle,"order_totals":[[0,0,0,0]]}
        with self.assertRaises(RuntimeError):compare(raw,expected,actual,oracle,broken)
        actual["orders"][0]={**actual["orders"][0],"amount_cents":0}
        with self.assertRaises(RuntimeError):compare(raw,expected,actual,oracle,oracle)
    def test_namespace_rejected(self):
        with self.assertRaises(RuntimeError):sql_queries("raw;drop")
if __name__=="__main__":unittest.main()
