"""Content folders: content/<week>/<arxiv id>/{analysis.json, run.py, result.json, gaps.json}.

They are what a person or an agent hands in. `python -m radar.content check <folder>` validates one, or a study folder."""
from __future__ import annotations

import json
import logging
import sys
from pathlib import Path

from pydantic import ValidationError

from .config import ROOT
from .contracts import AnalysisBody, CheckedResult, GapBody
from .evidence import loose, not_in_paper

CONTENT = ROOT / "content"
log = logging.getLogger("radar.content")


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_paper_folder(folder: Path) -> dict:
    """Validated {analysis, code, result, gaps}. Raises ValueError naming the file at fault."""
    out: dict = {}
    for name, model in (("analysis", AnalysisBody), ("result", CheckedResult)):
        try:
            out[name] = model.model_validate(_json(folder / f"{name}.json")).model_dump()
        except (OSError, json.JSONDecodeError, ValidationError) as e:
            raise ValueError(f"{folder.name}/{name}.json: {e}") from e
    out["code"] = (folder / "run.py").read_text(encoding="utf-8")
    try:
        out["gaps"] = [GapBody.model_validate(g).model_dump() for g in _json(folder / "gaps.json")]
    except (OSError, json.JSONDecodeError, ValidationError) as e:
        raise ValueError(f"{folder.name}/gaps.json: {e}") from e
    return out


def finished(folders: list[Path], parts: tuple[str, ...]) -> list[Path]:
    """The folders that have every file. The others are still being worked on: they are named in the log and left out."""
    done = [f for f in folders if all((f / x).exists() for x in parts)]
    if missing := [f.name for f in folders if f not in done]:
        log.warning("skipped, not finished yet: %s", ", ".join(missing))
    return done


def _study(folder: Path) -> dict:
    try:
        result = CheckedResult.model_validate(_json(folder / "result.json")).model_dump()
    except (json.JSONDecodeError, ValidationError) as e:
        raise ValueError(f"studies/{folder.name}/result.json: {e}") from e
    return {"study": {"result": result, "code": (folder / "run.py").read_text(encoding="utf-8")}, "draft": (folder / "draft.md").read_text(encoding="utf-8")}


def load_gap_studies(root: Path) -> dict[str, dict]:
    """content/<week>/studies/<gap slug>/{run.py, result.json, draft.md} -> {slug: {study, draft}}"""
    out = {}
    for folder in finished(sorted(p for p in (root / "studies").glob("*") if p.is_dir()), ("run.py", "result.json", "draft.md")):
        out[folder.name] = _study(folder)
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[0] != "check":
        print("usage: python -m radar.content check <folder>")
        return 2
    folder, doubts = Path(argv[1]).resolve(), []
    try:
        if folder.parent.name == "studies":
            d = _study(folder)
            print(f"valid: verdict {d['study']['result']['verdict']!r}, {len(d['study']['result']['charts'])} charts, a draft of {len(d['draft'].split())} words")
            doubts = [f"in the draft but not in result.json: {', '.join(gone)}"] if (gone := loose(d["draft"], d["study"]["result"])) else []
        else:
            d = load_paper_folder(folder)
            print(f"valid: {len(d['analysis']['charts'])} paper charts, verdict {d['result']['verdict']!r}, "
                  f"{len(d['result']['charts'])} rebuild charts, {len(d['gaps'])} gaps")
            text = ROOT / "data" / "papers" / f"{folder.name}.txt"
            doubts = not_in_paper(AnalysisBody.model_validate(d["analysis"]), text.read_text(encoding="utf-8")) if text.exists() else ["the paper's text is not here, so its numbers were not checked"]
    except (OSError, ValueError) as e:
        print("NOT VALID\n", e)
        return 1
    for x in doubts:
        print("  look again:", x)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
