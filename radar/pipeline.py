"""The weekly run, cut into jobs that many workers can do at once.

  discover (one per stream)  ->  analyse (one per picked paper)  ->  build (one per paper)
                                         `-- when a stream's papers are all read and built -->  gaps  ->  pilot (one per gap)
"""
from __future__ import annotations

import json
import logging
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from . import evidence, jury, prompts, queue, ranking, sandbox
from .config import get_settings
from .contracts import AnalysisBody, BuildResult, GapBody, Plain
from .db import Analysis, Build, Gap, Paper, Search, printable, session_scope
from .llm.client import ModelUnavailable, ask, get_provider
from .sources import everywhere
from .sources.feeds import names, parse_arxiv
from .sources.fetch import get
from .sources.fulltext import NotOpen, fetch_fulltext
from .weeks import parse_week

log = logging.getLogger("radar.pipeline")
STREAMS = ("general", "education")
GONE = 9999  # the rank of a paper that is no longer in the list
KEEP = 25  # how many ranked candidates to store per stream


class Script(BaseModel):
    code: str = Field(description="The complete Python script")


class GapList(BaseModel):
    gaps: list[GapBody] = Field(min_length=1, max_length=4)


SEEDS = range(101, 110)  # the first run, three repeats, and five more when those disagree


class Queries(BaseModel):
    queries: list[str] = Field(min_length=1, max_length=6, description="Keyword searches, 2 to 4 words each, only words that name the topic")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")


def gap_slug(week: str, stream: str, title: str) -> str:
    return f"{week.lower()}-{stream}-{slugify(title)}"


# ---------------------------------------------------------------- start a week
def start_week(week: str) -> int:
    parse_week(week)
    return sum(queue.enqueue("discover", {"week": week, "stream": s}, f"{week}:{s}", priority=5) for s in STREAMS)


def save_candidates(week: str, stream: str, ranked: list[dict], top_n: int, again: bool = False) -> list[int]:
    """Store the ranked list. Safe to repeat: rows are updated, and picks stay picked unless `again` is set.
    A paper that loses its place keeps its finished work; if nobody has started on it, nobody will."""
    with session_scope() as s:
        old = {p.arxiv_id: p for p in s.scalars(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build)).where(Paper.week == week, Paper.stream == stream))}
        locked = not again and any(p.selected for p in old.values())
        if again:
            now = {c["arxiv_id"]: c for c in ranked}
            for i, p in old.items():
                p.selected, p.rank = 0, now[i]["rank"] if i in now else GONE  # never deleted: jobs know papers by their number
        for c in ranked[:KEEP]:
            p = old.get(c["arxiv_id"]) or Paper(week=week, stream=stream, arxiv_id=c["arxiv_id"], selected=0)
            for k in ("title", "abstract", "authors", "published", "links", "signals", "scores", "score", "rank"):
                setattr(p, k, c[k])
            if not locked:
                p.selected = c["rank"] if c["rank"] <= top_n else 0
            s.add(p)
        s.flush()
        queue.drop_waiting(s, "analyse", [str(p.id) for p in old.values() if not p.selected])
        return list(s.scalars(select(Paper.id).where(Paper.week == week, Paper.stream == stream, Paper.selected > 0).order_by(Paper.selected)))


def _readable_first(ranked: list[dict], top_n: int) -> list[dict]:
    """Without a jury: move papers whose text we cannot read below the picks."""
    good, bad = [], []
    for i, p in enumerate(ranked):
        if len(good) == top_n or len(bad) == 25:
            return _renumber(good + bad + ranked[i:])
        try:
            fetch_fulltext(p["arxiv_id"], p["links"], p["title"])
            good.append(p)
        except (NotOpen, httpx.HTTPError):
            bad.append(p | {"signals": p["signals"] | {"held_back": "Its full text is not open, so we could not check it."}})
    return _renumber(good + bad)


def _renumber(papers: list[dict]) -> list[dict]:
    return [p | {"rank": i} for i, p in enumerate(papers, 1)]


