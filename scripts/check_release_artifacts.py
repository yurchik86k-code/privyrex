"""Validate exact beta distribution content and write cryptographic checksums."""
from email.parser import BytesParser
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import sys
import tarfile
import zipfile

VERSION = "0.5.0b3"
REQUIRED = {"README.md", "LICENSE", "pyproject.toml", "SECURITY.md", "CHANGELOG.md",
            "docs/API.md", "docs/DISCOVERY.md", "docs/THREAT_MODEL.md",
            "docs/QA_v0.5.0b3.md", "docs/RELEASE.md", "examples/custom_detector_demo.py",
            "tests/test_discovery_p1.py", "tests/test_discovery_p2.py",
            "tests/test_discovery_p3.py", "tests/test_discovery_p4.py"}
PACKAGE = {"__init__.py", "engine.py", "policy.py", "transforms.py", "keys.py",
           "errors.py", "discovery.py", "detectors.py", "columnar.py", "parquet.py",
           "postgres.py", "clickhouse.py", "semantic.py", "context.py"}


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def safe_names(names):
    for name in names:
        p = PurePosixPath(name)
        check(not p.is_absolute() and ".." not in p.parts and "\\" not in name,
              "Unsafe distribution archive path")
        check(not any(part.startswith(".venv") or part in {
            ".git", ".privyrex-hotfix-backup", "__pycache__", "release-artifacts",
            ".pytest_cache", ".env", "installation-report.json", "dependency-audit.json"}
            or part.startswith(".env.") or part.startswith("requirements-lock")
            for part in p.parts), "Local or sensitive file included")
        check(p.suffix not in {".key", ".pem", ".pyc", ".parquet", ".zip"}, "Forbidden file type")


def metadata(data):
    m = BytesParser().parsebytes(data)
    check(m["Name"] == "privyrex" and m["Version"] == VERSION, "Wrong name/version")
    check(m["License-Expression"] == "Apache-2.0", "Wrong SPDX license")
    check(m["Requires-Python"] in ("<3.13,>=3.12", ">=3.12,<3.13"), "Wrong Python contract")
    check("all" in m.get_all("Provides-Extra", []), "Missing optional dependency group")


def verify(dist):
    dist = Path(dist)
    files = sorted(p for p in dist.iterdir() if p.is_file())
    wheel = dist / f"privyrex-{VERSION}-py3-none-any.whl"
    sdist = dist / f"privyrex-{VERSION}.tar.gz"
    check(set(files) == {wheel, sdist}, "Expected exactly one beta wheel and sdist")
    with zipfile.ZipFile(wheel) as z:
        names = z.namelist()
        check(z.testzip() is None and len(names) == len(set(names)), "Invalid wheel")
        safe_names(names)
        check({"privyrex/"+n for n in PACKAGE} == {n for n in names if n.startswith("privyrex/") and not n.endswith("/")}, "Unexpected or missing wheel package files")
        info = f"privyrex-{VERSION}.dist-info/"
        check(info+"licenses/LICENSE" in names, "Missing wheel license")
        check(all(n.startswith(("privyrex/", info)) for n in names), "Unexpected wheel content")
        metadata(z.read(info+"METADATA"))
    with tarfile.open(sdist, "r:gz") as z:
        members=z.getmembers()
        names=[m.name for m in members]
        safe_names(names)
        check(all(m.isfile() or m.isdir() for m in members), "Unexpected archive member type")
        base=f"privyrex-{VERSION}/"
        check(all(n.startswith(base) or n==base.rstrip("/") for n in names), "Wrong sdist root")
        check({base+n for n in REQUIRED} <= set(names), "Missing sdist project files")
        check({base+"src/privyrex/"+n for n in PACKAGE} == {m.name for m in members if m.isfile() and m.name.startswith(base+"src/privyrex/")}, "Unexpected or missing sdist package files")
        metadata(z.extractfile(base+"PKG-INFO").read())
        # Candidate artifacts must contain identical executable package code.
        with zipfile.ZipFile(wheel) as w:
            for name in PACKAGE:
                check(z.extractfile(base+"src/privyrex/"+name).read()==w.read("privyrex/"+name),
                      "Wheel/sdist code differs")
    checksums={p.name:sha256(p.read_bytes()).hexdigest() for p in files}
    (dist.parent/"release-checksums.json").write_text(json.dumps(checksums,indent=2)+"\n",encoding="utf-8")
    print("RELEASE ARCHIVE CONTENT + METADATA + SHA256: PASS")
    return wheel


if __name__=="__main__":
    verify(Path(sys.argv[1]))
