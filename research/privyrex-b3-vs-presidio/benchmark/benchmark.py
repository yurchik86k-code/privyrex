"""Sequential benchmark controller. Requires psutil; no database or network calls."""
import argparse
import csv
import datetime as dt
import html
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import uuid

import psutil
from design import PROFILES, runs_for, key, hashes, digest
from suite import fixture
from datasets import transformation_fixture
from metrics import evaluate
import hashlib, math

ROOT = Path(__file__).resolve().parent
GIB = 1024 ** 3


def terminate(proc):
    try:
        children = psutil.Process(proc.pid).children(recursive=True)
    except psutil.Error:
        children = []
    for child in reversed(children):
        try:
            child.kill()
        except psutil.Error:
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass
    proc.wait()


def launch(python, args, folder, sequence, min_available, max_rss, timeout):
    prefix = folder / f"worker-{sequence:03d}"
    out = prefix.with_suffix(".json")
    log = prefix.with_suffix(".log")
    if psutil.virtual_memory().available < min_available * GIB:
        raise RuntimeError("Insufficient available RAM before worker. Close other applications.")
    cmd = [str(python.absolute()), "-E", "-s", str(ROOT / "worker.py"), *args, "--out", str(out)]
    start = time.monotonic()
    peak = 0
    min_ram = psutil.virtual_memory().available
    env = os.environ.copy()
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS",
                 "NUMEXPR_NUM_THREADS"):
        env[name] = "1"
    # No inherited Python path, no shell and no caller-provided input data.
    with log.open("w", encoding="utf-8") as handle:
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT, env=env)
        try:
            watched = psutil.Process(proc.pid)
            while proc.poll() is None:
                available = psutil.virtual_memory().available
                min_ram = min(min_ram, available)
                try:
                    rss = watched.memory_info().rss
                    for child in watched.children(recursive=True):
                        try:
                            rss += child.memory_info().rss
                        except psutil.Error:
                            pass
                    peak = max(peak, rss)
                except psutil.Error:
                    pass
                if available < 1.5 * GIB:
                    raise RuntimeError("Guard stopped worker: available system RAM below 1.5 GiB")
                if peak > max_rss * GIB:
                    raise RuntimeError("Guard stopped worker: sampled worker RSS above cap")
                if time.monotonic() - start > timeout:
                    raise RuntimeError("Guard stopped worker: timeout")
                time.sleep(0.05)
            if proc.returncode != 0 or not out.exists():
                raise RuntimeError(f"Worker failed ({proc.returncode}); inspect {log.name}")
        finally:
            if proc.poll() is None:
                terminate(proc)
    result = json.loads(out.read_text(encoding="utf-8"))
    result["peak_sampled_rss_mib"] = round(peak / 1024**2, 2)
    result["min_sampled_system_available_gib"] = round(min_ram / GIB, 3)
    result["process_wall_seconds"] = time.monotonic() - start
    result["rss_sample_interval_seconds"] = 0.05
    out.unlink()  # Only the newly generated temporary worker result; captured in parent report.
    return result


def expected_fixture(case):
    family, schema, stage, rows, seed, _, _ = case
    if stage == "discovery":
        columns, _, truth, sha = fixture(family, rows, seed, schema)
        return columns, truth, sha
    columns, records, selected = transformation_fixture(rows, seed, schema)
    payload = {"records": records, "selected": selected, "marker": "[REDACTED]"}
    sha = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                  separators=(",", ":")).encode("utf-8")).hexdigest()
    return columns, None, sha


