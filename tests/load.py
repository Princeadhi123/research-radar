"""How many readers can one server process carry?   python tests/load.py [seconds]

Starts the real server on the real database and reads it over kept-open connections from two client processes, the way a reader does:
week page data, a paper, a gap, and a returning visitor's "has it changed?" check. Not part of the test suite."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8799


async def reader(paths, etags, until, waits):
    r, w = await asyncio.open_connection("127.0.0.1", PORT)
    n = i = 0
    while time.perf_counter() < until:
        path = paths[i % len(paths)]
        again = f"If-None-Match: {etags[path]}\r\n" if i % 4 == 3 else ""
        i += 1
        t = time.perf_counter()
        w.write(f"GET {path} HTTP/1.1\r\nHost: x\r\nAccept-Encoding: gzip\r\n{again}\r\n".encode())
        head = await r.readuntil(b"\r\n\r\n")
        status = int(head[9:12])
        size = next((int(l.split(b":")[1]) for l in head.lower().split(b"\r\n") if l.startswith(b"content-length")), 0)
        if size and status != 304:
            await r.readexactly(size)
        assert status in (200, 304), head
        waits.append(time.perf_counter() - t)
        n += 1
    w.close()
    return n


async def client(seconds, paths, etags):
    waits: list[float] = []
    until = time.perf_counter() + seconds
    n = sum(await asyncio.gather(*(reader(paths, etags, until, waits) for _ in range(25))))
    waits.sort()
    print(json.dumps({"n": n, "p50": waits[len(waits) // 2], "p99": waits[int(len(waits) * .99)]}))


def main(seconds: float) -> None:
    server = subprocess.Popen([sys.executable, "-m", "radar.cli", "serve", "--port", str(PORT)], cwd=ROOT)
    try:
        def fetch(path):
            with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", headers={"Accept-Encoding": "gzip"})) as r:
                return r.read(), r.headers.get("ETag")
        for _ in range(60):
            try:
                fetch("/api/health")
                break
            except OSError:
                time.sleep(0.25)
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/data/index.json") as r:
            week = json.load(r)["weeks"][0]["week"]
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/data/{week}/week.json") as r:
            w = json.load(r)
        st = next(s for s in w["streams"] if s["gaps"])
        paths = [f"/data/{week}/week.json", f"/data/{week}/papers/{st['papers'][0]['arxiv_id']}.json", f"/data/{week}/gaps/{st['gaps'][0]['slug']}.json"]
        got = {p: fetch(p) for p in paths}
        files = sum(len(fetch(p)[0]) for p in ("/", "/style.css", "/app.js", "/charts.js", "/how.js", "/machine.js"))
        print("compressed sizes in KB:", {p.rsplit("/", 1)[1][:28]: round(len(b) / 1024, 1) for p, (b, _) in got.items()}, "site files", round(files / 1024, 1))
        args = [sys.executable, __file__, "client", str(seconds), json.dumps(paths), json.dumps({p: e for p, (_, e) in got.items()})]
        procs = [subprocess.Popen(args, stdout=subprocess.PIPE, text=True) for _ in range(2)]
        out = [json.loads(p.communicate(timeout=seconds + 30)[0]) for p in procs]
        total = sum(o["n"] for o in out)
        print(f"{total / seconds:.0f} requests a second from one process, 50 open connections, median {max(o['p50'] for o in out) * 1000:.0f} ms, "
              f"99% under {max(o['p99'] for o in out) * 1000:.0f} ms, no errors")
    finally:
        server.terminate()
        server.wait(10)


if __name__ == "__main__":
    if sys.argv[1:2] == ["client"]:
        asyncio.run(client(float(sys.argv[2]), json.loads(sys.argv[3]), json.loads(sys.argv[4])))
    else:
        main(float(sys.argv[1]) if len(sys.argv) > 1 else 10)
