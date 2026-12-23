"""Pick the best papers out of thousands, in three rounds. A model does the judging; the rules and the arithmetic are here, so every pick can be explained.

  titles     every title is looked at twice, in different company; the promising ones go on, together with what readers and the word rules in
             ranking.py rate highest. One look was not enough: in a second run of week 51 the first run's winner did not get past this round
  grades     each abstract gets four marks out of ten; the best 36 are graded twice more and the marks averaged
  finals     the best fourteen whose full text can be read are compared with each other, five times in different orders

Votes and journal names are shown to the jury as background. They never add points: a paper nobody has noticed yet can win."""
from __future__ import annotations

import logging
import random
import re
import textwrap
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from . import prompts, ranking
from .llm.client import ask

log = logging.getLogger("radar.jury")
WEIGHTS = {"matters": 0.35, "evidence": 0.30, "novelty": 0.15, "buildable": 0.20}
TITLES, ABSTRACTS, SEMI, FINALISTS, ROUNDS = 150, 12, 36, 14, 5
NAMES = {"general": "general AI: methods, models, agents, and how well they work", "education": "AI in education: people teaching or learning with AI"}


def _short(limit: int):
    """Asking again because a remark is three words too long costs more than the three words are worth."""
    return BeforeValidator(lambda x: textwrap.shorten(x, limit, placeholder="\u2026") if isinstance(x, str) else x)


class Keep(BaseModel):
    keep: Annotated[list[int], BeforeValidator(lambda x: x[:12] if isinstance(x, list) else x)] = Field(max_length=12, description="Numbers of the titles worth reading, best first")


class Grade(BaseModel):
    n: int
    matters: int = Field(ge=1, le=10)
    evidence: int = Field(ge=1, le=10)
    novelty: int = Field(ge=1, le=10)
    buildable: int = Field(ge=1, le=10)
    held_back_by: Annotated[str, _short(200)] = Field(description="At most 20 words: the main reason it might not be the best paper of the week")


class Grades(BaseModel):
    grades: list[Grade]


class Place(BaseModel):
    n: int
    why: Annotated[str, _short(400)] = Field(description="At most 40 words: why it stands here, compared with the others. Readers see this without the list, so never point to another paper by its number or place")


class Order(BaseModel):
    order: list[Place]


def _all(asked: list[int], given: list[int]) -> list[str]:
    missing, extra = sorted(set(asked) - set(given)), sorted(set(given) - set(asked))
    return ([f"missing numbers: {missing}"] if missing else []) + ([f"unknown numbers: {extra}"] if extra else []) + (["a number appears twice"] if len(given) != len(set(given)) else [])


def _facts(p: dict) -> str:
    s = p["signals"]
    bits = [s.get("venue") or "", {True: "peer reviewed", False: "preprint"}.get(s.get("reviewed"), ""), s.get("upvotes") and f"{s['upvotes']} votes on Hugging Face",
            s.get("hn") and f"{s['hn']} points on Hacker News", p["links"].get("code") and "code is public"]
    return "; ".join(b for b in bits if b) or "no further facts"


def _tidy(text: str) -> str:
    return re.sub(r"</?[a-z]+>", "", text).replace("</", "< /")  # nothing in it can close the tag it is put in


def _together(work, parts: list) -> list:
    with ThreadPoolExecutor(6) as pool:
        return list(pool.map(work, parts))