def validate_runs(results, profile):
    expected = list(runs_for(profile))
    actual = [key(r) for r in results]
    if actual != expected:
        raise ValueError("Incomplete or duplicated experiment matrix")
    stacks = {}
    for r in results:
        columns, truth, sha = expected_fixture(key(r))
        if r["columns"] != len(columns) or r["dataset_sha256"] != sha:
            raise ValueError("Unexpected dataset or digest")
        stack = (r["versions"], r["resolved_packages"], r["python"])
        if r["engine"] in stacks and stacks[r["engine"]] != stack:
            raise ValueError("Environment changed during experiment")
        stacks[r["engine"]] = stack
        for field in ("elapsed_seconds","init_seconds","cpu_seconds",
                      "peak_sampled_rss_mib","rows_per_second","cells_per_second",
                      "process_wall_seconds"):
            if not isinstance(r[field], (int,float)) or not math.isfinite(r[field]) or r[field] < 0:
                raise ValueError("Invalid measurement")
        if r["elapsed_seconds"] <= 0 or r["peak_sampled_rss_mib"] <= 0:
            raise ValueError("Missing timing or RSS")
        if truth is not None:
            if r["truth_column_types"] != truth or r["scores"] != evaluate(truth, r["predicted_column_types"]):
                raise ValueError("Discovery metric or truth mismatch")
        elif r.get("verified_equivalent_output") is not True:
            raise ValueError("Transformation output not verified")
    return stacks


def summarize(results, profile):
    validate_runs(results, profile)
    groups = {}
    for record in results:
        group = (record["family"], record["schema"], record["stage"],
                 record["rows"], record["seed"], record["engine"])
        groups.setdefault(group, []).append(record)
    output = []
    for (family, schema, stage, rows, seed, engine), items in sorted(groups.items()):
        row = {"family": family, "schema": schema, "stage": stage, "engine": engine,
               "rows": rows, "seed": seed, "columns": items[0]["columns"],
               "dataset_sha256": items[0]["dataset_sha256"], "repeats": len(items)}
        for field in ("elapsed_seconds", "rows_per_second", "cells_per_second", "cpu_seconds",
                      "init_seconds", "process_wall_seconds", "peak_sampled_rss_mib"):
            row[field+"_median"] = statistics.median(x[field] for x in items)
        row["elapsed_seconds_min"] = min(x["elapsed_seconds"] for x in items)
        row["elapsed_seconds_max"] = max(x["elapsed_seconds"] for x in items)
        if stage == "discovery":
            stable = all(x["predicted_column_types"] ==
                         items[0]["predicted_column_types"] for x in items)
            row["stable_predictions"] = stable if len(items) > 1 else None
            for scope in ("binary_all", "typed_common", "typed_all"):
                for metric in ("precision", "recall", "f1", "tp", "fp", "fn"):
                    row[f"{scope}_{metric}"] = (items[0]["scores"][scope][metric]
                                               if stable else None)
            row["tn_columns"] = items[0]["scores"]["true_negative_columns"] if stable else None
        else:
            row["verified_equivalent_output"] = True
        output.append(row)
    return output


