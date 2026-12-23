"""Run exactly one engine in a fresh Python process."""
import argparse
import importlib.metadata as md
import hashlib
import json
import logging
import os
import sys
import time
from pathlib import Path

from datasets import transformation_fixture
from suite import FAMILIES, fixture
from metrics import evaluate

MARKER = "[REDACTED]"
VERSIONS = {"privyrex": "0.5.0b3", "presidio-structured": "0.0.10",
            "presidio-analyzer": "2.2.366", "presidio-anonymizer": "2.2.366",
            "pandas": "2.3.3", "psutil": "7.2.2", "en-core-web-sm": "3.8.0",
            "spacy": "3.8.21", "tldextract": "5.4.0"}


def package_versions(engine):
    required = ["pandas", "psutil", "privyrex"] if engine == "privyrex" else [
        "pandas", "psutil", "presidio-structured", "presidio-analyzer", "presidio-anonymizer",
        "en-core-web-sm", "spacy", "tldextract"]
    actual = {p: md.version(p) for p in required}
    # Fail closed on wrong baseline or comparison target, never quietly compare.
    for p, version in actual.items():
        if VERSIONS[p] != version:
            raise RuntimeError(f"Expected {p}=={VERSIONS[p]}; found {version}")
    return actual


def create_detector(engine, rows):
    if engine == "privyrex":
        from privyrex import PIIScanner
        scanner = PIIScanner(max_rows=rows)
        def scan(frame):
            report = scanner.scan_pandas(frame).to_dict()
            if report["sampled_rows"] != len(frame):
                raise RuntimeError("Privyrex did not scan all supplied rows")
            all_labels = {c["name"]: [f["kind"] for f in c["findings"]]
                          for c in report["columns"]}
            value_labels = {c["name"]: [f["kind"] for f in c["findings"] if f["matches"] > 0]
                            for c in report["columns"]}
            return all_labels, value_labels
        return scan
    # The model must be installed before construction; no model download at runtime.
    import spacy
    if not spacy.util.is_package("en_core_web_sm"):
        raise RuntimeError("Local en_core_web_sm model is required")
    # Presidio email recognizer uses tldextract; use its bundled PSL, not network/cache.
    import tldextract
    tldextract.extract = tldextract.TLDExtract(suffix_list_urls=(), cache_dir=None)
    from presidio_analyzer import AnalyzerEngine
    from presidio_analyzer.nlp_engine import NlpEngineProvider
    from presidio_structured import PandasAnalysisBuilder
    config = {"nlp_engine_name": "spacy",
              "models": [{"lang_code": "en", "model_name": "en_core_web_sm"}]}
    nlp = NlpEngineProvider(nlp_configuration=config).create_engine()
    analyzer = AnalyzerEngine(nlp_engine=nlp, supported_languages=["en"])
    builder = PandasAnalysisBuilder(analyzer=analyzer)
    def scan(frame):
        analysis = builder.generate_analysis(frame, n=len(frame), language="en",
                                             selection_strategy="most_common")
        mapping = analysis.entity_mapping
        if not set(mapping).issubset(frame.columns):
            raise RuntimeError("Unexpected Presidio columns")
        return {c: [mapping[c]] if c in mapping else [] for c in frame.columns}, None
    return scan


