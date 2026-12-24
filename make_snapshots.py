"""Exports the project as it was just before each change, WITHOUT Git history,
so no version of the agent can look up the real answer.
Usage: python make_snapshots.py path/to/healthchecks snapshots"""
import json, subprocess, sys, pathlib, tarfile, io
repo,out=sys.argv[1],pathlib.Path(sys.argv[2])
reqs=json.loads((pathlib.Path(__file__).parent/"agent_input/change_requests.json").read_text())
for r in reqs:
    d=out/r["id"]
    if d.exists(): print(r["id"],"already there, skipped"); continue
    data=subprocess.run(["git","-C",repo,"archive",r["base_commit"]],capture_output=True,check=True).stdout
    d.mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as t: t.extractall(d,filter="data")
    print(r["id"],"ready:",sum(1 for p in d.rglob("*") if p.is_file()),"files")
