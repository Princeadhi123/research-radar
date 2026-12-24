import datetime as dt
import json
import re

import pytest

from radar.ranking import is_ai_in_education, score_all
from radar.sources.feeds import is_stale, merge, parse_arxiv
from radar.weeks import due_week, last_complete_week, parse_week

XML = """<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom"><entry><id>http://arxiv.org/abs/2612.00001v3</id>
<title>Tutoring  with
 AI</title><summary>Code at https://github.com/a/b. Good.</summary><published>2026-12-15T10:00:00Z</published><author><name>Ada B</name></author>
<category term="cs.CY"/></entry></feed>"""


def cand(i, title="T", abstract="", **sig):
    return {"arxiv_id": i, "title": title, "abstract": abstract, "authors": [], "published": "2026-12-15", "links": {}, "signals": {"upvotes": 0, "stars": 0, **sig}}


def test_arxiv_entries_are_cleaned():
    [p] = parse_arxiv(XML)
    assert (p["arxiv_id"], p["title"], p["authors"]) == ("2612.00001", "Tutoring with AI", ["Ada B"])
    assert p["links"]["code"] == "https://github.com/a/b"


def test_merge_keeps_one_row_with_the_stronger_signal():
    [m] = merge([cand("1", upvotes=0)], [cand("1", upvotes=9)])
    assert m["signals"]["upvotes"] == 9


@pytest.mark.parametrize("title,abstract,want", [
    ("Do AI Learning Modes Improve Learning Outcomes?", "LLM products in classroom studies with students. University students scored lower.", True),
    ("EduAgent: Teaching Python to Novices", "An AI agent helps learners in programming courses at a university.", True),
    ("Multi-Teacher On-Policy Distillation", "We distill language models from teacher models to a student model. Students improve.", False),
    ("PATH-GRPO: Placement-Aware Teacher Hinting for Agents", "A teacher writes hints for a language-model agent. The teacher picks a turn. teacher", False),
    ("Student Perceptions of a Learning Platform", "University students in a programme liked the platform; students used it in courses.", False),
])
def test_education_means_people_learning(title, abstract, want):
    assert is_ai_in_education(title, abstract) is want


def test_ranking_is_stable_and_explained():
    c = [cand("2", upvotes=5), cand("1", upvotes=50), cand("3", "Robots", "A robot learns from videos.", upvotes=50)]
    a, b = score_all(c, "general"), score_all(list(reversed(c)), "general")
    assert [x["arxiv_id"] for x in a] == [x["arxiv_id"] for x in b]
    assert a[0]["arxiv_id"] == "1" and [x["rank"] for x in a] == [1, 2, 3]
    assert a[0]["scores"]["buildable"] > next(x for x in a if x["arxiv_id"] == "3")["scores"]["buildable"]
    assert all(0 <= v <= 1 for x in a for v in x["scores"].values())


def test_weeks():
    assert last_complete_week(dt.date(2026, 12, 23)) == "2026-W51"
    assert last_complete_week(dt.date(2026, 12, 21)) == "2026-W50"  # Monday: the weekend's papers are not out yet
    assert last_complete_week(dt.date(2026, 12, 22)) == "2026-W51"
    assert last_complete_week(dt.date(2027, 1, 5)) == "2026-W53"
    assert parse_week("2026-W51")[0] == dt.date(2026, 12, 14)
    assert is_stale("2026-10-01", "2026-W51") and not is_stale("2026-12-07", "2026-W51")
    for bad in ("2026-51", "2026-W60", "../x", ""):
        with pytest.raises(ValueError):
            parse_week(bad)


def test_requests_to_arxiv_are_spaced_out(db, monkeypatch):
    import time
    from concurrent.futures import ThreadPoolExecutor
    from radar.sources import fetch
    monkeypatch.setattr(fetch, "PAUSE", {"export.arxiv.org": 0.1})
    stamps = []
    def turn(_):
        fetch._take_turn("https://export.arxiv.org/api/query")
        stamps.append(time.monotonic())
    with ThreadPoolExecutor(5) as ex:
        list(ex.map(turn, range(5)))
    stamps.sort()
    assert all(b - a > 0.07 for a, b in zip(stamps, stamps[1:]))


