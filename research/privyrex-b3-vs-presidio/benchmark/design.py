"""Frozen comparison matrix. Changes to this file invalidate prior kit hashes."""
from pathlib import Path
import hashlib
import json
from suite import FAMILIES, SEEDS, SCHEMAS

PROFILES = ("smoke", "quality", "performance-100", "performance-1000")
ENGINES = ("privyrex", "presidio")
ARTIFACTS = ("benchmark.py", "worker.py", "datasets.py", "metrics.py", "suite.py",
             "design.py", "make_publication.py", "requirements/privyrex.txt", "requirements/presidio.txt",
             "README.md", "METHODOLOGY.md", "scripts/Setup-Benchmark.ps1", "scripts/Run-Benchmark.ps1",
             "tests/test_lab.py", "tests/test_suite.py", ".gitignore", "LICENSE")

def matrix(profile):
    if profile not in PROFILES:
        raise ValueError("Unknown profile")
    cases = []
    if profile == "quality":
        for family in FAMILIES:
            for seed in SEEDS:
                for schema in SCHEMAS:
                    cases.append((family, schema, "discovery", 100, seed, 1))
    else:
        rows = 1000 if profile == "performance-1000" else 100
        repeats = 1 if profile == "smoke" else 5
        for schema in SCHEMAS:
            for stage in ("discovery", "transformation"):
                for rep in range(1, repeats+1):
                    cases.append(("legacy", schema, stage, rows, 42, rep))
        if profile == "smoke":
            # Real API compatibility check on all new fixture families (incl. Unicode headers).
            # Only 20 rows, no publication metrics.
            for family in FAMILIES:
                cases.append((family, "named", "discovery", 20, SEEDS[0], 1))
    return cases

def runs_for(profile):
    for i, case in enumerate(matrix(profile)):
        # Counterbalance engine order over cases as well as repetitions.
        for engine in (ENGINES if i%2 == 0 else ENGINES[::-1]):
            yield (*case, engine)

def key(record):
    return tuple(record[k] for k in ("family", "schema", "stage", "rows", "seed", "repeat", "engine"))

def hashes(root):
    return {name: hashlib.sha256((Path(root)/name).read_bytes()).hexdigest() for name in ARTIFACTS}

def digest(hashes):
    return hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",",":")).encode()).hexdigest()
