"""Rank papers by rules on their words, without a model. The jury uses this as one way into its reading list; without a model it makes the picks.
Every point a paper gets is stored, so the site can show why it won.

Four readable parts, each 0..1:
  attention  votes this week, as a percentile among candidates
  openness   code is linked, and people use it
  evidence   the abstract reports numbers, participants, a trial or a benchmark
  buildable  the central claim could be rebuilt on one ordinary computer
Education adds `focus`: how squarely the paper is about AI in teaching or learning.
"""
from __future__ import annotations

import math
import re
from bisect import bisect_left, bisect_right

WEIGHTS = {
    "general": {"attention": 0.45, "openness": 0.15, "evidence": 0.10, "buildable": 0.30},
    "education": {"attention": 0.05, "openness": 0.10, "evidence": 0.35, "buildable": 0.20, "focus": 0.30},
}


def _rx(*words: str) -> re.Pattern:
    return re.compile(r"(?<![\w-])(?:" + "|".join(words) + r")(?![\w-])", re.I)


AI = _rx("AI", "GenAI", "generative AI", "artificial intelligence", "LLMs?", "language models?", "ChatGPT", "GPT-?[\\w.]*", "Claude",
         "Gemini", "chatbots?", "machine learning", "tutoring agents?", "multimodal models?", "agents?", "knowledge tracing", "watermark(?:s|ed|ing)?",
         "AI-generated", "AI-assisted")
EDU = _rx("education(?:al)?", "educators?", "students?", "tutor(?:s|ing)?", "teachers?", "classrooms?", "learners?", "pedagog(?:y|ical)",
          "teaching", "homework", "essays?", "universit(?:y|ies)", "schools?", "courses?", "learning (?:outcomes?|modes?)", "instructors?")
# At least one of these must appear: a bare "teacher" or "student" can be a neural network or an agent.
SCHOOLING = _rx("educat(?:ion|ional|ors?)", "pedagog(?:y|ical|ically)", "classrooms?", "schools?", "K-12", "undergraduates?", "universit(?:y|ies)",
                "learners?", "learning outcomes?", "coursework", "tutoring", "teaching materials?", "novices", "essay scoring", "instructors?")
PEOPLE = _rx("students?", "teachers?", "learners?", "educators?", "classrooms?", "undergraduates?", "universit(?:y|ies)", "schools?", "courses?",
             "learning outcomes?", "tutor(?:s|ing)?", "educational", "pedagog(?:y|ical)", "education")
# "teacher" and "student" are also names for two neural networks; those papers are not about schools.
DISTILL = _rx("distill(?:ation|ing|ed)?", "mean-teacher", "teacher-student", "student-teacher", "on-policy distillation", "recursive teaching",
              "teacher forcing", "student models?", "teacher models?", "sample compression", "teacher hinting")

NUMBERS = re.compile(r"(?:(?<!\d)\d+(?:\.\d+)?\s?%)|(?:\bp\s?[<=]\s?0?\.\d+)|(?:\b[dg]\s?=\s?-?\d)|(?:(?<!\d)\d+(?:\.\d+)?x\b)|(?:(?<!\d)\d+(?:\.\d+)?\s?(?:pp|points?|percentage points)\b)", re.I)
SAMPLE = re.compile(r"\b[nN]\s?=\s?\d+|\b\d[\d,]{1,}\s+(?:\w+\s+){0,3}(?:students?|participants?|teachers?|learners?|respondents?|undergraduates?|educators?|submissions?|essays?|problems?|tasks?|questions?|dialogues?|conversations?|interactions?|items?)\b", re.I)
DESIGN = _rx("randomi[sz]ed", "controlled (?:trial|experiment|study)", "pre-?registered", "quasi-experimental", "field (?:study|experiment)", "crossover",
             "A/B test", "longitudinal", "pre-?tests?", "post-?tests?", "blinded", "inter-rater", "mixed-methods", "we audit", "nominal level", "ablations?", "benchmark", "empirical(?:ly)?", "we (?:evaluate|measure|audit)", "causal")

