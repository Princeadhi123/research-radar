"""Are the numbers in an answer really in its source? A model can make one up, and a reader cannot see that."""
from __future__ import annotations

import json
import re
from typing import Iterator

from .contracts import AnalysisBody, Plain

_NUMBER = re.compile(r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?:\s?(k|thousand|m|million|bn|b|billion)\b)?", re.I)
_COMMA = re.compile(r"(?<![\d.,])\d+,\d+(?![\d,]|\.\d)")
_COMMA_CELL = re.compile(r"[|=]\s*[-+\u2212]?\d+,\d{1,2}\s*(?=[|%(;)]|$)", re.M)
_TIMES = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
UNBACKED = "Check before use: not every value here was found in the paper\u2019s text."


def _key(v: float) -> float:
    return float(f"{abs(v):.9g}")


def found(text: str) -> set[float]:
    """Every number a text gives, in digits or as a small word, whatever its sign."""
    text = re.sub(r"\{,\}|(?<=\d)[\u2009\u202f](?=\d{3})", "", text)  # 1{,}319 and 1 319
    out = {float(i) for i, w in enumerate(_WORDS) if re.search(rf"\b{w}\b", text, re.I)}
    if re.search(r"\bnone\b", text, re.I):
        out.add(0.0)
    for n, unit in _NUMBER.findall(text):
        v = float(n.replace(",", ""))
        out |= {_key(v), _key(v * _TIMES.get(unit.lower(), 1))}
    if len(_COMMA_CELL.findall(text)) > 2:  # this paper writes 82,6 for 82.6; elsewhere 12,34 is a list
        out |= {_key(float(n.replace(",", "."))) for n in _COMMA.findall(text)}
    return out


def _walk(x) -> Iterator[float]:
    if isinstance(x, (int, float)):
        yield _key(x)
    elif isinstance(x, str):
        yield from found(x)
    elif isinstance(x, (dict, list)):
        for v in x.values() if isinstance(x, dict) else x:
            yield from _walk(v)


def _backed(tok: str, known: set[float]) -> bool:
    """Is this number, or a longer one that rounds to it, among the known ones? 0.42 and 42% are the same number."""
    half = 0.5 * 10 ** -len(tok.partition(".")[2]) * 1.000001
    return any(abs(k * f - float(tok)) <= half for k in known for f in (1, 100, 0.01))


def _missing(values: list[float], known: set[float]) -> list[str]:
    # 0.42 and 42% are the same number
    return [f"{v:g}" for v in dict.fromkeys(values) if not any(_key(x) in known for x in (v, v * 100, v / 100))]


def _of_chart(c: dict) -> list[float]:
    return [v for s in c["series"] for p in s["points"] for v in (p["y"], p["lo"], p["hi"]) if v is not None]


def _of_key_number(k: dict) -> list[float]:
    return [float(n.replace(",", "")) for n, _ in _NUMBER.findall(k["value"])]


def _of_text(body: dict) -> list[float]:
    """Numbers in the sentences. Those with one digit are left out: "4 steps" need not come from the paper."""
    said = [body["headline"], body["problem"], *body["summary"], *(s["detail"] for s in body["steps"]), *body["strengths"], *body["limits"]]
    return [float(n.replace(",", "")) for x in said for n, _ in _NUMBER.findall(x) if len(n) > 1]


def not_in_paper(a: AnalysisBody, text: str) -> list[str]:
    """Complaints about chart values, key numbers and numbers in sentences that the paper's text does not contain."""
    known, body, out = found(text), a.model_dump(), []
    for c in body["charts"]:
        if gone := _missing(_of_chart(c), known):
            out.append(f"these values of the chart {c['title']!r} are not in the paper: {', '.join(gone[:12])}")
    for k in body["key_numbers"]:
        if gone := _missing(_of_key_number(k), known):
            out.append(f"the key number {k['value']!r} is not in the paper")
    if gone := _missing(_of_text(body), known):
        out.append(f"these numbers in your sentences are not in the paper: {', '.join(gone[:12])}")
    return out


