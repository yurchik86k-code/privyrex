import unittest
from suite import gen, FAMILIES, SEEDS
from design import PROFILES, runs_for, key
from datasets import generate
from benchmark import expected_fixture, summarize, validate_runs
from metrics import evaluate
from make_publication import aggregate

class SuiteTests(unittest.TestCase):
    def test_paired_values(self):
        for f in FAMILIES:
            for seed in SEEDS:
                with self.subTest(f=f, seed=seed):
                    a=gen(f,100,seed,"named"); b=gen(f,100,seed,"opaque")
                    self.assertEqual(a,gen(f,100,seed,"named"))
                    self.assertEqual([list(r.values()) for r in a[1]], [list(r.values()) for r in b[1]])
                    self.assertEqual(list(a[2].values()),list(b[2].values()))
                    self.assertNotEqual(a[-1],b[-1])
                    self.assertNotEqual(a[-1],gen(f,100,seed+1,"named")[-1])

    def test_sparse(self):
        _, rows, truth, _=gen("sparse",100,17,"named")
        for c,k in truth.items():
            if k:
                self.assertEqual(sum(row[c] not in (None,"not available") for row in rows),1)

    def test_legacy_digest(self):
        self.assertEqual(generate(100,42,"named")[-1],
                         "1dc94b5b4db396e698373cdd1d81d76cf90078141330db15b5039001c48fca66")

    def test_negative(self):
        _,_,truth,_=gen("negative",100,17,"named")
        self.assertTrue(all(not v for v in truth.values()))
        result=evaluate(truth,truth)
        self.assertEqual(result["true_negative_columns"],len(truth))
        self.assertIsNone(result["binary_all"]["f1"])

    def test_mixed(self):
        _,_,truth,_=gen("mixed",100,17,"named")
        self.assertTrue(any(len(v)>1 for v in truth.values()))

    def test_matrix(self):
        for profile,n in zip(PROFILES,(20,48,40,40),strict=True):
            runs=list(runs_for(profile))
            self.assertEqual(len(runs),n)
            self.assertEqual(len(set(runs)),n)
            self.assertTrue(all(runs[i][:-1]==runs[i+1][:-1] for i in range(0,n,2)))
            self.assertTrue(all(runs[i][-1]!=runs[i+1][-1] for i in range(0,n,2)))

    def test_report_gate(self):
        # Artificial test records exercise report arithmetic only; never exported.
        records=[]
        for case in runs_for("smoke"):
            c,truth,sha=expected_fixture(case)
            r=dict(zip(("family","schema","stage","rows","seed","repeat","engine"),case))
            r.update(columns=len(c),dataset_sha256=sha,versions={},resolved_packages=[],python="3.12.10",
                     elapsed_seconds=1,init_seconds=0.1,cpu_seconds=0.5,peak_sampled_rss_mib=40,
                     rows_per_second=20,cells_per_second=100,process_wall_seconds=1.5)
            if truth is not None:
                r.update(truth_column_types=truth,predicted_column_types=truth,scores=evaluate(truth,truth))
            else:
                r["verified_equivalent_output"]=True
            records.append(r)
        self.assertEqual(len(summarize(records,"smoke")),20)
        with self.assertRaises(ValueError):
            validate_runs(records[:-1],"smoke")
        with self.assertRaises(ValueError):
            validate_runs(records+[records[0]],"smoke")
        records[0]["dataset_sha256"]="bad"
        with self.assertRaises(ValueError):
            validate_runs(records,"smoke")

    def test_micro_aggregation(self):
        a={"scores":evaluate({"a":["EMAIL"]},{"a":[]})}
        b={"scores":evaluate({"b":["EMAIL"]},{"b":["EMAIL_ADDRESS"]})}
        r=aggregate([a,b],"binary_all")
        self.assertEqual((r["tp"],r["fp"],r["fn"]),(1,0,1))
        self.assertAlmostEqual(r["f1"],2/3)