def create_transform(engine, columns, selected):
    if engine == "privyrex":
        from privyrex import PrivacyEngine
        policy = {"policy_id": "bench.redact", "version": "1",
                  "columns": {c: {"classification": "pii" if c in selected else "non_pii",
                                  "method": "redact" if c in selected else "keep"}
                              for c in columns}}
        privacy = PrivacyEngine.from_dict(policy)
        return lambda frame: privacy.transform_pandas(frame).data
    from presidio_structured import StructuredEngine, StructuredAnalysis
    from presidio_anonymizer.entities import OperatorConfig
    mapping = StructuredAnalysis(entity_mapping={c: "BENCH_REDACT" for c in selected})
    operators = {"BENCH_REDACT": OperatorConfig("replace", {"new_value": MARKER})}
    structured = StructuredEngine()
    return lambda frame: structured.anonymize(frame.copy(deep=True), mapping, operators=operators)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--engine", choices=["privyrex", "presidio"], required=True)
    parser.add_argument("--stage", choices=["discovery", "transformation"], required=True)
    parser.add_argument("--schema", choices=["named", "opaque"], required=True)
    parser.add_argument("--family", choices=["legacy", *FAMILIES], default="legacy")
    parser.add_argument("--rows", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("Python 3.12 required")
    if args.stage == "transformation" and args.family != "legacy":
        raise RuntimeError("Transformation uses the legacy fixture only")
    logging.disable(logging.CRITICAL)
    # Defense in depth: reject Python socket connections and DNS during workers.
    # This is not a system-level network sandbox.
    def no_network(event, _args):
        if event in {"socket.connect", "socket.getaddrinfo", "socket.gethostbyname",
                     "socket.gethostbyaddr"}:
            raise RuntimeError("Network access disabled in benchmark workers")
    sys.addaudithook(no_network)
    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    start = time.perf_counter()
    versions = package_versions(args.engine)
    import pandas as pd
    import importlib.util
    root = Path(sys.prefix).resolve()
    if sys.prefix == sys.base_prefix:
        raise RuntimeError("Isolated virtual environment required")
    module = "privyrex" if args.engine == "privyrex" else "presidio_structured"
    for name in ("pandas", module):
        spec = importlib.util.find_spec(name)
        if spec is None or spec.origin is None or not Path(spec.origin).resolve().is_relative_to(root):
            raise RuntimeError(f"{name} must be installed inside the virtual environment")
    columns, records, truth, digest = fixture(args.family, args.rows, args.seed, args.schema)
    frame = pd.DataFrame(records, columns=columns, dtype=object)
    # Fixture generation excluded from initialization/operation measurements.
    if args.stage == "transformation":
        cols, clean, selected = transformation_fixture(args.rows, args.seed, args.schema)
        frame = pd.DataFrame(clean, columns=cols, dtype=object)
        digest = hashlib.sha256(json.dumps({"records": clean, "selected": selected, "marker": MARKER}, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    init = time.perf_counter()
    if args.stage == "discovery":
        operate = create_detector(args.engine, args.rows)
    else:
        operate = create_transform(args.engine, cols, selected)
    init_s = time.perf_counter() - init
    before = frame.copy(deep=True)
    # Explicit untimed warm-up on a separate slice.
    operate(frame.iloc[:min(10, len(frame))].copy(deep=True))
    cpu0 = time.process_time()
    t0 = time.perf_counter()
    result = operate(frame)
    elapsed = time.perf_counter() - t0
    cpu_elapsed = time.process_time() - cpu0
    if not frame.equals(before):
        raise RuntimeError("Input modified unexpectedly")
    report = {"engine": args.engine, "stage": args.stage, "schema": args.schema,
              "family": args.family, "rows": len(frame), "columns": len(columns), "seed": args.seed,
              "python": sys.version.split()[0], "cpu_seconds": cpu_elapsed,
              "dataset_sha256": digest, "versions": versions,
              "init_seconds": init_s, "elapsed_seconds": elapsed,
              "rows_per_second": len(frame) / elapsed,
              "cells_per_second": len(frame)*len(columns) / elapsed}
    if args.stage == "discovery":
        predicted, value_only = result
        report["scores"] = evaluate(truth, predicted)
        report["predicted_column_types"] = predicted
        report["truth_column_types"] = truth
        if value_only is not None:
            report["value_evidence_only"] = evaluate(truth, value_only)
        report["configured_language"] = "en" if args.engine == "presidio" else "rule-based"
    else:
        expected = before.copy(deep=True)
        for c in selected:
            expected[c] = MARKER
        if list(result.columns) != list(expected.columns) or not result.equals(expected):
            raise RuntimeError("Transformation output differs from reference")
        report["verified_equivalent_output"] = True
        report["transformed_cells"] = len(frame) * len(selected)
        report["transformed_cells_per_second"] = report["transformed_cells"] / elapsed
    report["worker_wall_seconds"] = time.perf_counter() - start
    report["resolved_packages"] = sorted(f"{d.metadata['Name']}=={d.version}"
                                         for d in md.distributions() if d.metadata["Name"])
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{args.engine} {args.stage} {args.schema}: PASS ({elapsed:.3f}s)")


if __name__ == "__main__":
    main()
