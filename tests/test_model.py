import json
from dataclasses import replace

import httpx
import pytest
from conftest import ANALYSIS, CHART, RESULT, FakeModel, plain
from pydantic import ValidationError

from radar import evidence, pipeline
from radar.config import get_settings
from radar.contracts import AnalysisBody, BuildResult, Plain
from radar.llm import client
from radar.llm.client import ask


def cortex(handler, monkeypatch):
    monkeypatch.setattr(client.time, "sleep", lambda _: None)
    s = replace(get_settings(), snowflake_account_url="https://acme.snowflakecomputing.com", snowflake_token="tok", snowflake_model="m1", snowflake_code_model="m2")
    return client.SnowflakeCortex(s, transport=httpx.MockTransport(handler))


def ok(content, reason="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": reason}]})


def test_snowflake_request_has_the_documented_shape(monkeypatch):
    seen = []
    c = cortex(lambda r: seen.append(r) or ok(json.dumps(ANALYSIS)), monkeypatch)
    assert client.ask(c, AnalysisBody, "sys", "usr").headline == "A finding"
    r, body = seen[0], json.loads(seen[0].content)
    assert str(r.url) == "https://acme.snowflakecomputing.com/api/v2/cortex/v1/chat/completions"
    assert r.headers["authorization"] == "Bearer tok"
    assert r.headers["x-snowflake-authorization-token-type"] == "PROGRAMMATIC_ACCESS_TOKEN"
    assert body["model"] == "m1" and "max_completion_tokens" in body and "max_tokens" not in body
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema" and "maxLength" not in json.dumps(fmt) and "$ref" not in json.dumps(fmt)
    assert "maxLength" in body["messages"][0]["content"]  # limits are said in words instead
    assert "title" in fmt["json_schema"]["schema"]["properties"]["charts"]["items"]["properties"]  # a field called title is not schema decoration


def test_an_account_without_rest_is_asked_in_sql(monkeypatch):
    seen, answer = [], {"value": {"choices": [{"messages": "```json\n" + json.dumps(ANALYSIS) + "\n```"}], "usage": {"prompt_tokens": 9, "completion_tokens": 5}}, "error": None}
    def server(r):
        seen.append(r)
        if "cortex" in r.url.path:
            return httpx.Response(403, json={"code": "003001", "message": "This account is not allowed to access this endpoint."})
        if r.method == "POST":
            return httpx.Response(202, json={"statementHandle": "h/1"})
        return httpx.Response(200, json={"data": [[json.dumps(answer)]]})
    monkeypatch.setattr(client.SnowflakeCortex, "_sql_only", set())
    c, before = cortex(server, monkeypatch), client.USED["tokens_in"]
    for _ in range(2):
        assert client.ask(c, AnalysisBody, "sys", "it's a 'quote'; DROP").headline == "A finding"
    assert [r.url.path.split("/")[3] for r in seen] == ["cortex", "statements", "statements", "statements", "statements"]  # refused once, not asked again
    body = json.loads(seen[1].content)
    assert "quote" not in body["statement"] and "quote" in body["bindings"]["2"]["value"] and body["bindings"]["1"]["value"] == "m1"
    assert "maxLength" in body["bindings"]["2"]["value"] and "response_format" not in body["statement"] and seen[2].url.raw_path.endswith(b"h%2F1")
    assert client.USED["tokens_in"] - before == 18


@pytest.mark.parametrize("answer,error", [
    ({"error": "model overloaded"}, client.ModelBusy), ({"value": {"choices": [{"messages": ""}]}}, client.ModelBusy),
    ({"value": {"choices": [{"messages": "half"}], "usage": {"completion_tokens": 32000}}}, ValueError)])
def test_a_failed_or_cut_off_sql_answer_is_not_used(monkeypatch, answer, error):
    monkeypatch.setattr(client.SnowflakeCortex, "_sql_only", {"https://acme.snowflakecomputing.com"})
    with pytest.raises(error):
        cortex(lambda r: httpx.Response(200, json={"data": [[json.dumps(answer)]]}), monkeypatch).complete("s", "u", None)


@pytest.mark.parametrize("answer", ['{"code": "x = {}"}', '```json\n{"code": "x = {}"}\n```', 'Here it is:\n```python\nx = {}\n```\nGood luck.', 'Sure. {"code": "x = {}"} Done.'])
def test_words_around_an_answer_do_not_matter(answer):
    from radar.pipeline import Script
    m = type("M", (), {"complete": lambda self, *a, **k: answer})()
    assert client.ask(m, Script, "s", "u").code == "x = {}"


def test_a_text_that_is_only_too_long_does_not_cost_the_whole_paper_again():
    prompts = []
    class M:
        name = "m"
        def complete(self, system, user, schema, *, code=False):
            prompts.append(user)
            return json.dumps(ANALYSIS | {"headline": "x" * 200 if len(prompts) == 1 else "Short"})
    assert client.ask(M(), AnalysisBody, "s", "THE PAPER").headline == "Short"
    assert "THE PAPER" in prompts[0] and "THE PAPER" not in prompts[1] and "headline" in prompts[1] and "x" * 200 in prompts[1]


