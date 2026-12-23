"""Run generated code where it can do no harm.

The code is written by a model that has read text from the internet, so it is treated as hostile:
no network, no files from this computer, no privileges, hard limits on memory, CPU, processes and time.
Code goes in through stdin and one JSON document comes back through stdout. There is no fallback to running on the host."""
from __future__ import annotations

import json
import subprocess
import uuid
from dataclasses import dataclass

from .config import Settings, get_settings

MARK = "@@RADAR-RESULT@@"
MAX_OUT = 2_000_000

_RUNNER = f'''
import os, subprocess, sys
code = sys.stdin.buffer.read()
open("/work/run.py", "wb").write(code)
env = {{"PATH": os.environ.get("PATH", ""), "HOME": "/work", "RADAR_OUT": "/work/result.json", "OMP_NUM_THREADS": "2", "PYTHONDONTWRITEBYTECODE": "1",
       "RADAR_SEED": os.environ.get("RADAR_SEED", "1")}}
p = subprocess.run([sys.executable, "/work/run.py"], cwd="/work", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
sys.stdout.write(p.stdout.decode("utf-8", "replace")[-20000:])
if p.returncode == 0 and os.path.exists("/work/result.json"):
    sys.stdout.write("\\n{MARK}\\n" + open("/work/result.json", encoding="utf-8").read({MAX_OUT}))
sys.exit(p.returncode)
'''


class SandboxUnavailable(RuntimeError):
    pass


@dataclass
class Run:
    ok: bool
    result: dict | None
    log: str


def docker_command(name: str, s: Settings, seed: int = 1) -> list[str]:
    return ["docker", "run", "--rm", "-i", "--name", name, "--pull", "never",
            "--network", "none", "--read-only", "--tmpfs", "/work:rw,size=128m,mode=1777", "--tmpfs", "/tmp:rw,size=64m,mode=1777",
            "--memory", s.sandbox_memory, "--memory-swap", s.sandbox_memory, "--cpus", s.sandbox_cpus, "--pids-limit", "128",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534", "--workdir", "/work", "--env", f"RADAR_SEED={int(seed)}",
            s.sandbox_image, "python3", "-I", "-c", _RUNNER]


def available(s: Settings | None = None) -> str | None:
    """None when ready, otherwise a sentence saying what is missing."""
    s = s or get_settings()
    try:
        r = subprocess.run(["docker", "image", "inspect", "--format", "ok", s.sandbox_image], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return "Docker is not running. Start Docker Desktop."
    if r.returncode == 0:
        return None
    if "No such image" in r.stderr or "not found" in r.stderr.lower():
        return "The sandbox image is missing. Build it with: docker build -t radar-sandbox -f deploy/sandbox.Dockerfile deploy"
    return "Docker is not running. Start Docker Desktop."


def run_code(code: str, s: Settings | None = None, seed: int = 1) -> Run:
    s = s or get_settings()
    if problem := available(s):
        raise SandboxUnavailable(problem)
    name = f"radar-{uuid.uuid4().hex[:12]}"
    try:
        p = subprocess.run(docker_command(name, s, seed), input=code.encode("utf-8"), capture_output=True, timeout=s.sandbox_timeout)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
        return Run(False, None, f"stopped after {s.sandbox_timeout} seconds")
    out = p.stdout.decode("utf-8", "replace")
    log, _, tail = out.partition(MARK)
    log = (log + p.stderr.decode("utf-8", "replace")).strip()[-8000:]
    if p.returncode == 137:
        log += "\nstopped: it used more memory than allowed"
    if p.returncode != 0:
        return Run(False, None, log or f"exit code {p.returncode}")
    if not tail:
        return Run(False, None, log + "\nthe script finished without writing result.json")
    try:
        return Run(True, json.loads(tail), log)
    except json.JSONDecodeError as e:
        return Run(False, None, f"{log}\nresult.json is not valid JSON: {e}")
