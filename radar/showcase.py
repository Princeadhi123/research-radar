"""The public results page in docs/: writes its numbers (data.js), its charts and architecture drawing (charts.js, machine.js) and the pictures at the top of the README."""
import hashlib
import json
import re
import textwrap
from collections import Counter
from html import escape
from pathlib import Path

from .config import ROOT

MARKS = {"supports": ("Supported", "M3.5 13.5l5.5 5.5L20.5 5"), "partly": ("Partly supported", "M3 14c2.8-6 6-6 9-2s6.200 4 9-2"),
         "contradicts": ("Not supported", "M5 5l14 14M19 5L5 19"), "inconclusive": ("Could not tell", "M7 8.500C7 2 17.500 2.500 17 8.500c-.4 3.500-5 3.500-5 7.500M12 20.500v.1")}
INK = {"light": dict(page="#ffffff", ink="#16204a", soft="#535e86", line="#d5dded", supports="#0b7a35", partly="#9a5b00", contradicts="#bf2c3c", inconclusive="#535e86"),
       "dark": dict(page="#0a1530", ink="#e9effd", soft="#a9b7da", line="#24396a", supports="#5fd48a", partly="#f1b95a", contradicts="#ff949c", inconclusive="#a9b7da")}


def _test(result: dict) -> dict:
    """What a test found, short enough for the page: each part of the claim, every run, and the first chart."""
    plain = result.get("plain") or {}
    return {"verdict": result["verdict"], "why": plain.get("why", ""), "runs": result.get("repeats") or {}, "chart": (result.get("charts") or [None])[0],
            "parts": [{k: x[k] for k in ("says", "saw", "agrees")} for x in plain.get("parts", [])]}


def _week(docs: dict, name: str) -> dict:
    week = docs[f"{name}/week.json"]
    papers, studies, reads, codes = [], [], Counter(), Counter()
    for s in week["streams"]:
        for p in s["papers"] + s["earlier"]:
            paper = docs[f"{name}/papers/{p['arxiv_id']}.json"]
            build = paper.get("build") or {}
            reads[paper.get("analysis_by") or ""] += 1
            codes[build.get("by") or ""] += 1
            if build.get("result"):
                papers.append({"id": p["arxiv_id"], "field": s["id"], "place": p["place"], "title": p["title"], "says": p["headline"] or p["title"],
                               "url": p["links"].get("abs", ""), "venue": p["venue"] or ("arXiv" if "arxiv.org" in p["links"].get("abs", "") else ""), **_test(build["result"])})
        for g in s["gaps"]:
            study = docs[f"{name}/gaps/{g['slug']}.json"].get("study") or {}
            if study.get("result"):
                studies.append({"id": g["slug"], "field": s["id"], "title": g["title"], "says": g["question"], "from": [x["arxiv_id"] for x in g["from"]], **_test(study["result"])})
    fields = [{"id": s["id"], "name": s["name"], "papers": s["considered"], "finalists": s["finalists"], "picks": len(s["papers"]),
               "sources": [{"name": x["name"].split(":")[0], "found": x["found"]} for x in s["sources"]]} for s in week["streams"]]
    return {"week": name, "from": week["from"], "to": week["to"], "fields": fields, "papers": papers, "studies": studies,
            # "Snowflake Cortex (claude-...)" ran by itself; a name without brackets was handed in
            "models": {k: max(c, key=lambda by: ("(" in by, bool(by), c[by]), default="") for k, c in (("reads", reads), ("codes", codes))}}


def _picture(week: dict, c: dict) -> str:
    """Every tested claim with its result, as a picture for the README."""
    out, y = [], 34
    for f in week["fields"]:
        out.append(f'<text x="24" y="{y}" font-size="20" font-weight="600" fill="{c["ink"]}">{escape(f["name"])}</text>')
        y += 14
        for p in (p for p in week["papers"] if p["field"] == f["id"]):
            word, path = MARKS.get(p["verdict"], MARKS["inconclusive"])
            ink = c.get(p["verdict"], c["soft"])
            lines = textwrap.wrap(p["says"], 80, max_lines=2, placeholder=" \u2026")
            out.append(f'<path d="M24 {y}H976" stroke="{c["line"]}"/><path transform="translate(26 {y + 16})" d="{path}" fill="none" stroke="{ink}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
            out += [f'<text x="68" y="{y + (34 if len(lines) == 1 else 24) + 20 * i}" font-size="16" fill="{c["ink"]}">{escape(t)}</text>' for i, t in enumerate(lines)]
            yes = sum(x["agrees"] == "yes" for x in p["parts"])
            out.append(f'<text x="780" y="{y + 24}" font-size="16" font-weight="600" fill="{ink}">{word}</text>')
            if len(p["parts"]) > 1:
                out.append(f'<text x="780" y="{y + 44}" font-size="14" fill="{c["soft"]}">{yes} of {len(p["parts"])} parts agree</text>')
            y += 56
        y += 40
    h = y - 34
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 {h}" width="1000" height="{h}" font-family="Segoe UI,system-ui,-apple-system,Helvetica,Arial,sans-serif">'
            f'<rect width="1000" height="{h}" rx="8" fill="{c["page"]}"/>{"".join(out)}</svg>\n')


def write(docs: dict, out: Path = ROOT / "docs") -> int:
    """docs: every document of the site by its path, as views.everything() gives them. Returns how many weeks were written."""
    weeks = [w for w in (_week(docs, x["week"]) for x in docs["index.json"]["weeks"]) if w["papers"]]
    if not weeks:
        raise SystemExit("No finished week to show yet.")
    weeks.sort(key=lambda w: w["week"], reverse=True)
    data = {"weeks": weeks, "workers": json.loads((ROOT / "web" / "bench.json").read_text("utf-8"))}
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    (out / "data.js").write_text(f"window.RADAR={text};\n", encoding="utf-8", newline="\n")
    for name in ("charts.js", "machine.js"):  # the same code as on the site, as plain scripts
        code = re.sub(r"^import .*\n", "", (ROOT / "web" / name).read_text("utf-8"), flags=re.M).replace("\nexport function ", "\nfunction ")
        (out / name).write_text(f"// Copied from web/{name} by radar/showcase.py. Change it there.\n{code}", encoding="utf-8", newline="\n")
    page = out / "index.html"
    if page.exists():  # a new address for each changed file, so a browser never mixes the new page with a file it kept from before
        stamp = lambda m: f'<script src="{m[1]}?v={hashlib.sha256((out / m[1]).read_bytes()).hexdigest()[:10]}">'
        page.write_text(re.sub(r'<script src="([\w.]+)(?:\?v=\w+)?">', stamp, page.read_text("utf-8")), encoding="utf-8", newline="\n")
    for mode, c in INK.items():
        (out / f"results-{mode}.svg").write_text(_picture(weeks[0], c), encoding="utf-8", newline="\n")
    return len(weeks)