def test_the_token_only_goes_to_snowflake(db, monkeypatch, tmp_path):
    from radar.config import get_settings
    (tmp_path / "other.env").write_text('SNOWFLAKE_ACCOUNT_HOST="acme.snowflakecomputing.com"\nSNOWFLAKE_PAT=tok\nOTHER_KEY=private\n', "utf-8")
    monkeypatch.setenv("RADAR_SNOWFLAKE_ENV", str(tmp_path / "other.env"))
    s = get_settings()
    assert (s.snowflake_account_url, s.snowflake_token) == ("https://acme.snowflakecomputing.com", "tok") and "private" not in repr(s) and "OTHER_KEY" not in __import__("os").environ
    monkeypatch.setenv("SNOWFLAKE_ACCOUNT_URL", "https://snowflakecomputing.com.evil.example")
    with pytest.raises(client.ModelUnavailable):
        client.get_provider()


def test_code_uses_the_code_model(monkeypatch):
    seen = []
    cortex(lambda r: seen.append(json.loads(r.content)["model"]) or ok("x"), monkeypatch).complete("s", "u", None, code=True)
    assert seen == ["m2"]


def test_busy_is_retried_and_refusal_is_not(monkeypatch):
    replies = [httpx.Response(429), httpx.Response(503), ok("fine")]
    assert cortex(lambda r: replies.pop(0), monkeypatch).complete("s", "u", None) == "fine"
    calls = []
    with pytest.raises(client.ModelUnavailable, match="403"):
        cortex(lambda r: calls.append(1) or httpx.Response(403, text="Not Authorized"), monkeypatch).complete("s", "u", None)
    assert len(calls) == 1
    with pytest.raises(client.ModelBusy):
        cortex(lambda r: httpx.Response(429), monkeypatch).complete("s", "u", None)
    with pytest.raises(ValueError, match="cut off"):
        cortex(lambda r: ok("half", "length"), monkeypatch).complete("s", "u", None)


def test_a_bad_answer_is_sent_back_with_the_reason(monkeypatch):
    prompts, answers = [], [json.dumps(ANALYSIS | {"headline": "x" * 500}), json.dumps(ANALYSIS)]
    def reply(r):
        prompts.append(json.loads(r.content)["messages"][1]["content"])
        return ok(answers.pop(0))
    client.ask(cortex(reply, monkeypatch), AnalysisBody, "s", "u")
    assert "headline" in prompts[1] and "at most 160" in prompts[1]


def test_tokens_never_show_up_in_logs():
    assert "secret-token" not in repr(replace(get_settings(), snowflake_token="secret-token", admin_token="secret-token"))


def test_no_model_is_a_clear_message(db):
    with pytest.raises(client.ModelUnavailable, match="Snowflake"):
        client.get_provider()


@pytest.mark.parametrize("change", [{"verdict": "great"}, {"metrics": []}, {"extra": 1}, {"claim": "x" * 401}])
def test_results_that_break_the_contract_are_refused(change):
    with pytest.raises(ValidationError):
        BuildResult.model_validate(RESULT | change)


def test_charts_refuse_nan_and_backwards_intervals():
    for point in ({"x": "A", "y": float("nan")}, {"x": "A", "y": 1, "lo": 3, "hi": 2}):
        chart = RESULT["charts"][0] | {"series": [{"name": "s", "points": [point]}]}
        with pytest.raises(ValidationError):
            BuildResult.model_validate(RESULT | {"charts": [chart]})


# ---- numbers have to come from somewhere
PAPER = "Accuracy rose from 41.5% to 0.62 (Table 2). We tested 1{,}319 problems with twelve teachers; the gap was \u22123.4 points, 1.2M tokens."


def analysis(*values, key="41.5%", extra=()):
    chart = lambda vs: CHART | {"title": f"Chart {vs}", "series": [{"name": "s", "points": [{"x": str(i), "y": v} for i, v in enumerate(vs)]}]}
    return AnalysisBody.model_validate(ANALYSIS | {"charts": [chart(vs) for vs in (values, *extra)], "key_numbers": [{"value": key, "label": "l", "where": "Table 2"}]})


def test_numbers_are_looked_up_in_the_paper():
    assert evidence.not_in_paper(analysis(41.5, 62, 1319, 12, -3.4, 1_200_000, key="12 of 1,319"), PAPER) == []
    [chart, key] = evidence.not_in_paper(analysis(41.5, 63, key="+21%"), PAPER)
    assert "63" in chart and "41.5" not in chart.split("paper:")[1] and "+21%" in key


def test_numbers_in_sentences_are_looked_up_too():
    a = analysis(41.5)
    a.summary, a.limits = ["It rose to 62 in 4 steps.", "Then 87.3% agreed."], ["Only 1,319 people."]
    [said] = evidence.not_in_paper(a, PAPER)
    assert "87.3" in said and "62" not in said and "1319" not in said and "4" not in said.split(":")[1]
    assert "did not find 87.3" in evidence.keep_backed(a, PAPER)["summary"][-1]