def test_a_wrong_clock_cannot_stop_fetching(db, monkeypatch):
    import time
    from radar.db import Turn, session_scope
    from radar.sources import fetch
    with session_scope() as s:
        s.add(Turn(host="arxiv.org", free_at=time.time() + 10 ** 6))
    t = time.monotonic()
    fetch._take_turn("https://arxiv.org/html/2612.00001")
    assert time.monotonic() - t < 5


def test_a_text_is_fetched_once_for_all_computers(db, monkeypatch, tmp_path):
    from radar.sources import fulltext
    asked = []
    monkeypatch.setattr(fulltext, "_download", lambda i: asked.append(i) or "The text, 30 °C.")
    for computer in ("a", "b", "b"):
        monkeypatch.setattr(fulltext, "CACHE", tmp_path / computer)
        assert fulltext.fetch_fulltext("2612.00001") == "The text, 30 °C."
    assert asked == ["2612.00001"] and [f.name for f in (tmp_path / "b").iterdir()] == ["2612.00001.txt"]
    with pytest.raises(ValueError):
        fulltext.fetch_fulltext("../../etc/passwd")


LONG = "We tested an artificial intelligence tutor with 200 students in two schools. " * 4


def test_papers_from_anywhere_get_a_safe_name():
    from radar.sources.everywhere import paper_id, row
    from radar.sources.fulltext import _ID, _NAME
    assert paper_id("https://doi.org/10.48550/arXiv.2612.00001v2") == "2612.00001"
    assert paper_id("10.1186/S12877-026/../x?y") == "doi-10-1186-s12877-026-x-y"
    long = [paper_id("10.1000/" + "a" * 90 + c) for c in "xy"]
    assert long[0] != long[1] and all(_NAME.fullmatch(i) and len(i) <= 64 for i in long) and not _NAME.fullmatch("2612.00001") and _ID.fullmatch("2612.00001")
    assert row("A title", LONG, [], "", doi="10.21203/rs.3.rs-1/v1", venue="Springer Science and Business Media LLC")["signals"]["venue"] == "Research Square"
    assert row("Title", "too short", [], "2026-12-15", doi="10.1/x") is None
    r = row("<i>AI</i> tutors &amp; schools", f"<jats:p>Abstract {LONG}</jats:p>", ["A B"], "2026-12-00", doi="10.1/x", venue="J")
    assert r["title"] == "AI tutors & schools" and r["abstract"].startswith("We tested") and r["published"] == "2026-12-01" and r["links"] == {"abs": "https://doi.org/10.1/x"}


def test_the_same_paper_from_three_sources_is_one_paper():
    from radar.sources.everywhere import row
    title = "An AI tutor for two hundred students in schools"
    a = row(title, LONG, [], "2026-12-15", doi="10.1/x", pdf="https://j.org/x.pdf", venue="Journal", reviewed=True)
    b = cand("2612.00001", title.upper() + "!", LONG, upvotes=7)
    c = row("Another title of the same record in a catalogue", LONG, [], "2026-12-15", doi="10.1/x")
    for i, x in enumerate((a, b, c)):
        x["signals"]["sources"] = [str(i)]
    [m] = merge([a], [b], [c])
    assert m["arxiv_id"] == "2612.00001" and m["signals"]["upvotes"] == 7 and m["signals"]["venue"] == "Journal" and m["signals"]["reviewed"] is True
    assert m["signals"]["sources"] == ["0", "1", "2"] and m["links"]["pdf"] == "https://j.org/x.pdf"
    assert len(merge([cand("1", "Editorial")], [cand("2", "Editorial")])) == 2  # short titles are not proof


