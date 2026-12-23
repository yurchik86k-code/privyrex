"""Validate three final profiles and build a publication-ready bundle, no upload."""
import argparse
import csv
import json
from pathlib import Path
import shutil
import uuid

from benchmark import ROOT, summarize, validate_runs
from design import hashes, digest
from worker import VERSIONS

REQUIRED = ("quality", "performance-100", "performance-1000")
SCOPES = ("binary_all", "typed_common", "typed_all")
HARDWARE = ("platform", "cpu", "logical_cpus", "physical_cpus", "total_ram_gib")

def aggregate(rows, scope):
    tp, fp, fn = (sum(r["scores"][scope][k] for r in rows) for k in ("tp", "fp", "fn"))
    return {"tp":tp, "fp":fp, "fn":fn, "precision":tp/(tp+fp) if tp+fp else None,
            "recall":tp/(tp+fn) if tp+fn else None,
            "f1":2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None}

def fmt(value):
    return "N/A" if value is None else f"{value:.6g}" if isinstance(value,float) else str(value)

def table(fields, rows):
    return "\n".join(["| "+" | ".join(fields)+" |", "| "+" | ".join("---" for _ in fields)+" |"]
                     + ["| "+" | ".join(fmt(x) for x in row)+" |" for row in rows])

def load_reports(paths):
    reports = {}
    source = hashes(ROOT)
    stack = hardware = None
    for profile, path in zip(REQUIRED, paths, strict=True):
        data = json.loads(path.read_text(encoding="utf-8"))
        m, runs = data["metadata"], data["runs"]
        if m["status"] != "PASS" or m["profile"] != profile or m["source_hashes"] != source or m["kit_sha256"] != digest(source):
            raise ValueError(f"{profile}: incomplete, mismatched source or incorrect profile")
        current_stack = validate_runs(runs, profile)
        for engine, (versions, packages, py) in current_stack.items():
            expected = {"pandas", "psutil", "privyrex"} if engine=="privyrex" else {
                "pandas","psutil","presidio-structured","presidio-analyzer","presidio-anonymizer",
                "en-core-web-sm","spacy","tldextract"}
            if versions != {p:VERSIONS[p] for p in expected} or not py.startswith("3.12."):
                raise ValueError("Wrong engine versions")
        current_hardware = {k:m[k] for k in HARDWARE}
        if stack is not None and stack != current_stack:
            raise ValueError("Resolved packages/interpreters differ across profiles")
        if hardware is not None and hardware != current_hardware:
            raise ValueError("Hardware metadata differs across profiles")
        hardware, stack = current_hardware, current_stack
        summary = summarize(runs, profile)
        if summary != data["summary"]:
            raise ValueError("Report summary does not match raw runs")
        if profile.startswith("performance") and not all(
              r.get("stable_predictions", True) for r in summary):
            raise ValueError("Unstable repeated predictions; report separately before publication")
        reports[profile] = data
    return reports, hardware, stack

