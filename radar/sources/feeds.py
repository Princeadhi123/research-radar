"""Where candidates come from. Each function returns plain dicts in one shared shape."""
from __future__ import annotations

import datetime as dt
import re
import xml.etree.ElementTree as ET

from ..weeks import parse_week
from .fetch import get

ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
_CODE = re.compile(r"https?://(?:www\.)?(?:github\.com|gitlab\.com|huggingface\.co)/[\w.\-/]+", re.I)

EDU_TITLE = ["education", "educational", "educators", "student", "students", "tutor", "tutoring", "teacher", "teachers",
             "teaching", "classroom", "learners", "learner", "pedagogical", "pedagogy", "curriculum", "homework", "essay"]


def _clean(s: str | None) -> str:
    return " ".join((s or "").split())


def _shape(arxiv_id: str, title: str, abstract: str, authors: list[str], published: str, **signals) -> dict:
    arxiv_id, title, abstract = re.sub(r"v\d+$", "", arxiv_id), (title or "")[:500], (abstract or "")[:6000]
    code = signals.pop("code_url", None) or next(iter(_CODE.findall(abstract or "")), None)
    return {
        "arxiv_id": arxiv_id, "title": _clean(title), "abstract": _clean(abstract), "authors": authors[:30],
        "published": published[:10],
        "links": {k: v for k, v in {"abs": f"https://arxiv.org/abs/{arxiv_id}", "pdf": f"https://arxiv.org/pdf/{arxiv_id}",
                                    "code": (code or "").rstrip(".") or None, "project": signals.pop("project", None)}.items() if v},
        "signals": signals,
    }


def hugging_face_week(week: str) -> list[dict]:
    """Papers the community put on Hugging Face's daily list that week, with votes and repo stars."""
    parse_week(week)
    rows = get("https://huggingface.co/api/daily_papers", {"week": week, "limit": 100}).json()
    out = []
    for row in rows:
        p = row["paper"]
        out.append(_shape(p["id"], p.get("title", ""), p.get("summary") or row.get("summary", ""),
                          [a.get("name", "") for a in p.get("authors", [])], p.get("publishedAt", ""),
                          code_url=p.get("githubRepo"), project=p.get("projectPage"),
                          upvotes=int(p.get("upvotes") or 0), stars=int(p.get("githubStars") or 0),
                          comments=int(row.get("numComments") or 0), source="huggingface"))
    return out


def parse_arxiv(xml: str) -> list[dict]:
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", ATOM):
        raw = (e.findtext("a:id", "", ATOM)).rsplit("/abs/", 1)
        if len(raw) != 2:
            continue
        comment = _clean(e.findtext("x:comment", "", ATOM))
        out.append(_shape(raw[1], e.findtext("a:title", "", ATOM), e.findtext("a:summary", "", ATOM),
                          [_clean(a.findtext("a:name", "", ATOM)) for a in e.findall("a:author", ATOM)],
                          e.findtext("a:published", "", ATOM), comment=comment,
                          categories=[c.get("term") for c in e.findall("a:category", ATOM)],
                          upvotes=0, stars=0, comments=0, source="arxiv"))
    return out


def arxiv_education_week(week: str) -> list[dict]:
    start, end = parse_week(week)
    titles = " OR ".join(f"ti:{t}" for t in EDU_TITLE)
    span = f"submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    out, page = [], 100
    for offset in range(0, 1000, page):
        batch = parse_arxiv(get("https://export.arxiv.org/api/query", {
            "search_query": f"({titles}) AND {span}", "start": offset, "max_results": page,
            "sortBy": "submittedDate", "sortOrder": "descending"}).text)
        out += batch
        if len(batch) < page:
            break
    return out


def _names(item: dict) -> list[str]:
    """Everything a paper is known by: its id, and its title when that is long enough to be its own."""
    title = re.sub(r"[^a-z0-9]+", "", item["title"].lower())
    return [item["arxiv_id"]] + ([f"title:{title}"] if len(title) > 24 else [])


def merge(*lists: list[dict]) -> list[dict]:
    """The same paper from several sources becomes one row, keeping the stronger signal of each kind. An arXiv copy lends it its number:
    that text is always open."""
    known: dict[str, dict] = {}
    out: list[dict] = []
    for item in (i for lst in lists for i in lst):
        old = next((known[n] for n in _names(item) if n in known), None)
        if old is None:
            out.append(item)
            old = item
        elif old is not item:
            if re.match(r"\d{4}\.", item["arxiv_id"]) and not re.match(r"\d{4}\.", old["arxiv_id"]):
                old["arxiv_id"], old["links"] = item["arxiv_id"], {**old["links"], **item["links"]}
            else:
                old["links"] = {**item["links"], **old["links"]}
            for k, v in item["signals"].items():
                cur = old["signals"].get(k)
                if isinstance(v, list) and isinstance(cur, list):
                    old["signals"][k] = list(dict.fromkeys(cur + v))
                else:
                    old["signals"][k] = max(cur, v) if type(v) is int and type(cur) is int else (cur or v)
        for n in _names(item) + _names(old):
            known[n] = old
    return out


def is_stale(published: str, week: str, days: int = 21) -> bool:
    try:
        return dt.date.fromisoformat(published) < parse_week(week)[0] - dt.timedelta(days=days)
    except ValueError:
        return False