def picks(week: str, stream: str) -> list[int]:
    with session_scope() as s:
        return list(s.scalars(select(Paper.id).where(Paper.week == week, Paper.stream == stream, Paper.selected > 0).order_by(Paper.selected)))


def _new(papers: list[dict], week: str) -> list[dict]:
    """Without the papers that had their turn in another week. Votes that come a week later, or a journal version, do not make an old paper new."""
    with session_scope() as s:
        had = s.execute(select(Paper.arxiv_id, Paper.title).outerjoin(Analysis).where(Paper.week != week, (Paper.selected > 0) | Analysis.paper_id.is_not(None))).all()
    known = {n for i, title in had for n in names({"arxiv_id": i, "title": title})}
    return [p for p in papers if known.isdisjoint(names(p))]


def choose(week: str, stream: str, again: bool = False) -> list[int]:
    """Search everywhere, pick the best papers and store them. A week that has its picks keeps them and costs nothing, unless `again` is set."""
    if (done := picks(week, stream)) and not again:
        return done
    top_n = get_settings().top_n
    papers, sources = everywhere.collect(week, stream)
    papers = _new(papers, week)
    if len(papers) < top_n:
        raise RuntimeError(f"only {len(papers)} candidates for {stream} in {week}")
    try:
        model = get_provider()
    except ModelUnavailable:
        model, ranked = None, _readable_first(ranking.score_all(papers, stream), top_n)
    else:
        with session_scope() as s:  # what did well in an earlier pick of this week gets read again
            old = list(s.scalars(select(Paper).where(Paper.week == week, Paper.stream == stream)))
            seen, holders = {p.arxiv_id for p in old if p.rank <= KEEP or p.signals.get("places")}, {p.arxiv_id for p in old if p.selected}
        ranked = jury.pick(papers, stream, model, lambda p: fetch_fulltext(p["arxiv_id"], p["links"], p["title"]), top_n, seen, holders)
    with session_scope() as s:
        s.merge(Search(week=week, stream=stream, papers=len(papers), sources=sources, jury=model.name if model else ""))
    return save_candidates(week, stream, ranked, top_n, again)


def do_discover(payload: dict) -> None:
    queue_papers(choose(payload["week"], payload["stream"]))


def queue_papers(ids: list[int]) -> None:
    for pid in ids:
        queue.enqueue("analyse", {"paper_id": pid}, str(pid), priority=4)


# ---------------------------------------------------------------- one paper
def _paper(pid: int) -> Paper:
    with session_scope() as s:
        p = s.scalar(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build)).where(Paper.id == pid))
        if p is None:
            raise RuntimeError(f"paper {pid} does not exist")
        return p


def _data(x) -> str:
    """JSON for a prompt, without anything that could close the tag it is put in."""
    return json.dumps(x).replace("</", "< /")


