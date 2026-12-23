import unittest
from datasets import generate, transformation_fixture
from metrics import evaluate, score
from benchmark import summarize

class FixtureTests(unittest.TestCase):
    def test_repeatability(self):
        a = generate(100, 42, "named")
        self.assertEqual(a, generate(100, 42, "named"))
        self.assertNotEqual(a[-1], generate(100, 43, "named")[-1])
        b = generate(100, 42, "opaque")
        self.assertNotEqual(a[-1], b[-1])
        self.assertEqual([list(x.values()) for x in a[1]],
                         [list(x.values()) for x in b[1]])
        self.assertEqual(list(a[2].values()), list(b[2].values()))
    def test_rare(self):
        c, rows, truth, digest = generate(100, 42, "named")
        self.assertEqual(sum("@example.org" in row["rare_contact"] for row in rows), 1)
        self.assertEqual(truth["rare_contact"], ["EMAIL"])
    def test_transformation(self):
        c, rows, selected = transformation_fixture(100, 42, "named")
        self.assertEqual(len(selected), 3)
        self.assertTrue(all(isinstance(v, str) and v for row in rows for k,v in row.items() if k in selected))
    def test_scores(self):
        s = score({1,2,3}, {2,3,4})
        self.assertEqual((s["tp"],s["fp"],s["fn"]), (2,1,1))
        self.assertAlmostEqual(s["f1"], 2/3)
        self.assertIsNone(score(set(),set())["f1"])
        self.assertEqual(score({1},set())["f1"], 0)
    def test_column_vs_type(self):
        s = evaluate({"a":["EMAIL"],"b":[],"c":["ADDRESS"]},
                     {"a":["EMAIL_ADDRESS"],"b":["PHONE_NUMBER"],"c":["LOCATION"]})
        self.assertEqual(s["binary_all"]["tp"],2)
        self.assertEqual(s["typed_common"]["tp"],1)
        self.assertEqual(s["typed_common"]["fp"],1)
        self.assertEqual(s["typed_all"]["fn"],1)
    def test_multiple_labels(self):
        s = evaluate({"a":["EMAIL"]}, {"a":["EMAIL_ADDRESS","URL"]})
        self.assertEqual(s["typed_all"]["fp"],1)
        self.assertEqual(s["binary_all"]["fp"],0)
    def test_missing_schema(self):
        with self.assertRaises(ValueError):
            evaluate({"a":["EMAIL"]},{})
    def test_incomplete_group(self):
        with self.assertRaises(ValueError):
            summarize([], "smoke")

if __name__ == "__main__":
    unittest.main()