# Whole kinds of work that one ordinary computer cannot redo, however simple the idea is.
BLOCKED = _rx("videos?", "video[\\w-]*", "robots?", "robotics?", "embodied", "image generation", "world models?", "photorealistic", "3D", "4D",
              "omni-modal", "speech", "real-world deployment", "training engine", "trillion-parameter")
HEAVY = _rx("billion-parameter", "foundation models?", "pre-?train(?:ing|ed) (?:on|a)", "simulat(?:or|ors)", "GPUs?", "interviews?", "qualitative",
            "large-scale", "\\d+B", "medical")
LIGHT = _rx("training-free", "without (?:additional|extra) training", "simple", "objective", "loss", "algorithm", "estimator", "metric", "statistical", "theor(?:y|em|etical)",
            "analysis", "auxiliary losses", "small language models?", "calibrat(?:ed|ion|ing)", "detectors?", "threshold", "simulation study", "toy model",
            "re-?analysis", "cutoffs?", "decision rules?", "effect sizes?", "pre-?test", "quantization", "attention", "prompt(?:s|ing)?", "sampling", "search", "classifiers?", "survey", "open-source", "metadata")


def _pct(values: list[float], v: float) -> float:
    if v <= 0 or not values:
        return 0.0
    s = sorted(values)
    return (bisect_left(s, v) + bisect_right(s, v)) / (2 * len(s))


def _sat(n: int, full: int) -> float:
    return min(1.0, n / full)


def _distinct(rx: re.Pattern, text: str) -> int:
    return len({m.group(0).lower() for m in rx.finditer(text)})


def is_ai_in_education(title: str, abstract: str) -> bool:
    text = f"{title}. {abstract}"
    if DISTILL.search(title) or _distinct(DISTILL, abstract) >= 2:
        return False
    if not AI.search(text) or not EDU.search(title):
        return False
    return bool(SCHOOLING.search(text)) and len(PEOPLE.findall(text)) + len(SCHOOLING.findall(text)) >= 3


def score_all(candidates: list[dict], stream: str) -> list[dict]:
    """Return candidates sorted best first, each with `scores`, `score` and `rank` filled in."""
    weights = WEIGHTS[stream]
    votes = [math.log1p(c["signals"].get("upvotes", 0)) for c in candidates]
    stars = [math.log1p(c["signals"].get("stars", 0)) for c in candidates if c["signals"].get("stars", 0) > 0]
    out = []
    for c, v in zip(candidates, votes):
        text = f"{c['title']}. {c['abstract']}"
        star = math.log1p(c["signals"].get("stars", 0))
        parts = {
            "attention": _pct(votes, v),
            "openness": 0.0 if not c["links"].get("code") else 0.5 + 0.5 * (_pct(stars, star) if star else 0.0),
            "evidence": 0.4 * _sat(len(NUMBERS.findall(text)), 3) + 0.3 * bool(SAMPLE.search(text)) + 0.3 * _sat(_distinct(DESIGN, text), 2),
            "buildable": max(0.0, min(1.0, 0.5 + 0.12 * min(4, _distinct(LIGHT, text)) - 0.15 * _distinct(HEAVY, text)
                                      - 0.45 * bool(BLOCKED.search(text)))),
        }
        if "focus" in weights:
            parts["focus"] = 0.5 * bool(AI.search(c["title"])) + 0.25 * _sat(len(PEOPLE.findall(text)), 8) + 0.25 * _sat(len(AI.findall(text)), 6)
        parts = {k: round(float(x), 3) for k, x in parts.items()}
        out.append({**c, "scores": parts, "score": round(sum(weights[k] * parts[k] for k in weights), 4)})
    out.sort(key=lambda c: (-c["score"], c["arxiv_id"]))
    for i, c in enumerate(out, 1):
        c["rank"] = i
    return out