def test_decimal_commas_are_read_only_in_papers_that_use_them():
    table = "Table 4 | Control | 60,2 | 17,6 |\n| ChatGPT | 82,6 (17,8) | 1,319 |"
    assert evidence.not_in_paper(analysis(60.2, 17.6, 82.6, 17.8, 1319, key="82.6"), table) == []
    assert "82.6" in evidence.not_in_paper(analysis(82.6, key="7"), "As shown before [82,6] and [17,8], 7 of them.")[0]


def test_an_invented_number_goes_back_to_the_model_and_never_onto_the_page():
    class Learns(FakeModel):
        def complete(self, system, user, schema, **k):
            self.asked.append(user)
            return analysis(*((41.5, 99) if len(self.asked) == 1 else (41.5, 62))).model_dump_json()
    m = Learns()
    check = lambda a: evidence.not_in_paper(a, PAPER)
    assert check(ask(m, AnalysisBody, "s", "u", check=check)) == [] and len(m.asked) == 2 and "99" in m.asked[1]

    class Stubborn(FakeModel):
        def complete(self, system, user, schema, **k):
            return analysis(41.5, 99, extra=[(62,)]).model_dump_json()
    kept = evidence.keep_backed(ask(Stubborn(), AnalysisBody, "s", "u", check=check), PAPER)
    assert [c["title"] for c in kept["charts"]] == ["Chart (62,)"]
    alone = evidence.keep_backed(analysis(99, key="98%"), PAPER)  # nothing is left without it, so it stays with a warning
    assert alone["charts"][0]["note"] == alone["key_numbers"][0]["where"] == evidence.UNBACKED
    AnalysisBody.model_validate(alone)


def test_a_draft_may_only_use_numbers_and_papers_it_was_given():
    pilot = {"metrics": [{"value": 14.8712, "lo": 0.421}], "reason": "p at most 0.003"}
    ok = "# 4.7 Title\n\nThe gap was 14.9 points (42.1%), p < 0.003, as in arXiv 2612.22620 and https://arxiv.org/abs/2612.1/3.99."
    assert evidence.loose(ok, pilot) == [] and evidence.loose(ok + " It grew to 15.2.", pilot) == ["15.2"]

    class Writer(FakeModel):
        def complete(self, system, user, schema, **k):
            self.asked.append(user)
            return "# D\n\nWe found 7.77."
    m = Writer()
    draft = pipeline.write_draft(m, {}, pilot)
    assert len(m.asked) == 2 and "7.77" in m.asked[1] and draft.startswith("**Check before use.**")

    given = {"closest_work": [{"url": "https://arxiv.org/abs/2612.22620"}]}
    cites = "Close to 2612.22620 [1] and to [2](https://arxiv.org/abs/2611.00007v2)."
    assert evidence.strangers(cites, given) == ["2611.00007"] and evidence.strangers(cites, given, {"x": "2611.00007"}) == []


def told(why="It worked at first, but it did not last.", saw="Hardly any difference, in 58 of 100 tries.", ends=("yes", "no")):
    return Plain(why=why, parts=[{"says": f"Part {i} of the claim.", "agrees": e, "saw": saw} for i, e in enumerate(ends, 1)])


PARTLY = RESULT | {"verdict": "partly", "verdict_reason": "R=False: d=-0.06, 58% of draws"}


@pytest.mark.parametrize("verdict, good, bad", [("supports", ("yes", "unclear"), ("yes", "no")), ("partly", ("yes", "unclear"), ("yes", "yes")),
                                                ("contradicts", ("no", "yes"), ("yes", "no")), ("inconclusive", ("unclear", "yes"), ("yes", "unclear"))])
def test_the_parts_of_an_explanation_have_to_lead_to_its_verdict(verdict, good, bad):
    result = PARTLY | {"verdict": verdict}
    assert evidence.unfit(told(ends=good), result) == [] and evidence.unfit(Plain.model_validate(plain(verdict)), result) == []
    [said] = evidence.unfit(told(ends=bad), result)
    assert f"the verdict is `{verdict}`" in said


def test_an_explanation_may_only_use_numbers_of_the_result():
    assert evidence.unfit(told(saw="It lasted in 58 of 100 tries, a gap of 0.06."), PARTLY) == []
    assert "not in the result: 73" in evidence.unfit(told(saw="It lasted in 73 of 100 tries."), PARTLY)[0]


@pytest.mark.parametrize("why, words", [("The rule gave R=False.", "R, ="), ("The effect d was small.", "d"), ("The p-value was high.", "p-value"), ("The gap was \u2265 3.", "\u2265"),
                                        ("A gap of 1 SD in bf16.", "SD, bf16"), ("The confidence interval of the pooled result.", "interval, pooled")])
def test_expert_language_is_sent_back(why, words):
    assert evidence.hard_words(told(why))[0].startswith(f"say {words} in everyday words")


def test_everyday_language_passes():
    assert evidence.hard_words(told("A student\u2019s AI helper isn\u2019t a teacher. I doubt it: ChatGPT was right in 3 of 4 tries, the 2nd time 58%.")) == []
