"""The shapes everything must fit. A model, a person and a sandboxed script all hand in the same JSON,
and nothing reaches the site without passing these checks."""
from __future__ import annotations

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Point(Strict):
    x: Annotated[str, Field(max_length=120)] | float
    y: float
    lo: float | None = None  # interval ends, when there is an interval
    hi: float | None = None

    @model_validator(mode="after")
    def _finite(self):
        for v in (self.y, self.lo, self.hi):
            if v is not None and not math.isfinite(v):
                raise ValueError("chart values must be finite numbers")
        if self.lo is not None and self.hi is not None and self.lo > self.hi:
            raise ValueError("interval has lo > hi")
        return self


class Series(Strict):
    name: str = Field(max_length=48)
    points: list[Point] = Field(min_length=1, max_length=60)


class Chart(Strict):
    title: str = Field(max_length=140, description="Say the finding, not the axis names")
    kind: Literal["bar", "line", "dot"]  # dot = values with intervals
    x_label: str = Field(default="", max_length=80)
    y_label: str = Field(max_length=80)
    unit: str = Field(default="", max_length=12)
    series: list[Series] = Field(min_length=1, max_length=4)
    source: str = Field(max_length=160, description="'Table 2 of the paper' or 'Our rebuild'")
    note: str = Field(default="", max_length=300)

    @model_validator(mode="after")
    def _line_needs_numbers(self):
        if self.kind == "line" and any(isinstance(p.x, str) for s in self.series for p in s.points):
            raise ValueError("line charts need numeric x values")
        return self


class Step(Strict):
    title: str = Field(max_length=80)
    detail: str = Field(max_length=400)


class KeyNumber(Strict):
    value: str = Field(max_length=24)
    label: str = Field(max_length=120)
    where: str = Field(max_length=80, description="Table, figure or section it comes from")


class Term(Strict):
    term: str = Field(max_length=60)
    meaning: str = Field(max_length=240)


class AnalysisBody(Strict):
    headline: str = Field(max_length=160)
    summary: list[str] = Field(min_length=1, max_length=4, description="Short plain-language paragraphs")
    problem: str = Field(max_length=600)
    steps: list[Step] = Field(min_length=2, max_length=6)
    key_numbers: list[KeyNumber] = Field(min_length=1, max_length=5)
    charts: list[Chart] = Field(min_length=1, max_length=3)
    strengths: list[str] = Field(min_length=1, max_length=5)
    limits: list[str] = Field(min_length=1, max_length=6)
    who_should_care: str = Field(max_length=400)
    glossary: list[Term] = Field(default_factory=list, max_length=8)


class Metric(Strict):
    name: str = Field(max_length=100)
    value: float
    unit: str = Field(default="", max_length=16)
    lo: float | None = None
    hi: float | None = None


class BuildResult(Strict):
    """What a rebuild script writes to result.json."""
    claim: str = Field(max_length=400, description="The claim from the paper that was tested")
    built: str = Field(max_length=900, description="What the script actually does")
    differences: list[Annotated[str, Field(max_length=600)]] = Field(min_length=1, max_length=8, description="How this differs from the paper")
    verdict: Literal["supports", "partly", "contradicts", "inconclusive"]
    verdict_reason: str = Field(max_length=700)
    metrics: list[Metric] = Field(min_length=1, max_length=12)
    charts: list[Chart] = Field(min_length=1, max_length=4)
    seed: int
    runtime_s: float


class Part(Strict):
    says: str = Field(max_length=180, description="One part of the claim, as a full sentence")
    agrees: Literal["yes", "no", "unclear"]
    saw: str = Field(max_length=220, description="What our test showed for this part, as a full sentence")


class Plain(Strict):
    """A result in everyday words: why it got its verdict, and how each part of the claim came out."""
    why: str = Field(max_length=300)
    parts: list[Part] = Field(min_length=1, max_length=4)


class CheckedResult(BuildResult):
    """What gets published: a result, how often each verdict came out when the script ran with different random starts, and the reason in everyday words."""
    repeats: dict[Literal["supports", "partly", "contradicts", "inconclusive", "failed"], int] = Field(default_factory=dict)
    plain: Plain | None = None


class Evidence(Strict):
    arxiv_id: str
    says: str = Field(max_length=400)


class PriorWork(Strict):
    title: str
    url: str
    difference: str = Field(max_length=400)


class GapBody(Strict):
    title: str = Field(max_length=140)
    question: str = Field(max_length=400)
    why_open: str = Field(max_length=900)
    evidence: list[Evidence] = Field(min_length=1, max_length=4)
    hypotheses: list[str] = Field(min_length=1, max_length=4)
    design: list[Step] = Field(min_length=2, max_length=7)
    contribution: str = Field(max_length=600)
    closest_work: list[PriorWork] = Field(default_factory=list, max_length=6)
    risks: list[str] = Field(min_length=1, max_length=5)
    venues: list[str] = Field(default_factory=list, max_length=4)
    novelty: int = Field(ge=1, le=5)
    feasibility: int = Field(ge=1, le=5)
    impact: int = Field(ge=1, le=5)