def _paper_block(p: Paper, chars: int) -> str:
    text = fetch_fulltext(p.arxiv_id, p.links, p.title)
    if len(text) > chars:  # keep the start and the end: set-up and method first, results and limits last
        text = text[: chars * 2 // 3] + "\n[...]\n" + text[-chars // 3:]
    return f"<paper id={p.arxiv_id!r} title={p.title!r}>\n{text.replace('</', '< /')}\n</paper>"


def do_analyse(payload: dict) -> None:
    p = _paper(payload["paper_id"])
    if p.analysis is None:
        model = get_provider()
        text = fetch_fulltext(p.arxiv_id, p.links, p.title)
        body = ask(model, AnalysisBody, prompts.ANALYSE, f"Analyse this paper.\n{_paper_block(p, 160_000)}", check=lambda a: evidence.not_in_paper(a, text))
        with session_scope() as s:
            s.merge(Analysis(paper_id=p.id, body=evidence.keep_backed(body, text), author=model.name))
    queue.enqueue("build", {"paper_id": p.id}, str(p.id), priority=3)


def write_and_run(model, task: str, tries: int = 3) -> tuple[str, dict | None, str]:
    """Write a script, run it in the sandbox, hand errors back until it works, then repeat it. Returns (code, result, log)."""
    if problem := sandbox.available():
        raise sandbox.SandboxUnavailable(problem)
    system = prompts.BUILD + json.dumps(BuildResult.model_json_schema())
    code, log, user = "", "", task
    for _ in range(tries):
        code = ask(model, Script, system, user, code=True,
                   check=lambda s: [] if "RADAR_SEED" in s.code else ["code: it must take its seed from RADAR_SEED"]).code.replace("\x00", "")
        run = sandbox.run_code(code, seed=SEEDS[0])
        log = run.log
        if run.ok:
            try:
                result = BuildResult.model_validate(run.result).model_dump()
                if result["seed"] == SEEDS[0]:
                    return code, settle(code, result), log
                log = "`seed` in result.json is not the value of RADAR_SEED. Use that value for every random draw and report it"
            except ValidationError as e:
                log = f"result.json does not fit the schema: {e}"
        user = f"{task}\n\nYour last script failed. Fix the fault without weakening the test.\n<log>\n{log[-4000:]}\n</log>\n<script>\n{code}\n</script>"
    return code, None, log


def settle(code: str, first: dict) -> dict:
    """One run can be a fluke, so repeat it with other seeds, more often if they disagree, and publish the verdict most runs reach.
    One after the other: every worker may be doing this at the same time."""
    runs: list[dict | None] = [first]

    def repeat(seeds) -> set[str]:
        for seed in seeds:
            run = sandbox.run_code(code, seed=seed)
            try:
                runs.append(BuildResult.model_validate(run.result).model_dump() if run.ok else None)
            except ValidationError:
                runs.append(None)
        return {r["verdict"] if r else "failed" for r in runs}

    if len(repeat(SEEDS[1:4])) > 1 and any(runs[1:]):  # if every repeat broke, more of them teach nothing
        repeat(SEEDS[4:])
    count = Counter(r["verdict"] if r else "failed" for r in runs)
    usual, n = count.most_common(1)[0]
    if usual != "failed" and n * 2 > len(runs):
        result = next(r for r in runs if r and r["verdict"] == usual)
    else:
        result = first | {"verdict": "inconclusive", "verdict_reason": ("Repeated with other random starts, no verdict came out most of the time, so chance "
                                                                        f"decides too much here. The first run said: {first['verdict_reason']}")[:700]}
    return result | {"repeats": dict(count)}


def do_build(payload: dict) -> None:
    p = _paper(payload["paper_id"])
    if p.build is None or p.build.status != "done":
        model = get_provider()
        code, result, log = write_and_run(model, f"Rebuild the central claim of this paper.\n{_paper_block(p, 90_000)}")
        with session_scope() as s:
            s.merge(Build(paper_id=p.id, status="done" if result else "failed", code=code, result=result or {}, log=log, author=getattr(model, "code_name", model.name)))
    maybe_start_gaps(p.week, p.stream)
    explain_paper(p.id)


def explained(result: dict, code: str, about: dict) -> dict:
    """The result with its reason in everyday words. It is a result without them too, so an answer that never fits is left out and nothing else is lost."""
    told = {k: result[k] for k in ("claim", "built", "verdict", "verdict_reason", "differences", "metrics")}
    task = f"<about>{_data(about)}</about>\n<result>{_data(told)}</result>\n<script>\n{code.replace('</script>', '')}\n</script>"
    write = lambda user: ask(get_provider(), Plain, prompts.EXPLAIN, user, code=True, check=lambda a: evidence.unfit(a, result) + evidence.hard_words(a))
    try:
        plain = write(task)
        plain = write(f"{task}\n\n{prompts.SECOND_LOOK}\n<explanation>{_data(plain.model_dump())}</explanation>")  # nobody reads these before they are published
    except ValueError as e:
        log.warning("no explanation: %s", str(e)[:300])
        return result
    if wrong := evidence.unfit(plain, result):
        log.warning("explanation left out: %s", "; ".join(wrong)[:300])
        return result
    return result | {"plain": plain.model_dump()}


def explain_paper(pid: int) -> bool:
    p = _paper(pid)
    if not (p.build and p.build.result) or p.build.result.get("plain"):
        return False
    body = p.analysis.body if p.analysis else {}
    result = explained(p.build.result, p.build.code, {"title": p.title} | {k: body[k] for k in ("headline", "summary", "glossary") if k in body})
    with session_scope() as s:
        s.get(Build, pid).result = result
    return bool(result.get("plain"))


def explain_pilot(gap_id: int) -> bool:
    with session_scope() as s:
        g = s.get(Gap, gap_id)
    if not g.study or g.study["result"].get("plain"):
        return False
    result = explained(g.study["result"], g.study["code"], {k: g.body[k] for k in ("title", "question", "why_open")})
    with session_scope() as s:
        s.get(Gap, gap_id).study = g.study | {"result": result}
    return bool(result.get("plain"))


def explain_missing() -> tuple[int, int]:
    """Explain every result that has no explanation yet. Returns how many got one, out of how many."""
    with session_scope() as s:
        todo = [(explain_paper, b.paper_id) for b in s.scalars(select(Build)) if b.result and not b.result.get("plain")]
        todo += [(explain_pilot, g.id) for g in s.scalars(select(Gap)) if g.study and not g.study["result"].get("plain")]
    with ThreadPoolExecutor(6) as pool:
        return sum(pool.map(lambda x: x[0](x[1]), todo)), len(todo)


def maybe_start_gaps(week: str, stream: str) -> bool:
    """The last paper to finish starts the gap search. If two finish together, the dedupe key keeps it to one."""
    with session_scope() as s:
        papers = list(s.scalars(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build))
                                .where(Paper.week == week, Paper.stream == stream, Paper.selected > 0).order_by(Paper.id)))
    if all(p.build for p in papers) and any(p.analysis for p in papers):
        return queue.enqueue("gaps", {"week": week, "stream": stream}, f"{week}:{stream}:{','.join(str(p.id) for p in papers)}", priority=2)
    return False