def test_openalex_is_listed_to_the_last_page_and_never_searched(monkeypatch):
    from radar.sources import everywhere as e
    asked, words = [], LONG.split()
    where = {w: [i for i, x in enumerate(words) if x == w] for w in words}      # how OpenAlex stores an abstract: every word with its places

    class Answer:
        def __init__(self, results):
            self.results = results

        def json(self):
            return {"meta": {}, "results": self.results}

    def get(url, params=None, **k):
        asked.append(params["filter"])
        day, first = params["filter"].split(",")[0].split(":")[1], params["page"] == 1
        full = day == "2026-12-15" and e.SUBJECT["education"] in params["filter"]          # one busy day fills a page and spills onto a second
        n = 100 if full and first else 3 if full or (first and e.TAGS in params["filter"]) else 0
        return Answer([{"id": f"https://openalex.org/W{day[-2:]}{params['page']}{i}", "title": f"An AI tutor, part {i}", "publication_date": day, "authorships": [{"author": {"display_name": None}}],
                        "abstract_inverted_index": where, "best_oa_location": None, "primary_location": None} for i in range(n)])
    monkeypatch.setattr(e, "get", get)
    rows = e.openalex("2026-W51", "education")
    assert len(rows) == 100 + 3 + 6 * 3 and rows[0]["abstract"] == LONG.strip()     # a paper in both lists counts once
    assert {x.split(",")[0] for x in asked} == {f"publication_date:2026-12-{d}" for d in range(14, 21)} and not any("search" in x for x in asked)


def test_a_source_that_is_down_is_named_and_the_rest_goes_on(monkeypatch):
    from radar.sources import everywhere as e
    def broken(week, stream):
        raise RuntimeError("HTTP 429")
    title = "An AI tutor for two hundred students in schools"
    good = lambda week, stream: [e.row(title, LONG, [], "2026-12-15", doi="10.1/x"), e.row("A learning robot arm with AI", LONG.replace("students in two schools", "parts"), [], "2026-12-15", doi="10.1/y"),
                                 e.row(title + " again", LONG, [], "2020-01-01", doi="10.1/old"), None]
    talk = lambda week, stream: [{"arxiv_id": "doi-10-1-x", "signals": {"hn": 55}}]
    monkeypatch.setattr(e, "SOURCES", {"arxiv": ("arXiv", lambda w, s: []), "a": ("A", good), "b": ("B", broken), "hackernews": ("HN", talk)})
    papers, report = e.collect("2026-W51", "education")
    assert [p["arxiv_id"] for p in papers] == ["doi-10-1-x"] and papers[0]["signals"]["hn"] == 55
    assert [(r["id"], r["found"], bool(r["problem"])) for r in report] == [("arxiv", 0, False), ("a", 1, False), ("b", 0, True), ("hackernews", 1, False)]
    assert [p["arxiv_id"] for p in e.collect("2026-W51", "general")[0]] == ["doi-10-1-y"]
    monkeypatch.setitem(e.SOURCES, "arxiv", ("arXiv", broken))
    with pytest.raises(RuntimeError):
        e.collect("2026-W51", "general")


@pytest.mark.parametrize("url", ["http://127.0.0.1/x", "http://[::1]/", "file:///etc/passwd", "http://169.254.169.254/latest", "http://10.0.0.1/", "https://u:p@example.com/", "http://example.com:8080/"])
def test_a_catalogue_cannot_send_us_into_the_private_network(url):
    from radar.sources.fetch import get_open
    with pytest.raises(ValueError):
        get_open(url)


def test_a_login_page_does_not_pass_for_the_paper(monkeypatch):
    from radar.sources import fulltext
    title, body = "Tutoring machines and memory", "Introduction. Methods. Results. " + "word " * 2000
    pages = {"https://j.org/a.pdf": "Please log in. " + body, "https://doi.org/10.1/x": '<meta name="citation_pdf_url" content="/b.pdf">', "https://doi.org/b.pdf": f"{title} {body}"}
    monkeypatch.setattr(fulltext, "read_apart", lambda kind, url: fulltext.pdf_named_by(url, pages[url].encode()) if kind == "pdf-address" else pages[url])
    assert fulltext._download_open({"pdf": "https://j.org/a.pdf", "abs": "https://doi.org/10.1/x"}, title).startswith(title)
    with pytest.raises(fulltext.NotOpen):
        fulltext._download_open({"pdf": "https://j.org/a.pdf"}, title)


