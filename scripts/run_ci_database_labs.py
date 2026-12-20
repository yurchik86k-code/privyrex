"""Disposable synthetic DB labs for Linux GitHub-hosted runners only."""
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]


def docker(*args, env=None, capture=False):
    result=subprocess.run(["docker",*args],env=env,check=True,text=True,
                          stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def run_lab(kind):
    suffix=uuid.uuid4().hex[:12]
    name=f"privyrex-ci-{kind}-{suffix}"
    pw=secrets.token_hex(32)
    child=os.environ.copy()
    label=f"privyrex.qa={suffix}"
    if kind=="pg":
        image="postgres:17-alpine"
        db="privyrex_lab_"+suffix
        child["POSTGRES_PASSWORD"]=pw
        args=["--memory","384m","--memory-swap","384m","--cpus","1",
              "--pids-limit","128","--tmpfs","/var/lib/postgresql/data:rw,size=192m",
              "--publish","127.0.0.1::5432","--env","POSTGRES_PASSWORD","--env","POSTGRES_DB="+db]
        portname="5432/tcp"
    else:
        image="clickhouse/clickhouse-server:25.8"
        db="privyrex_ch_lab_"+suffix
        child["CLICKHOUSE_PASSWORD"]=pw
        config=ROOT/"scripts/clickhouse-lab-config.xml"
        args=["--memory","1280m","--memory-swap","1280m","--cpus","1","--pids-limit","512",
              "--ulimit","nofile=262144:262144","--tmpfs","/var/lib/clickhouse:rw,size=512m",
              "--tmpfs","/var/log/clickhouse-server:rw,size=64m",
              "--mount",f"type=bind,source={config},target=/etc/clickhouse-server/config.d/privyrex-qa.xml,readonly",
              "--publish","127.0.0.1::8123","--env","CLICKHOUSE_PASSWORD",
              "--env","CLICKHOUSE_USER=prx_lab_admin","--env","CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT=1",
              "--env","CLICKHOUSE_DB="+db]
        portname="8123/tcp"
    docker("pull",image)
    image_id=docker("image","inspect",image,"--format","{{.Id}}",capture=True)
    if not re.fullmatch(r"sha256:[a-f0-9]{64}",image_id):
        raise RuntimeError("Unexpected lab image ID")
    print("CI isolated lab:",name,image_id,flush=True)
    container=None
    try:
        container=docker("run","--pull=never","--detach","--rm","--name",name,
                         "--label",label,*args,image_id,env=child,capture=True)
        if not re.fullmatch(r"[a-f0-9]{64}",container):
            raise RuntimeError("Unexpected lab container ID")
        mapping=docker("port",container,portname,capture=True)
        match=re.fullmatch(r"127\.0\.0\.1:(\d+)",mapping)
        if not match:
            raise RuntimeError("Unexpected lab port")
        port=int(match.group(1))
        ready=False
        for _ in range(60):
            if kind=="pg":
                result=subprocess.run(["docker","exec",container,"pg_isready","-h","127.0.0.1","-U","postgres","-d",db],
                                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                ready=result.returncode==0
            else:
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/ping",timeout=2) as response:
                        ready=response.read().strip()==b"Ok."
                except OSError:
                    ready=False
            if ready:
                break
            time.sleep(2)
        if not ready:
            raise RuntimeError("Disposable DB did not become ready")
        if kind=="pg":
            child["PRX_LAB_DSN"]=f"postgresql://postgres:{pw}@127.0.0.1:{port}/{db}?sslmode=disable"
            child["PRX_LAB_CONFIRM"]="ephemeral-local-only"
            demo="postgres_demo.py"
        else:
            child["PRX_CH_LAB_ADMIN"]=json.dumps(dict(host="127.0.0.1",port=port,username="prx_lab_admin",password=pw,secure=False))
            child["PRX_CH_LAB_MARKER"]=db
            child["PRX_CH_LAB_CONFIRM"]="ephemeral-local-only"
            demo="clickhouse_demo.py"
        subprocess.run([sys.executable,"-E",str(ROOT/"examples"/demo)],cwd=ROOT,env=child,check=True)
    finally:
        # Stop only the exact container returned by this invocation.
        if container and re.fullmatch(r"[a-f0-9]{64}",container):
            docker("stop","--time","20",container)


if __name__=="__main__":
    if sys.platform!="linux" or os.environ.get("GITHUB_ACTIONS")!="true" or sys.argv[1:]!=["--ci"]:
        raise SystemExit("This runner is for explicitly opted-in Linux CI only; use local PowerShell labs on Windows.")
    import psutil
    if psutil.virtual_memory().available < 3*1024**3:
        raise SystemExit("Insufficient CI memory for disposable lab.")
    run_lab("pg")
    run_lab("ch")