def pick(papers: list[dict], stream: str, model, read, top_n: int = 3, seen: set[str] = frozenset(),
         holders: set[str] = frozenset()) -> list[dict]:
    """`seen` are papers that did well in an earlier pick: their abstracts are read in any case. `holders` have the places now: they are always in the final,
    also when a grade guesses that they cannot be tested, because that has been done. Best first, each with `scores`, `score`, `rank` and what the jury said in `signals`. `read(paper)` returns the full text or raises."""
    system = prompts.JURY.format(stream=NAMES[stream])
    by_rules = ranking.score_all(papers, stream)
    papers = sorted(papers, key=lambda p: p["arxiv_id"])

    def batches(numbered: list, size: int, turn: int) -> list[list]:
        """Shuffled, so that no batch holds only one source and every turn puts a paper in other company."""
        mixed = numbered[:]
        random.Random(turn).shuffle(mixed)
        return [mixed[i:i + size] for i in range(0, len(mixed), size)]

    # ---- titles
    def titles(batch):
        lines = "\n".join(f"{n}. {_tidy(p['title'])[:220]}" for n, p in batch)
        got = ask(model, Keep, system, f"{prompts.TITLES}\n<titles>\n{lines}\n</titles>", check=lambda a: _all([n for n, _ in batch], a.keep + [n for n, _ in batch if n not in a.keep]))
        return [n for n in got.keep if n in dict(batch)]
    numbered = list(enumerate(papers))
    kept = {n for part in _together(titles, batches(numbered, TITLES, 1) + batches(numbered, TITLES, 2)) for n in part}
    noticed = sorted((p for p in papers if p["signals"].get("hn", 0) >= 20 or p["signals"].get("upvotes", 0) > 0),
                     key=lambda p: -(p["signals"].get("upvotes", 0) + p["signals"].get("hn", 0)))[:25]
    extra = {p["arxiv_id"] for p in noticed + by_rules[:25]} | set(seen) | set(holders)
    reading = [(n, p) for n, p in numbered if n in kept or p["arxiv_id"] in extra]
    log.info("%s: %d titles, %d abstracts to grade", stream, len(papers), len(reading))

    # ---- grades
    def grades(batch):
        text = "\n".join(f"<paper>\nnumber: {n}\ntitle: {_tidy(p['title'])}\nfacts: {_tidy(_facts(p))}\nabstract: {_tidy(p['abstract'])[:2200]}\n</paper>" for n, p in batch)
        asked = [n for n, _ in batch]
        return [g for g in ask(model, Grades, system, f"{prompts.GRADES}\n{text}", check=lambda a: _all(asked, [g.n for g in a.grades])).grades if g.n in asked]
    given: dict[int, list[Grade]] = {}

    def grade(who: list, turns) -> list[int]:
        for g in (g for part in _together(grades, [b for t in turns for b in batches(who, ABSTRACTS, t)]) for g in part):
            given.setdefault(g.n, []).append(g)
        return sorted(given, key=lambda n: (-points(n), papers[n]["arxiv_id"]))

    def marks(n: int) -> dict:
        return {k: round(sum(getattr(g, k) for g in given[n]) / len(given[n]) / 10, 3) for k in WEIGHTS}

    def points(n: int) -> float:
        return round(sum(WEIGHTS[k] * v for k, v in marks(n).items()), 4)
    first = grade(reading, [1])
    again = first[:SEMI] + [n for n in first[SEMI:] if papers[n]["arxiv_id"] in holders]
    order = grade([(n, papers[n]) for n in again], [2, 3])
    order = [n for n in order if n in again] + [n for n in first if n not in again]
    graded = [{**papers[n], "scores": marks(n), "score": points(n), "signals": papers[n]["signals"] | {"held_back": given[n][0].held_back_by}} for n in order]

    # ---- finals: only papers we can read in full and rebuild
    finalists, texts = [], {}
    for p in sorted(graded, key=lambda p: p["arxiv_id"] not in holders):
        if len(finalists) == FINALISTS or len(texts) >= 40:
            break
        if p["scores"]["buildable"] < 0.4 and p["arxiv_id"] not in holders:
            p["signals"]["held_back"] = "Its main claim cannot be tested on one ordinary computer."
            continue
        try:
            texts[p["arxiv_id"]] = read(p)
            finalists.append(p)
        except Exception as e:
            log.info("cannot read %s: %s", p["arxiv_id"], str(e)[:120])
            texts[p["arxiv_id"]] = ""
            p["signals"]["held_back"] = "Its full text is not open, so we could not check it."
    if len(finalists) < top_n:
        raise RuntimeError(f"only {len(finalists)} papers with an open full text")

    finalists = compare(finalists, texts, stream, model)
    done = {p["arxiv_id"] for p in finalists}
    ranked = finalists + [p for p in graded if p["arxiv_id"] not in done]
    for i, p in enumerate(ranked, 1):
        p["rank"] = i
    return ranked


def compare(finalists: list[dict], texts: dict[str, str], stream: str, model) -> list[dict]:
    """The final: all of them side by side, several times in different orders, because the first and the last in a long text get more attention."""
    system = prompts.JURY.format(stream=NAMES[stream])

    def final(turn):
        mixed = list(enumerate(finalists))
        random.Random(turn).shuffle(mixed)
        text = "\n".join(f"<paper>\nnumber: {n}\ntitle: {_tidy(p['title'])}\nfacts: {_tidy(_facts(p))}\n{_tidy(_ends(texts[p['arxiv_id']]))}\n</paper>" for n, p in mixed)
        got = ask(model, Order, system, f"{prompts.FINALS}\n{text}", check=lambda a: _all(range(len(finalists)), [x.n for x in a.order])).order
        return {x.n: (place, x.why) for place, x in enumerate(got, 1)}
    rounds = _together(final, list(range(1, ROUNDS + 1)))
    out = []
    for n, p in enumerate(finalists):
        places = [r.get(n, (len(finalists), ""))[0] for r in rounds]
        near = min(rounds, key=lambda r: abs(r.get(n, (99, ""))[0] - sum(places) / len(places)))
        out.append(p | {"signals": p["signals"] | {"places": places, "why": near.get(n, (0, ""))[1]}})
    return sorted(out, key=lambda p: (sum(p["signals"]["places"]), -p["score"], p["arxiv_id"]))


def _ends(text: str, start: int = 9000, end: int = 3000) -> str:
    return text if len(text) <= start + end else f"{text[:start]}\n[...]\n{text[-end:]}"