def give_up(kind: str, payload: dict, error: str) -> None:
    """A job has used all its attempts. Record that on the paper, so the rest of its stream can carry on without it."""
    if kind not in ("analyse", "build"):
        return
    p = _paper(payload["paper_id"])
    if p.build is None:
        with session_scope() as s:
            s.merge(Build(paper_id=p.id, status="failed", log=printable(error)[:4000]))
    maybe_start_gaps(p.week, p.stream)


# ---------------------------------------------------------------- gaps and pilots
def related_work(queries: list[str], per_query: int = 8) -> list[dict]:
    seen: dict[str, dict] = {}
    for words in filter(None, (re.findall(r"[A-Za-z0-9\-]+", q)[:6] for q in queries[:6])):
        every, some = " AND ".join(f"all:{w}" for w in words), " OR ".join(f"abs:{w}" for w in words)
        for search in (every, f"({some}) AND (cat:cs.* OR cat:stat.* OR cat:physics.ed-ph)"):
            rows = parse_arxiv(get("https://export.arxiv.org/api/query",
                                   {"search_query": search, "max_results": per_query, "sortBy": "relevance"}).text)
            for r in rows:
                seen.setdefault(r["arxiv_id"], {"title": r["title"], "url": r["links"]["abs"], "abstract": r["abstract"][:500]})
            if len(rows) > 2:  # next to nothing has all the words: look for any of them, best match first
                break
        try:  # journals and conferences
            items = get("https://api.crossref.org/works", {"query.bibliographic": " ".join(words), "filter": "has-abstract:true", "rows": 5,
                                                           "select": "DOI,title,abstract"}, timeout=60).json()["message"]["items"]
        except (httpx.HTTPError, ValueError, KeyError):
            items = []
        for r in filter(None, (everywhere.row((x.get("title") or [""])[0], x.get("abstract", ""), [], "", doi=x["DOI"]) for x in items)):
            seen.setdefault(r["arxiv_id"], {"title": r["title"], "url": r["links"]["abs"], "abstract": r["abstract"][:500]})
    return list(seen.values())


