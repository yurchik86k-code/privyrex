import unittest
from integrity import fixture, run, analytics, digest, require, QUERIES

class IntegrityTests(unittest.TestCase):
    def test_fixture_repeatability(self):
        self.assertEqual(digest(fixture(20,17)),digest(fixture(20,17)))
        self.assertNotEqual(digest(fixture(20,17)),digest(fixture(20,73)))
    def test_fixture_coverage(self):
        r=analytics(fixture(20,17))
        self.assertGreater(r["unmatched_orders"][0][0],0)
        self.assertGreater(r["null_foreign_keys"][0][0],0)
        self.assertGreater(r["orphans_in_refunds"][0][0],0)
        self.assertGreater(r["left_customer_orders"][0][0],r["inner_customer_orders"][0][0])
    def test_integrity(self):
        r=run(20,17)
        self.assertEqual(len(r["queries"]),len(QUERIES))
        self.assertTrue(all(x["baseline"]==x["protected"] for x in r["queries"]))
        self.assertTrue(all(r["checks"].values()))
        self.assertEqual(len(r["incremental_queries"]),len(QUERIES))
        self.assertTrue(all(x["baseline"]==x["protected"] for x in r["incremental_queries"]))
        self.assertEqual(r["negative_controls_matched_rows"],
            {"same_key_domain_version":20,"different_key":0,"different_domain":0,"different_key_version":0})
    def test_invariant_failure(self):
        with self.assertRaises(RuntimeError):
            require(False,"test")

if __name__=="__main__":
    unittest.main()
