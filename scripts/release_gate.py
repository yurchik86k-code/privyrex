"""Build, validate, install and audit a local pre-release; never upload anything."""
import importlib.metadata
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid
import venv

from check_release_artifacts import verify, VERSION

ROOT=Path(__file__).resolve().parents[1]
PUBLIC_INDEX="https://pypi.org/simple"


def run(args, *, cwd=ROOT, env=None):
    subprocess.run([str(a) for a in args],cwd=cwd,env=env,check=True)


def python_for(path):
    return path/("Scripts/python.exe" if os.name=="nt" else "bin/python")


def main():
    if sys.version_info[:2]!=(3,12) or importlib.metadata.version("privyrex")!=VERSION:
        raise SystemExit("Run local QA first using the candidate Python 3.12 venv.")
    # Snapshot actual dependencies in the runtime/test venv, not global Python.
    import pandas, pyarrow, polars, psutil, psycopg, clickhouse_connect, pytest
    env={k:v for k,v in os.environ.items() if not k.upper().startswith("PIP_")}
    env.update(PIP_CONFIG_FILE=os.devnull,PIP_INDEX_URL=PUBLIC_INDEX,PIP_NO_CACHE_DIR="1")
    run([sys.executable,"-m","pip","check"],env=env)
    output=ROOT/"release-artifacts"/("qa-"+uuid.uuid4().hex[:12])
    output.mkdir(parents=True)
    snapshot=subprocess.check_output([sys.executable,"-m","pip","freeze","--exclude-editable"],env=env,text=True)
    dependencies=[]
    for raw in snapshot.splitlines():
        if not raw.strip():
            continue
        if not re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9.!+_-]+",raw):
            raise SystemExit("Non-index dependency in runtime snapshot. Use a fresh public-PyPI venv.")
        if raw.split("==",1)[0].lower().replace("_","-")!="privyrex":
            dependencies.append(raw)
    inventory=output/"audit-requirements.txt"
    inventory.write_text("\n".join(sorted(dependencies,key=str.lower))+"\n",encoding="ascii")
    print("Release QA output:",output,flush=True)
    with tempfile.TemporaryDirectory(prefix="privyrex-release-") as tmp:
        tool_path=Path(tmp)/"tools"
        venv.EnvBuilder(with_pip=True).create(tool_path)
        tool=python_for(tool_path)
        run([tool,"-m","pip","install","--index-url",PUBLIC_INDEX,"-r",ROOT/"requirements-release.txt"],env=env)
        dist=output/"dist"
        # Default build builds wheel from sdist; metadata must match both.
        run([tool,"-m","build","--outdir",dist],env=env)
        run([tool,"-m","twine","check","--strict",*sorted(dist.iterdir())],env=env)
        wheel=verify(dist)
        smoke_path=Path(tmp)/"wheel"
        venv.EnvBuilder(with_pip=True).create(smoke_path)
        smoke=python_for(smoke_path)
        run([smoke,"-m","pip","install","--index-url",PUBLIC_INDEX,wheel],env=env,cwd=tmp)
        run([smoke,"-m","pip","check"],env=env,cwd=tmp)
        run([smoke,"-I","-c",f"""
import sys
import privyrex
from privyrex import PrivacyEngine
assert privyrex.__version__ == {VERSION!r}
assert 'pandas' not in sys.modules and 'clickhouse_connect' not in sys.modules
p=PrivacyEngine.from_dict({{'policy_id':'wheel.smoke','version':'1','columns':{{'x':{{'classification':'pii','method':'suppress'}}}}}})
assert p.transform_records([{{'x':'synthetic'}}]).data==[{{'x':None}}]
print('ISOLATED INSTALLED WHEEL: PASS')
"""],env=env,cwd=tmp)
        # Run the P3/P4 context/custom-detector demo against the installed wheel,
        # not an editable checkout or PYTHONPATH.
        run([smoke,"-I",ROOT/"examples/custom_detector_demo.py"],env=env,cwd=tmp)
        # Audit the exact installed runtime/test dependency snapshot, excluding
        # the unpublished editable project; do not re-resolve or download it.
        run([tool,"-m","pip_audit","--strict","--no-deps","--disable-pip",
             "-r",inventory,"--format","json","-o",output/"dependency-audit.json"],env=env)
        print("DEPENDENCY ADVISORY CHECK: PASS",flush=True)
    print("PRIVYREX PUBLIC BETA RELEASE GATE: PASS")
    print("Nothing uploaded. Review the artifacts and remaining release checklist.")


if __name__=="__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        raise SystemExit("RELEASE GATE BLOCKED: inspect failed step; do not publish.")