def do_gaps(payload: dict) -> None:
    week, stream = payload["week"], payload["stream"]
    with session_scope() as s:
        known = list(s.scalars(select(Gap).where(Gap.week == week, Gap.stream == stream)))
        papers = list(s.scalars(select(Paper).options(joinedload(Paper.analysis), joinedload(Paper.build))
                                .where(Paper.week == week, Paper.stream == stream, Paper.selected > 0).order_by(Paper.selected)))
    # Papers with gaps from an earlier run, or handed in, are done: only the pilots may be missing.
    about = lambda g: {e["arxiv_id"] for e in g.body["evidence"]}
    covered = set().union(*map(about, known))
    queue_pilots([g for g in known if about(g) & {p.arxiv_id for p in papers}])  # not for papers that lost their place
    papers = [p for p in papers if p.analysis and p.arxiv_id not in covered]
    if not papers:
        return
    model = get_provider()
    digest = _data([{"arxiv_id": p.arxiv_id, "title": p.title, "abstract": p.abstract, "limits": p.analysis.body["limits"],
                          "rebuild": {k: p.build.result.get(k) for k in ("claim", "verdict", "verdict_reason", "metrics")} if p.build else None} for p in papers])
    first = ask(model, Queries, prompts.VOICE, "Give four searches that would find work closest to open questions left by these papers. Use different "
                                               f"words in each, and at least one without the papers’ own terms.\n<paper>{digest}</paper>").queries
    found = related_work(first)
    gaps = ask(model, GapList, prompts.GAPS, f"Give three gaps, best first.\n<paper>{digest}</paper>\n<related>{_data(found)}</related>").gaps
    # A search made before the questions were worded misses close work, so look again for each exact question.
    second = ask(model, Queries, prompts.VOICE, "For each question give two searches that would find a study that already answers it, in other words than the "
                                                f"earlier searches.\n<earlier>{_data(first)}</earlier>\n<questions>{_data([g.question for g in gaps])}</questions>").queries
    urls = {r["url"] for r in found}
    if new := [r for r in related_work(second) if r["url"] not in urls]:
        gaps = ask(model, GapList, prompts.GAPS, "Below are your three gaps and, in <related>, what a second search added to the first. If a paper answers a gap’s "
                                                 "question, or half of it, point the gap at what is still open or replace it. Correct why_open, closest_work and novelty "
                                                 f"to match. Give all three again, best first.\n<paper>{digest}</paper>\n<gaps>{_data([g.model_dump() for g in gaps])}</gaps>\n"
                                                 f"<related>{_data(new + found)}</related>").gaps
        urls |= {r["url"] for r in new}  # a reference that did not come out of a search does not get in
    urls -= {p.links.get("abs") for p in papers}  # the paper itself is not other people’s work
    store_gaps(week, stream, [g.model_dump() | {"closest_work": [w.model_dump() for w in g.closest_work if w.url in urls]} for g in gaps], model.name)


def queue_pilots(gaps: list[Gap]) -> None:
    for g in gaps:
        if not (g.study and g.draft):
            queue.enqueue("pilot", {"gap_id": g.id}, str(g.id), priority=1)


def store_gaps(week: str, stream: str, gaps: list[dict], author: str) -> None:
    rows = []
    with session_scope() as s:
        for g in gaps:
            slug = gap_slug(week, stream, g["title"])
            row = s.scalar(select(Gap).where(Gap.slug == slug)) or Gap(week=week, stream=stream, slug=slug)
            row.body, row.author = g, author
            s.add(row)
            rows.append(row)
    queue_pilots(rows)


def write_draft(model, body: dict, result: dict) -> str:
    """The paper draft. Numbers and papers the writer was not given go back once; any that stay are listed at the top for the reader."""
    strange = lambda d: [*evidence.loose(d, body, result), *(f"arXiv {i}" for i in evidence.strangers(d, body, result))]
    task = f"<paper>{_data(body)}</paper>\n<pilot>{_data(result)}</pilot>"
    draft = model.complete(prompts.DRAFT, task, None).strip()
    if gone := strange(draft):
        draft = model.complete(prompts.DRAFT, f"{task}\n\nYour last draft has numbers or references that you were not given: {', '.join(gone)}. "
                                              f"Correct or remove them and write the whole draft again.\n<draft>\n{draft}\n</draft>", None).strip()
        if gone := strange(draft):
            draft = f"**Check before use.** Neither the study design nor the pilot result contains: {', '.join(gone)}.\n\n{draft}"
    return draft


