"""Altare Python 3.11 install/build entry point; run from repository root."""
import os
from pathlib import Path
import subprocess
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[2]


def run(*args, **kwargs):
    subprocess.run(args, check=True, cwd=ROOT, **kwargs)


dependencies = {"nodeenv==1.9.1"}
for service in ("backend-web", "websocket", "scheduler"):
    with (ROOT / service / "pyproject.toml").open("rb") as handle:
        dependencies.update(tomllib.load(handle)["project"]["dependencies"])
requirements = ROOT / "deploy/altare/requirements.generated.txt"
requirements.write_text("\n".join(sorted(dependencies)) + "\n", encoding="utf-8")
run(sys.executable, "-m", "pip", "install", "-r", str(requirements))
node_dir = ROOT / ".altare-node"
if not (node_dir / "bin/node").exists():
    run(sys.executable, "-m", "nodeenv", "--node=22.16.0", str(node_dir))
os.environ["PATH"] = str(node_dir / "bin") + os.pathsep + os.environ["PATH"]
run("npm", "ci", "--prefix", "frontend")
run("npm", "run", "build", "--prefix", "frontend")
run(sys.executable, "-m", "playwright", "install", "--with-deps", "chromium")
run(sys.executable, "-m", "patchright", "install", "chromium")
