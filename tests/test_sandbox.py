"""Runs only when Docker and the sandbox image are there."""
from dataclasses import replace

import pytest

from radar import sandbox
from radar.config import get_settings

SETTINGS = replace(get_settings(), sandbox_timeout=20, sandbox_memory="256m")
live = pytest.mark.skipif(sandbox.available(SETTINGS) is not None, reason=str(sandbox.available(SETTINGS)))
WRITE = "import json,os\nopen(os.environ['RADAR_OUT'],'w').write(json.dumps({'v': %s}))\n"


def test_command_locks_everything_down():
    cmd = " ".join(sandbox.docker_command("n", SETTINGS))
    for flag in ("--network none", "--read-only", "--cap-drop ALL", "no-new-privileges", "--user 65534:65534", "--pids-limit", "--memory-swap 256m", "--pull never", "--log-driver none"):
        assert flag in cmd
    assert "-v " not in cmd and "--mount" not in cmd and "docker.sock" not in cmd


@live
def test_result_comes_back():
    r = sandbox.run_code("print('hello')\n" + WRITE % "41+1")
    assert r.ok and r.result == {"v": 42} and "hello" in r.log


@live
def test_no_network_no_writes_no_root():
    r = sandbox.run_code("""
import socket, os
def tried(f):
    try: f(); return 'yes'
    except OSError: return 'no'
net = tried(lambda: socket.create_connection(('1.1.1.1', 53), 3))
disk = tried(lambda: open('/usr/x', 'w'))
""" + WRITE % "[net, disk, os.getuid(), sorted(k for k in os.environ if 'TOKEN' in k)]", SETTINGS)
    assert r.result == {"v": ["no", "no", 65534, []]}


@live
def test_memory_hog_and_crash_are_reported():
    assert not sandbox.run_code("x = bytearray(900_000_000)\nfor i in range(0, len(x), 4096): x[i] = 1\n" + WRITE % 1, SETTINGS).ok
    r = sandbox.run_code("raise ValueError('bad thing')", SETTINGS)
    assert not r.ok and "bad thing" in r.log


@live
def test_endless_script_is_stopped():
    r = sandbox.run_code("while True: pass", replace(SETTINGS, sandbox_timeout=5))
    assert not r.ok and "stopped after 5 seconds" in r.log


@live
def test_each_run_gets_its_own_seed():
    code = "import os\n" + WRITE % "int(os.environ['RADAR_SEED'])"
    assert [sandbox.run_code(code, SETTINGS, seed=s).result["v"] for s in (101, 102)] == [101, 102]


@live
def test_a_flood_of_output_is_cut_off():
    around = "import os\nwhile True: os.write(os.open('/proc/1/fd/1', os.O_WRONLY), b'x' * 1_000_000)"  # past the runner, straight to the worker
    r = sandbox.run_code(around, SETTINGS)
    assert not r.ok and "printed too much" in r.log and len(r.log) < 9_000


@live
def test_the_box_ends_by_itself_when_its_worker_is_gone():
    import subprocess
    import time
    cmd = sandbox.docker_command("radar-test-orphan", replace(SETTINGS, sandbox_timeout=-10))  # its own limit is 15 seconds later
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    p.stdin.write(b"while True: pass")
    p.stdin.close()
    time.sleep(3)
    p.kill()
    seen = lambda: subprocess.run(["docker", "ps", "-q", "--filter", "name=radar-test-orphan"], capture_output=True, text=True).stdout.strip()
    end = time.monotonic() + 25
    while seen() and time.monotonic() < end:
        time.sleep(1)
    assert not seen()
