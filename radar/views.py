"""What readers see, as plain JSON. The API and the static export both use these, so the two can never drift apart."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import joinedload

from . import jury, ranking
from .db import Analysis, Gap, Paper, Search, session_scope
from .pipeline import GONE, KEEP, STREAMS
from .sources.everywhere import SOURCES
from .weeks import parse_week

STREAM_NAMES = {"general": "General AI", "education": "AI in education"}


def lead_chart(charts: list[dict]) -> dict:
    """The week page has room for one chart per paper: the first one that is not a long list."""
    fits = [c for c in charts if c["kind"] == "line" or len({str(p["x"]) for s in c["series"] for p in s["points"]}) <= 8]
    return (fits or charts)[0]


def _weights(p: Paper) -> dict:
    """The parts of the score differ between papers the jury graded and papers ranked by rules."""
    return jury.WEIGHTS if set(p.scores) == set(jury.WEIGHTS) else ranking.WEIGHTS[p.stream]


def _held_back(p: Paper) -> str:
    """What the jury wrote, or the part of the score that cost most."""
    w = _weights(p)
    return p.signals.get("held_back") or max(w, key=lambda k: w[k] * (1 - p.scores[k]))


def _why(result: dict | None) -> dict:
    """Why a result got its verdict: in a sentence or two, and as "2 of 3 parts of the claim"."""
    plain = (result or {}).get("plain")
    return {"because": plain and plain["why"], "agree": plain and [sum(x["agrees"] == "yes" for x in plain["parts"]), len(plain["parts"])]}


def _found_in(p: Paper) -> list[str]:
    """The sources that had this paper, by their short names."""
    return [SOURCES[i][0].split(":")[0] for i in p.signals.get("sources") or [] if i in SOURCES]


def _card(p: Paper) -> dict:
    a = p.analysis.body if p.analysis else None
    b = p.build.result if p.build and p.build.result else None
    return {"arxiv_id": p.arxiv_id, "title": p.title, "stream": p.stream, "place": p.selected, "score": p.score, "scores": p.scores,
            "signals": {k: p.signals.get(k, 0) for k in ("upvotes", "stars", "hn")}, "venue": p.signals.get("venue", ""), "found_in": _found_in(p), "links": p.links, "published": p.published,
            "headline": a and a["headline"], "verdict": b and b["verdict"], "chart": b and lead_chart(b["charts"]),
            "build_status": p.build.status if p.build else "waiting"} | _why(b)


def _gap_card(g: Gap, papers: list[Paper] = ()) -> dict:
    """`papers` are those of its week: the ones it came from are named, so that a list of gaps can say where each started."""
    b, ids = g.body, {e["arxiv_id"] for e in g.body["evidence"]}
    return {"slug": g.slug, "stream": g.stream, "title": b["title"], "question": b["question"], "novelty": b["novelty"],
            "feasibility": b["feasibility"], "impact": b["impact"],
            "from": [{"arxiv_id": p.arxiv_id, "headline": p.analysis.body["headline"]} for p in papers if p.arxiv_id in ids and p.analysis], "piloted": bool(g.study), "drafted": bool(g.draft),
            "verdict": g.study["result"]["verdict"] if g.study else None} | _why(g.study["result"] if g.study else None)


def fields_with_picks(week_name: str) -> int:
    with session_scope() as s:
        return len(set(s.scalars(select(Paper.stream).where(Paper.week == week_name, Paper.selected > 0))))


def index() -> dict:
    with session_scope() as s:
        weeks = list(s.scalars(select(Paper.week).where(Paper.selected > 0).distinct().order_by(Paper.week.desc())))
    return {"weeks": [{"week": w, "from": parse_week(w)[0].isoformat(), "to": parse_week(w)[1].isoformat()} for w in weeks]}


def week(name: str) -> dict | None:
    start, end = parse_week(name)
    with session_scope() as s:
        papers = list(s.scalars(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build))
                                .where(Paper.week == name).order_by(Paper.stream, Paper.rank, Paper.id)))
        gaps = list(s.scalars(select(Gap).where(Gap.week == name)))
        searches = {x.stream: x for x in s.scalars(select(Search).where(Search.week == name))}
    if not papers:
        return None
    top = {p.arxiv_id for p in papers if p.selected}
    gaps = [g for g in gaps if top & {e["arxiv_id"] for e in g.body["evidence"]}]      # a paper that lost its place takes its questions with it; they stay stored
    gaps.sort(key=lambda g: (not g.study, -(g.body["novelty"] + g.body["feasibility"] + g.body["impact"]), g.slug))
    out = []
    for stream in STREAMS:
        mine, search = [p for p in papers if p.stream == stream], searches.get(stream)
        out.append({"id": stream, "name": STREAM_NAMES[stream], "considered": search.papers if search else len(mine),
                    "finalists": sum(bool(p.signals.get("places")) and p.rank <= KEEP for p in mine),      # further down are finalists of an earlier pick
                    "sources": [x | {"top": sum(x["id"] in (p.signals.get("sources") or []) for p in mine if p.selected)} for x in search.sources] if search else [], "jury": search.jury if search else "",
                    "papers": [_card(p) for p in sorted((p for p in mine if p.selected), key=lambda p: p.selected)],
                    "earlier": [_card(p) for p in mine if not p.selected and p.analysis],
                    "passed": [{"arxiv_id": p.arxiv_id, "title": p.title, "score": p.score, "held_back": _held_back(p), "venue": p.signals.get("venue", ""),
                                "url": p.links.get("abs")} for p in mine if not p.selected and not p.analysis and p.rank < GONE][:12],
                    "gaps": [_gap_card(g, papers) for g in gaps if g.stream == stream]})
    return {"week": name, "from": start.isoformat(), "to": end.isoformat(), "streams": out}


def paper(week_name: str, arxiv_id: str) -> dict | None:
    with session_scope() as s:
        p = s.scalar(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build))
                     .where(Paper.week == week_name, Paper.arxiv_id == arxiv_id))
        if p is None or not (p.selected or p.analysis):
            return None
        gaps = [g for g in s.scalars(select(Gap).where(Gap.week == week_name)) if p.selected and any(e["arxiv_id"] == arxiv_id for e in g.body["evidence"])]
    return _card(p) | {"week": p.week, "stream_name": STREAM_NAMES[p.stream], "weights": _weights(p), "why": p.signals.get("why", ""), "places": p.signals.get("places", []), "authors": p.authors,
                       "analysis": p.analysis and p.analysis.body, "analysis_by": p.analysis and p.analysis.author,
                       "build": p.build and {"status": p.build.status, "code": p.build.code, "result": p.build.result or None, "by": p.build.author},
                       "gaps": [_gap_card(g) for g in gaps]}


def gap(slug: str) -> dict | None:
    with session_scope() as s:
        g = s.scalar(select(Gap).where(Gap.slug == slug))
        if g is None:
            return None
        ids = [e["arxiv_id"] for e in g.body["evidence"]]
        known = {p.arxiv_id: p for p in s.scalars(select(Paper).where(Paper.arxiv_id.in_(ids)))}
        here = set(s.scalars(select(Paper.arxiv_id).outerjoin(Analysis).where(Paper.week == g.week, (Paper.selected > 0) | (Analysis.paper_id.is_not(None)))))
    evidence = [e | {"title": known[i].title if i in known else i, "url": known[i].links.get("abs") if i in known else f"https://arxiv.org/abs/{i}", "on_site": i in here}
                for e in g.body["evidence"] for i in [e["arxiv_id"]]]
    return {"slug": g.slug, "week": g.week, "stream": g.stream, "stream_name": STREAM_NAMES[g.stream], "body": g.body | {"evidence": evidence},
            "study": g.study or None, "draft": g.draft, "by": g.author}


def everything():
    """(path, data) for every public document."""
    idx = index()
    yield "index.json", idx
    for w in idx["weeks"]:
        data = week(w["week"])
        yield f"{w['week']}/week.json", data
        for stream in data["streams"]:
            for p in stream["papers"] + stream["earlier"]:
                yield f"{w['week']}/papers/{p['arxiv_id']}.json", paper(w["week"], p["arxiv_id"])
            for g in stream["gaps"]:
                yield f"{w['week']}/gaps/{g['slug']}.json", gap(g["slug"])
