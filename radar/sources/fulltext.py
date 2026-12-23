"""Full text of a paper. arXiv: the HTML version when there is one, the PDF otherwise. Elsewhere: the open XML or PDF, if the source names one."""
from __future__ import annotations

import io
import os
import re
import uuid
from urllib.parse import urljoin

import httpx

from ..config import ROOT
from ..db import Fulltext, session_scope
from .apart import TooMuch, read_apart
from .fetch import get

CACHE = ROOT / "data" / "papers"
_ID = re.compile(r"\d{4}\.\d{4,5}")
_NAME = re.compile(r"[a-z]+-[a-z0-9-]{3,60}")
_PARTS = re.compile(r"\b(introduction|methods?|methodology|results|findings|discussion|conclusions?|references)\b", re.I)


class NotOpen(Exception):
    """The paper exists, but its full text cannot be read freely."""


def html_to_text(html: str) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml")
    for tag in soup.select("script, style, nav, header, footer, .ltx_bibliography, .ltx_page_header, .package-alerts"):
        tag.decompose()
    for m in soup.find_all("math"):
        m.replace_with(m.get("alttext") or m.get_text(" "))
    for tr in soup.find_all("tr"):
        cells = [" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])]
        tr.replace_with("\n| " + " | ".join(cells) + " |")
    root = soup.select_one("article") or soup.body or soup
    lines = []
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "figcaption", "table", "li"]):
        if el.name == "p" and el.find_parent(["li", "table", "figcaption"]):
            continue
        if el.name == "table":
            text = "\n".join(l for l in (" ".join(x.split()) for x in el.get_text("\n").splitlines()) if l)
        else:
            text = " ".join(el.get_text(" ").split())
        if text:
            lines.append(("\n## " if el.name.startswith("h") else "") + text)
    return "\n".join(lines)


def pdf_to_text(data: bytes) -> str:
    from pypdf import PdfReader
    return "\n".join((page.extract_text() or "") for page in PdfReader(io.BytesIO(data)).pages[:40])


def xml_to_text(data: bytes) -> str:
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(data, "xml")
    for tag in soup.find_all(["ref-list", "back"]):
        tag.decompose()
    out = []
    for el in (soup.find("article") or soup).find_all(["article-title", "title", "p", "tr"]):
        if el.name == "tr":
            out.append("| " + " | ".join(" ".join(c.get_text(" ").split()) for c in el.find_all(["td", "th"])) + " |")
        elif text := " ".join(el.get_text(" ").split()):
            out.append(("\n## " if el.name == "title" else "") + text)
    return "\n".join(out)


def _is_paper(text: str, title: str) -> bool:
    """A login page or a different document must not pass for the paper."""
    words = [w for w in re.findall(r"\w+", title.lower()) if len(w) > 3]
    start = text[:8000].lower()
    return len(text) >= 8000 and len({m.lower() for m in _PARTS.findall(text)}) >= 3 and sum(w in start for w in words) >= 0.7 * len(words)


def pdf_named_by(page: str, html: bytes) -> str:
    """Publishers name the PDF in a tag on the paper's page, for search engines."""
    from bs4 import BeautifulSoup
    tag = BeautifulSoup(html, "lxml").find("meta", attrs={"name": "citation_pdf_url"})
    return urljoin(page, tag["content"]) if tag and tag.get("content") else ""


def _download_open(links: dict, title: str) -> str:
    osf = re.search(r"/10\.\d+/osf\.io/([a-z0-9]+)", links.get("abs", ""))
    copies = [("xml", lambda: links.get("xml")), ("pdf", lambda: links.get("pdf")), ("pdf", lambda: links.get("abs") and read_apart("pdf-address", links["abs"])),
              ("pdf", lambda: osf and f"https://osf.io/download/{osf[1]}/")]
    for kind, find in copies:
        try:
            text = read_apart(kind, url).replace("\x00", "") if (url := find()) else ""
        except Exception:  # refused, gone, or not a readable file: try the next copy
            continue
        if _is_paper(text, title):
            return text
    raise NotOpen("no open copy of the full text")


def _download(arxiv_id: str) -> str:
    text = ""
    try:
        text = read_apart("html", data=get(f"https://arxiv.org/html/{arxiv_id}", tries=2).content)
    except (httpx.HTTPError, TooMuch):
        pass
    if len(text) < 5000:
        try:
            text = read_apart("pdf", data=get(f"https://arxiv.org/pdf/{arxiv_id}", timeout=60).content)
        except TooMuch as e:
            raise NotOpen(f"the full text cannot be read: {e}") from None
    return text.replace("\x00", "")  # Postgres refuses these


def fetch_fulltext(arxiv_id: str, links: dict | None = None, title: str = "") -> str:
    """From the file on this computer, else from the shared database, else from arXiv or the open copy in `links`."""
    if not (_ID.fullmatch(arxiv_id) or _NAME.fullmatch(arxiv_id)):  # the id becomes a file name and a URL
        raise ValueError(f"not a paper id: {arxiv_id!r}")
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{arxiv_id}.txt"
    if path.exists():
        return path.read_text(encoding="utf-8")
    with session_scope() as s:
        row = s.get(Fulltext, arxiv_id)
    text = row.text if row else _download(arxiv_id) if _ID.fullmatch(arxiv_id) else _download_open(links or {}, title)
    if not row:
        with session_scope() as s:
            s.merge(Fulltext(arxiv_id=arxiv_id, text=text))
    part = path.with_name(f"{arxiv_id}.{uuid.uuid4().hex[:6]}.part")
    part.write_text(text, encoding="utf-8")
    os.replace(part, path)  # nobody reads half a file
    return text