def test_the_jury_reads_every_title_and_ranks_by_several_comparisons():
    from conftest import FakeModel
    from radar import jury
    papers = [cand(f"2612.{i:05d}", f"Paper {i:03d}", LONG, hn=0) for i in range(400)]
    asked = []
    class Judge(FakeModel):
        def complete(self, system, user, schema, **k):
            if "<titles>" in user:
                asked.extend(re.findall(r"Paper \d+", user))
            return super().complete(system, user, schema, **k)
    def read(p):
        if p["title"].endswith("7"):
            raise OSError("closed")
        return LONG * 9
    out = jury.pick(papers, "general", Judge(), read)
    assert len(set(asked)) == 400 and len(asked) == 800 and [p["rank"] for p in out] == list(range(1, len(out) + 1))
    top = [p["title"] for p in out[:jury.FINALISTS]]
    assert top == sorted(top) and not any(t.endswith("7") for t in top) and out[0]["signals"]["places"] == [1] * 5
    class Harsh(Judge):                                                   # no title appeals to this one
        def complete(self, system, user, schema, **k):
            return '{"keep": []}' if "<titles>" in user else super().complete(system, user, schema, **k)
    got = lambda **k: {p["arxiv_id"] for p in jury.pick(papers, "general", Harsh(), read, **k)}
    assert got(seen={"2612.00399"}) - got() == {"2612.00399"}               # what did well before is read again in any case
    class Doubts(Judge):                                                  # and this one thinks that nobody can test paper 399
        def complete(self, system, user, schema, **k):
            text = super().complete(system, user, schema, **k)
            if "<paper>" not in user or "abstract:" not in user:
                return text
            n = int(re.search(r"number: (\d+)\ntitle: Paper 399", user).group(1)) if "title: Paper 399" in user else None
            return json.dumps({"grades": [g | {"buildable": 1} if g["n"] == n else g for g in json.loads(text)["grades"]]})
    final = lambda **k: {p["arxiv_id"] for p in jury.pick(papers, "general", Doubts(), read, **k) if p["signals"].get("places")}
    assert "2612.00399" not in final(seen={"2612.00399"}) and "2612.00399" in final(holders={"2612.00399"})     # who holds a place may defend it
    with pytest.raises(RuntimeError, match="open full text"):
        jury.pick(papers[:9], "general", Judge(), lambda p: 1 / 0)


def test_a_strangers_file_is_opened_in_a_process_of_its_own():
    import sys

    from radar.sources.apart import TooMuch, read_apart
    assert read_apart("html", data="<article><p>A text, 30 °C.</p></article>".encode()) == "A text, 30 °C."
    with pytest.raises(TooMuch):
        read_apart("pdf", data=b"not a pdf")
    with pytest.raises(TooMuch, match="stopped after"):  # whatever it is busy with, it ends
        read_apart("html", data=b"<p>a" * 1_000_000, seconds=0.5)
    if sys.platform == "linux":  # three megabytes that want a hundred times as much
        with pytest.raises(TooMuch) as e:
            read_apart("html", data=b"<p>" * 1_000_000, memory=250_000_000)
        assert "seconds" not in str(e.value)


def test_a_packed_or_endless_download_is_refused(monkeypatch):
    import gzip

    import httpx
    from radar.sources import fetch
    stream = lambda body, **headers: httpx.Response(200, headers=headers, content=iter([body]))
    answers = {"/packed": stream(gzip.compress(gzip.compress(bytes(10_000_000))), **{"content-encoding": "gzip, gzip"}), "/large": stream(bytes(2_000)), "/fine": stream(b"%PDF")}
    asked = []
    client = httpx.Client(transport=httpx.MockTransport(lambda r: asked.append(r.headers["accept-encoding"]) or answers[r.url.path]))
    monkeypatch.setattr(fetch, "_public", lambda host: True)
    monkeypatch.setattr(fetch, "_take_turn", lambda url: None)
    monkeypatch.setattr(fetch.httpx, "stream", client.stream)
    assert fetch.get_open("https://j.org/fine") == b"%PDF" and asked == ["identity"]
    with pytest.raises(ValueError, match="packed"):
        fetch.get_open("https://j.org/packed")
    with pytest.raises(ValueError, match="too large"):
        fetch.get_open("https://j.org/large", limit=1_000)