def save_reports(folder, metadata, results, summary):
    (folder / "report.json").write_text(json.dumps({"metadata": metadata, "runs": results,
                                                    "summary": summary}, indent=2,
                                                    ensure_ascii=False), encoding="utf-8")
    fields = list(dict.fromkeys(k for row in summary for k in row))
    with (folder / "summary.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(summary)
    view_fields = ["family", "seed", "schema", "stage", "engine", "rows", "elapsed_seconds_median",
                   "rows_per_second_median", "peak_sampled_rss_mib_median",
                   "binary_all_precision", "binary_all_recall", "binary_all_f1",
                   "typed_common_precision", "typed_common_recall", "typed_common_f1", "typed_all_f1", "tn_columns",
                   "stable_predictions", "verified_equivalent_output"]
    def cell(item):
        if item is None:
            return "—"
        if isinstance(item, float):
            return f"{item:.4f}"
        return html.escape(str(item))
    head = "".join(f"<th>{html.escape(f)}</th>" for f in view_fields)
    body = "".join("<tr>" + "".join(f"<td>{cell(row.get(f))}</td>" for f in view_fields)
                   + "</tr>" for row in summary)
    detail = html.escape(json.dumps(metadata, indent=2, ensure_ascii=False))
    (folder / "report.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
        '<title>Privyrex Benchmark Lab</title><style>body{font:15px system-ui;margin:24px;color:#152238;background:#f8fafc}'
        'h1{color:#0f766e}table{border-collapse:collapse;background:white;font-size:12px}'
        'th,td{border:1px solid #d6e1e7;padding:8px;text-align:left}th{background:#e0f2f1}'
        'pre{white-space:pre-wrap}section{overflow-x:auto}p{max-width:100ch}</style>'
        '<h1>Privyrex Benchmark Lab</h1><p><b>Local synthetic benchmark.</b> Not a privacy certification. '
        'Discovery: identical supplied rows, default built-in Privyrex rules versus Presidio Structured with '
        'English spaCy small model. Different prediction granularity/strategies; not a speed claim at equal recall. '
        'Common typed metrics: EMAIL, PHONE, PAYMENT_CARD. RSS includes process tree, sampled every 50 ms. '
        'Transformation: equivalent fixed marker replacement, checked output, including Presidio copy. '
        'Quality observations are not performance estimates. Only five-repeat performance profiles are used for timings.</p><section><table><thead><tr>'
        +head+'</tr></thead><tbody>'+body+'</tbody></table></section><h2>Configuration</h2><pre>'+detail
        +'</pre><p>See report.json for per-run metrics, predictions, per-type errors and package versions.</p></html>',
        encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--privyrex-python", type=Path, required=True)
    parser.add_argument("--presidio-python", type=Path, required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--output", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    if not 30 <= args.timeout <= 3600:
        parser.error("Limits outside safety envelope")
    if sys.version_info[:2] != (3, 12):
        parser.error("Python 3.12 required")
    if (not args.privyrex_python.is_file() or not args.presidio_python.is_file() or
        args.privyrex_python.absolute() == args.presidio_python.absolute()):
        parser.error("Two separate Python executables are required")
    min_available, max_rss = 3.0, 2.5
    folder = args.output / (args.profile+"-"+dt.datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
    folder.mkdir(parents=True)
    source_hashes = hashes(ROOT)
    metadata = {"status": "RUNNING", "profile": args.profile,
                "kit_sha256": digest(source_hashes), "source_hashes": source_hashes,
                "started_utc": dt.datetime.now(dt.UTC).isoformat(),
                "platform": platform.platform(), "cpu": platform.processor() or platform.machine(),
                "logical_cpus": psutil.cpu_count(), "physical_cpus": psutil.cpu_count(logical=False),
                "total_ram_gib": round(psutil.virtual_memory().total/GIB, 2),
                "min_available_gib": min_available, "max_rss_gib": max_rss,
                "timeout_seconds": args.timeout,
                "runtime_mode": "one fresh worker at a time; counterbalanced order; 10-row warmup",
                "model": "en_core_web_sm 3.8.0, en, most_common, bundled PSL",
                "python": platform.python_version(),
                "quality_unit": "column/type pairs; binary_all separately"}
    results = []
    plan = list(runs_for(args.profile))
    try:
        for family, schema, stage, rows, seed, rep, engine in plan:
            python = args.privyrex_python if engine == "privyrex" else args.presidio_python
            print(f"{len(results)+1}/{len(plan)} {family}/{schema}/{stage}/{engine} rows={rows} seed={seed} repeat={rep}", flush=True)
            result = launch(python, ["--engine", engine, "--stage", stage, "--family", family,
                                     "--schema", schema, "--rows", str(rows),
                                     "--seed", str(seed)], folder, len(results)+1,
                            min_available, max_rss, args.timeout)
            result["repeat"] = rep
            results.append(result)
            (folder/"checkpoint.json").write_text(json.dumps(
                {"metadata": metadata, "runs": results}, indent=2), encoding="utf-8")
            print(f"  PASS: {result['elapsed_seconds']:.3f}s", flush=True)
        if hashes(ROOT) != source_hashes:
            raise RuntimeError("Benchmark source changed during experiment")
        summary = summarize(results, args.profile)
        metadata["finished_utc"] = dt.datetime.now(dt.UTC).isoformat()
        metadata["status"] = "PASS"
        save_reports(folder, metadata, results, summary)
        (folder/"checkpoint.json").unlink(missing_ok=True)
    except (Exception, KeyboardInterrupt) as exc:
        metadata["status"] = "INCOMPLETE"
        metadata["reason"] = str(exc) or type(exc).__name__
        (folder/"incomplete.json").write_text(json.dumps(
            {"metadata": metadata, "runs": results}, indent=2), encoding="utf-8")
        print(f"BENCHMARK INCOMPLETE: {metadata['reason']}\n{folder}", file=sys.stderr)
        return 1
    print(f"PRIVYREX BENCHMARK LAB: PASS\nReports: {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