def keep_backed(a: AnalysisBody, text: str) -> dict:
    """The analysis without charts and key numbers the paper does not back up. If none would be left, they stay with a warning."""
    known, body = found(text), a.model_dump()
    for part, values, says in (("charts", _of_chart, "note"), ("key_numbers", _of_key_number, "where")):
        good = [x for x in body[part] if not _missing(values(x), known)]
        body[part] = good or [x | {says: UNBACKED} for x in body[part]]
    if gone := _missing(_of_text(body), known):
        body["summary"] = [*body["summary"], f"Check before use: we did not find {', '.join(gone[:6])} in the paper\u2019s text."]
    return body


def strangers(draft: str, *sources: dict) -> list[str]:
    """arXiv papers a draft cites that no source mentions."""
    known = json.dumps(sources)
    return [i for i in dict.fromkeys(re.findall(r"(?<![\d.])\d{4}\.\d{4,5}(?!\d)", draft)) if i not in known]


def loose(draft: str, *sources: dict) -> list[str]:
    """Decimal numbers in a draft that no source contains, allowing for rounding. Whole numbers are too common to judge."""
    known, out = {k for s in sources for k in _walk(s)}, []
    for line in draft.splitlines():
        if line.startswith("#"):
            continue
        for tok in re.findall(r"(?<![\w.])\d+\.\d+(?!\.?\d)", re.sub(r"https?://\S+|\b\d{4}\.\d{4,5}\b", " ", line)):
            if tok not in out and not _backed(tok, known):
                out.append(tok)
    return out


_FITS = {"supports": (lambda ends: ends[0] == "yes" and "no" not in ends, "the first part has to be `yes` and none may be `no`"),
         "partly": (lambda ends: "yes" in ends and set(ends) != {"yes"}, "at least one part has to be `yes` and at least one `no` or `unclear`"),
         "contradicts": (lambda ends: ends[0] == "no", "the first part, the main one, has to be `no`"),
         "inconclusive": (lambda ends: ends[0] == "unclear", "the first part, the main one, has to be `unclear`")}
_EXPERTS_ONLY = re.compile("|".join((
    r"[=<>\u2264\u2265\u00b1~_]", r"\b(?!AIs?\b)[A-Z]{2,}s?\b", r"\b[A-Za-z]+\d+\w*",  # symbols, SD, bf16
    r"(?<![\w'\u2019])(?![aAI]\b)[A-Za-z](?![\w'\u2019-])",  # a letter on its own, like the d of an effect size
    r"(?i:\b(?:intervals?|effect sizes?|p-values?|standard deviations?|statistical\w*|significan\w+|correlat\w+|meta-analy\w+|percentiles?|pooled|holdout|stochastic)\b)")))


def _sentences(plain: Plain) -> list[str]:
    return [plain.why, *(x for p in plain.parts for x in (p.says, p.saw))]


def unfit(plain: Plain, result: dict) -> list[str]:
    """Complaints about an explanation whose parts do not lead to its verdict, or that has numbers the result does not have."""
    fits, rule = _FITS[result["verdict"]]
    out = [] if fits([p.agrees for p in plain.parts]) else [f"the verdict is `{result['verdict']}`, so {rule}"]
    known = {10.0, 100.0, *_walk({k: v for k, v in result.items() if k != "plain"})}  # "4 in 10" and "58 of 100" are plain words
    for text in _sentences(plain):
        if gone := [n for n in re.findall(r"(?<![\w.])\d+(?:\.\d+)?(?!\.?\d)", text.replace(",", "")) if len(n) > 1 and not _backed(n, known)]:
            out.append(f"these numbers are not in the result: {', '.join(gone)}, in {text!r}")
    return out


def hard_words(plain: Plain) -> list[str]:
    """Words only experts know. Worth asking again for, but no reason to leave an explanation out: some are names."""
    return [f"say {', '.join(dict.fromkeys(hard))} in everyday words, in {text!r}" for text in _sentences(plain) if (hard := _EXPERTS_ONLY.findall(text))]