def make_text(reports, hardware, stack):
    quality = reports["quality"]["runs"]
    lines = ["# Privyrex 0.5.0b3 vs Presidio Structured 0.0.10",
             "", "Reproducible synthetic structured-data benchmark. This is not a privacy or production-readiness certification.",
             "", "## Configuration",
             "", f"- Platform: {hardware['platform']}",
             f"- CPU: {hardware['cpu']}; logical CPUs: {hardware['logical_cpus']}; RAM: {hardware['total_ram_gib']} GiB.",
             "- Python: "+", ".join(f"{engine} {v[2]}" for engine,v in sorted(stack.items())),
             "- Versions: Privyrex 0.5.0b3; Presidio Structured 0.0.10, analyzer/anonymizer 2.2.366; English spaCy en_core_web_sm 3.8.0.",
             "- Identical inputs per pair; default built-in Privyrex candidates (including header-only), Presidio dominant entity with most_common and English model; all supplied rows requested.",
             "- See [methodology](METHODOLOGY.md), raw JSON and frozen source hashes. Quality runs are single observations of each seeded fixture; five fresh processes per engine/case for performance.",
             "", "## Quality: synthetic-v2 (100 rows per case)",
             "", "Micro counts across six fixture families and two seeds **separately for named and opaque schemas**. Seeds/header variants are correlated, not independent real-world datasets.",
             "N/A is an undefined denominator, not zero. Mixed-language data with an English model is exploratory. No thresholds were tuned on the suite.",
             ""]
    agg = []
    for schema in ("named","opaque"):
        for engine in ("privyrex","presidio"):
            group = [r for r in quality if r["schema"]==schema and r["engine"]==engine]
            for scope in SCOPES:
                v = aggregate(group, scope)
                agg.append([schema,engine,scope,v["tp"],v["fp"],v["fn"],v["precision"],v["recall"],v["f1"]])
    lines += [table(["Schema","Engine","Scope","TP","FP","FN","Precision","Recall","F1"],agg),
              "", "### Binary quality by fixture family", ""]
    detail=[]
    for family in sorted({r["family"] for r in quality}):
        for schema in ("named","opaque"):
            for engine in ("privyrex","presidio"):
                group=[r for r in quality if (r["family"],r["schema"],r["engine"])==(family,schema,engine)]
                v=aggregate(group,"binary_all")
                tn=sum(r["scores"]["true_negative_columns"] for r in group)
                detail.append([family,schema,engine,v["tp"],v["fp"],v["fn"],tn,v["precision"],v["recall"],v["f1"],v["fp"]/(v["fp"]+tn) if v["fp"]+tn else None])
    typed=[]
    for family in sorted({r["family"] for r in quality}):
        for schema in ("named","opaque"):
            for engine in ("privyrex","presidio"):
                group=[r for r in quality if (r["family"],r["schema"],r["engine"])==(family,schema,engine)]
                for scope in ("typed_common","typed_all"):
                    v=aggregate(group,scope)
                    typed.append([family,schema,engine,scope,v["tp"],v["fp"],v["fn"],v["precision"],v["recall"],v["f1"]])
    lines += [table(["Family","Schema","Engine","TP","FP","FN","TN","Precision","Recall","F1","FPR"],detail),
              "", "### Typed quality by fixture family", "",
              table(["Family","Schema","Engine","Scope","TP","FP","FN","Precision","Recall","F1"],typed),
              "", "Per-type results and every predicted column/type are available in quality/report.json. The negative-only family is assessed using false positives and FPR.",
              "", "## Performance: legacy synthetic-v1", "",
              "Elapsed time excludes fixture creation and correctness checks; includes the API operation and output extraction. Time is not at equal recall. RSS is sampled whole-process-tree memory, not operation-only allocation.",
              "Both transformation APIs are checked against the same fixed marker replacement (not discovery-driven).",
              ""]
    speed=[]
    for profile in REQUIRED[1:]:
        for row in reports[profile]["summary"]:
            speed.append([row["rows"],row["schema"],row["stage"],row["engine"],row["repeats"],
                          row["elapsed_seconds_median"],row["elapsed_seconds_min"],row["elapsed_seconds_max"],
                          row["rows_per_second_median"],row["peak_sampled_rss_mib_median"],row["init_seconds_median"],
                          row.get("binary_all_f1"),row.get("typed_common_f1"),row.get("typed_all_f1")])
    lines += [table(["Rows","Schema","Stage","Engine","Runs","Median s","Min s","Max s","Rows/s","Peak RSS MiB median","Init s median","Binary F1","Common typed F1","All typed F1"],speed),
              "", "## Limitations", "",
              "- Six designed families and two seeds are synthetic, not a random sample of production data. More rows do not create independent columns.",
              "- Presidio Structured returns one dominant type per column; Privyrex may return several. Exact typed metrics reflect this API difference. DATE_TIME is not DOB and LOCATION is not postal ADDRESS.",
              "- Neither a no-finding column nor a conflict review queue is a guarantee of non-PII. This benchmark does not test full anonymization, adversarial input, databases, HMAC or regulatory compliance.",
              "- Five repetitions support descriptive statistics, not a confidence claim. Single host, sampled RSS and a specific dependency stack. No cross-machine or speed-at-equal-accuracy claim.",
              "", "## Raw evidence", "",
              *[f"- [{p}: JSON]({p}/report.json) · [CSV]({p}/summary.csv)" for p in REQUIRED],
              "", f"Benchmark source SHA-256 manifest digest: {reports['quality']['metadata']['kit_sha256']}.", ""]
    return "\n".join(lines)

def main():
    p=argparse.ArgumentParser()
    for profile in REQUIRED:
        p.add_argument("--"+profile,type=Path,required=True)
    p.add_argument("--out",type=Path,default=ROOT/"publication")
    a=p.parse_args()
    reports, hardware, stack=load_reports([getattr(a,k.replace("-","_")) for k in REQUIRED])
    output=a.out/("privyrex-b3-"+uuid.uuid4().hex[:10])
    output.mkdir(parents=True)
    for profile,data in reports.items():
        folder=output/profile
        folder.mkdir()
        (folder/"report.json").write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8")
        fields=list(dict.fromkeys(k for r in data["summary"] for k in r))
        with (folder/"summary.csv").open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data["summary"])
    (output/"README.md").write_text(make_text(reports,hardware,stack),encoding="utf-8")
    shutil.copyfile(ROOT/"METHODOLOGY.md",output/"METHODOLOGY.md")
    (output/"source-hashes.json").write_text(json.dumps(hashes(ROOT),indent=2),encoding="utf-8")
    source=output/"benchmark"
    source.mkdir()
    for name in hashes(ROOT):
        dst=source/name; dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,dst)
    if (ROOT/"QA.md").is_file():
        shutil.copyfile(ROOT/"QA.md",source/"QA.md")
    print(f"PRIVYREX PUBLICATION BUNDLE: PASS\n{output}")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
