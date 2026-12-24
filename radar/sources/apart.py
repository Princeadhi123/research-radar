"""Open a file that a stranger wrote in a process of its own, with a limit on time and memory.

A few kilobytes of PDF can ask for hours of work or gigabytes of memory. Here that ends one small process, never the worker.
    python -m radar.sources.apart KIND MEMORY [ADDRESS]      the file comes from ADDRESS, or else through stdin; its text goes to stdout"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading

from ..config import ROOT

SECONDS, MEMORY, LONGEST = 150, 1_200_000_000, 5_000_000
_few = threading.BoundedSemaphore(3)  # together they must fit in the memory of the readers


class TooMuch(ValueError):
    """The file could not be read within the limits, or not at all."""


def _without_secrets() -> dict[str, str]:
    """If a file ever takes over that process, it finds no key there. It only needs the database, for the pace that all workers share."""
    return {k: v for k, v in os.environ.items() if k == "RADAR_DATABASE_URL" or not re.match(r"SNOWFLAKE_|RADAR_|POSTGRES_|.*(KEY|TOKEN|PASSWORD|SECRET|_PAT$)", k, re.I)}


def read_apart(kind: str, address: str = "", data: bytes = b"", seconds: float = SECONDS, memory: int = MEMORY) -> str:
    """`kind` is html, pdf, xml, or pdf-address: the PDF that a publisher's page names."""
    with _few:
        try:
            p = subprocess.run([sys.executable, "-m", "radar.sources.apart", kind, str(memory), *([address] if address else [])], input=data, cwd=ROOT, env=_without_secrets(),
                               capture_output=True, timeout=seconds)
        except subprocess.TimeoutExpired:
            raise TooMuch(f"stopped after {seconds:.0f} seconds") from None
    if p.returncode:
        raise TooMuch((p.stderr.decode("utf-8", "replace").strip().splitlines() or [f"stopped with code {p.returncode}"])[-1][:300])
    return p.stdout.decode("utf-8", "replace")


def _limit(memory: int) -> None:
    try:
        import resource
    except ImportError:  # Windows has no such limit; the server does
        return
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    try:
        with open("/proc/self/oom_score_adj", "w") as f:  # if the memory runs out anyway, this process goes first
            f.write("1000")
    except OSError:
        pass


if __name__ == "__main__":
    _limit(int(sys.argv[2]))
    from . import fulltext
    from .fetch import get_open
    kind, address = sys.argv[1], (sys.argv[3:] or [""])[0]
    data = get_open(address) if address else sys.stdin.buffer.read()
    text = {"html": lambda d: fulltext.html_to_text(d.decode("utf-8", "replace")), "pdf": fulltext.pdf_to_text, "xml": fulltext.xml_to_text,
            "pdf-address": lambda d: fulltext.pdf_named_by(address, d)}[kind](data)
    sys.stdout.buffer.write(text[:LONGEST].encode("utf-8", "replace"))