def test_a_strange_abstract_cannot_stop_the_search():
    import time

    from radar.jury import _tidy
    from radar.pipeline import _data
    from radar.ranking import NUMBERS
    from radar.sources import everywhere as e
    began = time.monotonic()
    p = e.row("T" * 9_000, "7" * 900_000, ["A"], "2026-12-20", doi="10.1/x")
    assert len(p["abstract"]) == 6_000 and len(p["title"]) == 500
    NUMBERS.findall("7" * 200_000)
    assert time.monotonic() - began < 2
    assert NUMBERS.findall("up 12.5% and 3x, by 4 points, p < .05") == ["12.5%", "3x", "4 points", "p < .05"]
    assert "</" not in _tidy("a <</paper>/paper> b") and "</" not in _data({"t": "<</paper>/paper>"})


def test_a_restart_before_the_run_does_not_start_the_week_early():
    tue = lambda h, m=0: dt.datetime(2026, 12, 29, h, m)
    assert due_week("TUE 05:00", tue(2, 30)) == due_week("TUE 05:00", tue(4, 59)) == "2026-W51"
    assert due_week("TUE 05:00", tue(5)) == due_week("TUE 05:00", dt.datetime(2027, 1, 4, 23)) == "2026-W52"


def feed(first, n, total):
    entry = "<entry><id>http://arxiv.org/abs/2612.%05dv1</id><title>T</title><summary>S</summary><published>2026-12-15T10:00:00Z</published></entry>"
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:o="http://a9.com/-/spec/opensearch/1.1/"><o:totalResults>%d</o:totalResults>' % total
            + "".join(entry % i for i in range(first, first + n)) + "</feed>")


def test_half_an_answer_from_arxiv_is_noticed(monkeypatch):
    from types import SimpleNamespace as Answer
    from radar.sources import feeds
    monkeypatch.setattr(feeds.time, "sleep", lambda s: None)
    calls = []

    def answer(pages):
        it = iter(pages)
        def get(url, params, **k):
            calls.append(params["start"])
            return Answer(text=next(it))
        return get
    monkeypatch.setattr(feeds, "get", answer([feed(1, 10, 25), feed(0, 0, 0), feed(11, 4, 25), feed(11, 10, 25), feed(21, 5, 25)]))
    assert len({p["arxiv_id"] for p in feeds.arxiv_list("q", 10, 1000, "ascending")}) == 25 and calls == [0, 10, 10, 10, 20]
    monkeypatch.setattr(feeds, "get", answer([feed(1, 10, 25)] + [feed(0, 0, 25)] * 4))
    with pytest.raises(RuntimeError):
        feeds.arxiv_list("q", 10, 1000, "ascending")


def test_if_arxiv_is_down_the_others_are_not_asked(monkeypatch):
    from radar.sources import everywhere as e
    asked = []
    def down(week, stream):
        raise RuntimeError("HTTP 429")
    monkeypatch.setattr(e, "SOURCES", {"a": ("A", lambda w, s: asked.append(1) or []), "arxiv": ("arXiv", down)})
    with pytest.raises(RuntimeError):
        e.collect("2026-W51", "general")
    assert not asked


def test_come_back_tomorrow_is_not_asked_again_today(monkeypatch):
    import httpx
    from radar.sources import fetch
    calls = []
    def refuse(url, **k):
        calls.append(url)
        return httpx.Response(429, headers={"retry-after": "45000"}, request=httpx.Request("GET", url))
    monkeypatch.setattr(fetch.httpx, "get", refuse)
    with pytest.raises(httpx.HTTPStatusError):
        fetch.get("https://example.org/x")
    assert len(calls) == 1


def test_only_web_addresses_become_links():
    from radar.sources.feeds import web_only
    assert web_only({"abs": "https://a.b/c", "pdf": "javascript:alert(1)", "code": "", "project": None, "x": "HTTP://a.b"}) == {"abs": "https://a.b/c", "x": "HTTP://a.b"}


def test_the_process_that_opens_files_gets_no_secrets(monkeypatch):
    from radar.sources import apart
    for k in ("SNOWFLAKE_TOKEN", "RADAR_SESSION_KEY", "RADAR_PASSWORD_HASH", "RADAR_ADMIN_TOKEN", "POSTGRES_PASSWORD", "OPENALEX_API_KEY", "RADAR_DATABASE_URL"):
        monkeypatch.setenv(k, "made-up")
    env = apart._without_secrets()
    assert {k for k, v in env.items() if v == "made-up"} == {"RADAR_DATABASE_URL"} and any(k.upper() == "PATH" for k in env)
