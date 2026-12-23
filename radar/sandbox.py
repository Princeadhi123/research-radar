"""Run generated code where it can do no harm.

The code is written by a model that has read text from the internet, so it is treated as hostile:
no network, no files from this computer, no privileges, hard limits on memory, CPU, processes and time.
Code goes in through stdin and one JSON document comes back through stdout. There is no fallback to running on the host."""
from __future__ import annotations

import json
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass

from .config import Settings, get_settings
from .db import printable

MARK = "@@RADAR-RESULT@@"
MAX_OUT = 2_000_000
MAX_BYTES = 9_000_000  # what a script may send at most, also when it goes around the runner below

_RUNNER = f'''
import os, subprocess, sys
code = sys.stdin.buffer.read()
open("/work/run.py", "wb").write(code)
env = {{"PATH": os.environ.get("PATH", ""), "HOME": "/work", "RADAR_OUT": "/work/result.json", "OMP_NUM_THREADS": "2", "PYTHONDONTWRITEBYTECODE": "1",
       "RADAR_SEED": os.environ.get("RADAR_SEED", "1")}}
p = subprocess.run([sys.executable, "/work/run.py"], cwd="/work", env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                   timeout=int(os.environ["RADAR_LIMIT"]))  # so the box also ends when nobody outside is left to stop it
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
    return ["docker", "run", "--rm", "-i", "--name", name, "--pull", "never", "--log-driver", "none",
            "--network", "none", "--read-only", "--tmpfs", "/work:rw,size=128m,mode=1777", "--tmpfs", "/tmp:rw,size=64m,mode=1777",
            "--memory", s.sandbox_memory, "--memory-swap", s.sandbox_memory, "--cpus", s.sandbox_cpus, "--pids-limit", "128",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", "65534:65534", "--workdir", "/work", "--env", f"RADAR_SEED={int(seed)}",
            "--env", f"RADAR_LIMIT={s.sandbox_timeout + 15}",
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


def _talk(cmd: list[str], send: bytes, seconds: float, stop) -> tuple[int | None, bytes, bytes, str]:
    """Run it and keep at most MAX_BYTES of each stream. Returns (exit code, output, errors, why it was stopped)."""
    p, flood, why = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE), threading.Event(), ""
    kept = {p.stdout: bytearray(), p.stderr: bytearray()}

    def read(stream):
        while part := stream.read1(1 << 16):  # go on reading, also when nothing more is kept: Docker cannot stop a box whose output is stuck
            if len(kept[stream]) < MAX_BYTES:
                kept[stream] += part
            else:
                flood.set()

    def write():
        try:
            p.stdin.write(send)
            p.stdin.close()
        except OSError:  # it ended before it had read everything
            pass

    helpers = [threading.Thread(target=f, args=x, daemon=True) for f, x in ((read, (p.stdout,)), (read, (p.stderr,)), (write, ()))]
    for t in helpers:
        t.start()
    end = time.monotonic() + seconds
    while p.poll() is None and not why:
        if flood.wait(0.05):
            why = "stopped: it printed too much"
        elif time.monotonic() > end:
            why = f"stopped after {seconds} seconds"
    if why:
        try:
            stop()
            p.wait(30)
        except subprocess.TimeoutExpired:  # the box also has a limit of its own
            p.kill()
    for t in helpers[:2]:
        t.join(10)
    return p.returncode, bytes(kept[p.stdout]), bytes(kept[p.stderr]), why


def run_code(code: str, s: Settings | None = None, seed: int = 1) -> Run:
    s = s or get_settings()
    if problem := available(s):
        raise SandboxUnavailable(problem)
    name = f"radar-{uuid.uuid4().hex[:12]}"
    kill = lambda: subprocess.run(["docker", "kill", name], capture_output=True, timeout=30)
    ended, out, err, stopped = _talk(docker_command(name, s, seed), code.encode("utf-8", "replace"), s.sandbox_timeout, kill)
    if stopped:
        return Run(False, None, stopped)
    log, _, tail = out.decode("utf-8", "replace").partition(MARK)
    log = printable(log + err.decode("utf-8", "replace")).strip()[-8000:]
    if ended == 137:
        log += "\nstopped: it used more memory than allowed"
    if ended != 0:
        return Run(False, None, log or f"exit code {ended}")
    if not tail:
        return Run(False, None, log + "\nthe script finished without writing result.json")
    try:
        return Run(True, json.loads(tail), log)
    except json.JSONDecodeError as e:
        return Run(False, None, f"{log}\nresult.json is not valid JSON: {e}")
