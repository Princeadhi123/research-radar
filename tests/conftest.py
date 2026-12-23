import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 't.db').as_posix()}"
    monkeypatch.setenv("RADAR_DATABASE_URL", url)
    for k in ("SNOWFLAKE_ACCOUNT_URL", "SNOWFLAKE_TOKEN", "SNOWFLAKE_ACCOUNT_HOST", "SNOWFLAKE_PAT", "RADAR_SNOWFLAKE_ENV", "RADAR_ADMIN_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RADAR_LLM_PROVIDER", "auto")
    from radar.db import get_engine
    yield url
    get_engine(url).dispose()


CHART = {"title": "A beats B", "kind": "bar", "x_label": "", "y_label": "Score", "unit": "%", "source": "Our rebuild", "note": "",
         "series": [{"name": "Score", "points": [{"x": "A", "y": 3.0, "lo": 2.0, "hi": 4.0}, {"x": "B", "y": 1.0, "lo": None, "hi": None}]}]}
ANALYSIS = {"headline": "A finding", "summary": ["Short."], "problem": "P", "steps": [{"title": "One", "detail": "d"}, {"title": "Two", "detail": "d"}],
            "key_numbers": [{"value": "3%", "label": "gain", "where": "Table 1"}], "charts": [CHART], "strengths": ["s"], "limits": ["l"],
            "who_should_care": "You", "glossary": []}
RESULT = {"claim": "A beats B", "built": "x", "differences": ["small"], "verdict": "supports", "verdict_reason": "r",
          "metrics": [{"name": "m", "value": 1.0, "unit": "", "lo": None, "hi": None}], "charts": [CHART], "seed": 1, "runtime_s": 0.1}


def plain(verdict="supports"):
    ends = {"supports": ["yes", "yes"], "partly": ["yes", "no"], "contradicts": ["no", "yes"], "inconclusive": ["unclear", "yes"]}[verdict]
    return {"why": "This is why.", "parts": [{"says": f"Part {i} of the claim.", "agrees": e, "saw": "Our test showed this."} for i, e in enumerate(ends, 1)]}


def gap(title="A gap", ids=("2612.00001",), url="https://arxiv.org/abs/2612.09999"):
    return {"title": title, "question": "q?", "why_open": "w", "evidence": [{"arxiv_id": i, "says": "s"} for i in ids], "hypotheses": ["h"],
            "design": [{"title": "One", "detail": "d"}, {"title": "Two", "detail": "d"}], "contribution": "c",
            "closest_work": [{"title": "t", "url": url, "difference": "d"}], "risks": ["r"], "venues": ["v"], "novelty": 4, "feasibility": 5, "impact": 3}


class FakeModel:
    """Answers by looking at which contract is asked for."""
    name = "fake"

    def __init__(self):
        self.asked = []

    @staticmethod
    def papers(user):
        return [(int(n), t) for n, t in re.findall(r"^number: (\d+)\ntitle: (.+)$", user, re.M)]

    def complete(self, system, user, schema, *, code=False):
        props = set((schema or {}).get("properties", {}))
        self.asked.append(sorted(props))
        if schema is None:
            return "# Draft\n\nText."
        if "headline" in props:
            return json.dumps(ANALYSIS)
        if props == {"code"}:
            return json.dumps({"code": "print('RADAR_SEED')"})
        if props == {"queries"}:
            return json.dumps({"queries": ["a b"]})
        if props == {"keep"}:
            return json.dumps({"keep": [int(n) for n in re.findall(r"^(\d+)\. ", user, re.M)][:12]})
        if props == {"grades"}:
            return json.dumps({"grades": [{"n": n, "matters": 6, "evidence": 6, "novelty": 6, "buildable": 6, "held_back_by": "Small sample."} for n, _ in self.papers(user)]})
        if props == {"order"}:
            return json.dumps({"order": [{"n": n, "why": f"Because of {title}."} for n, title in sorted(self.papers(user), key=lambda x: x[1])]})
        if props == {"gaps"}:
            return "```json\n" + json.dumps({"gaps": [gap("Gap one"), gap("Gap two", url="https://made.up/paper")]}) + "\n```"
        if props == {"why", "parts"}:
            return json.dumps(plain(re.search(r'"verdict": "(\w+)"', user)[1]))
        raise AssertionError(props)