class NoProgram(RuntimeError):
    """Three programs in a row did not work. Asking for nine more would cost a lot and hardly ever help."""


def do_pilot(payload: dict) -> None:
    with session_scope() as s:
        g = s.get(Gap, payload["gap_id"])
        if g is None:
            raise RuntimeError("gap does not exist")
    model = get_provider()
    if not g.study:
        code, result, log = write_and_run(model, "Run a first pilot of this study. `claim` is the first hypothesis; `differences` lists what the "
                                                 f"pilot leaves out compared with the full design.\n<paper>{_data(g.body)}</paper>")
        if result is None:
            raise NoProgram(f"the pilot script never ran cleanly: {log[-600:]}")
        g.study = {"result": result, "code": code, "author": getattr(model, "code_name", model.name)}
        with session_scope() as s:
            s.merge(g)
    if not g.draft:
        draft = write_draft(model, g.body, g.study["result"])
        with session_scope() as s:
            s.get(Gap, g.id).draft = draft
    explain_pilot(g.id)


HANDLERS = {"discover": do_discover, "analyse": do_analyse, "build": do_build, "gaps": do_gaps, "pilot": do_pilot}


# ---------------------------------------------------------------- finished folders
def import_week(week: str, author: str) -> list[str]:
    """Load content/<week>/ (work handed in by a person or an agent) into the database. Everything is checked before anything is written."""
    from .content import CONTENT, finished, load_gap_studies, load_paper_folder
    parse_week(week)
    root = CONTENT / week
    if not root.is_dir():
        raise ValueError(f"there is no folder content/{week}")
    folders = finished(sorted(f for f in root.iterdir() if re.fullmatch(r"\d{4}\.\d{4,5}|[a-z]+-[a-z0-9-]{3,60}", f.name)), ("analysis.json", "run.py", "result.json", "gaps.json"))
    loaded = {f.name: load_paper_folder(f) for f in folders}
    studies = load_gap_studies(root)
    with session_scope() as s:
        papers = {p.arxiv_id: p for p in s.scalars(select(Paper).options(joinedload(Paper.analysis)).where(Paper.week == week))
                  if p.selected or p.analysis}  # a paper that lost its place keeps its work
        if strangers := [i for i in loaded if i not in papers]:
            raise ValueError(f"not among the picks for {week}: {', '.join(strangers)}. Run discover first")
        used = set()
        for arxiv_id, d in loaded.items():
            p = papers[arxiv_id]
            s.merge(Analysis(paper_id=p.id, body=d["analysis"], author=author))
            s.merge(Build(paper_id=p.id, status="done", code=d["code"], result=d["result"], log="", author=author))
            now = [gap_slug(week, p.stream, g["title"]) for g in d["gaps"]]
            for old in s.scalars(select(Gap).where(Gap.week == week, Gap.stream == p.stream, Gap.slug.not_in(now))).all():
                if not old.study and {e["arxiv_id"] for e in old.body["evidence"]} == {arxiv_id}:
                    s.delete(old)  # renamed or dropped since the last import
            for slug, g in zip(now, d["gaps"]):
                row = s.scalar(select(Gap).where(Gap.slug == slug)) or Gap(week=week, stream=p.stream, slug=slug)
                row.body, row.author = g, author
                if slug in studies:
                    row.study, row.draft = studies[slug]["study"] | {"author": author}, studies[slug]["draft"]
                    used.add(slug)
                s.add(row)
        if loose := set(studies) - used:
            raise ValueError(f"these studies match no gap (the folder must be the gap's address): {', '.join(sorted(loose))}")
    return list(loaded) + sorted(used)
