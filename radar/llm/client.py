"""One small interface over the models: ask for JSON that fits a contract, get a checked object back.

Providers
  snowflake   Snowflake Cortex, over REST or SQL. Used whenever it is configured.
  claude-cli  The `claude` command on this machine, tools off. Opt in: it uses your own Claude plan.
  none        No model. Discovery and ranking still run; writing steps wait.
"""
from __future__ import annotations

import json
import logging
import os
import random
import re
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Callable, Protocol, TypeVar
from urllib.parse import quote, urlsplit

import httpx
from pydantic import BaseModel, ValidationError

from ..config import Settings, get_settings

M = TypeVar("M", bound=BaseModel)
# Limits such as maxLength are often rejected in structured-output schemas. We drop them there and check them here.
_UNSUPPORTED = {"maxLength", "minLength", "maxItems", "minItems", "maximum", "minimum", "exclusiveMinimum", "exclusiveMaximum",
                "default", "title", "pattern", "format"}


log = logging.getLogger("radar.model")

class ModelUnavailable(RuntimeError):
    """No model is set up, or it refuses us in a way that retrying will not fix."""


class ModelBusy(RuntimeError):
    """Rate limit or a temporary fault. Worth another try later."""


def portable_schema(model: type[BaseModel]) -> dict:
    """The contract as plain JSON Schema: references written out in place, limits removed, every field required."""
    full = model.model_json_schema()
    defs = full.get("$defs", {})

    def walk(node, in_properties=False):
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node and not in_properties:
            return walk(defs[node["$ref"].rsplit("/", 1)[1]])
        out = {k: walk(v, k == "properties") for k, v in node.items() if in_properties or (k not in _UNSUPPORTED and k != "$defs")}
        if not in_properties and out.get("type") == "object" and "properties" in out:
            out["additionalProperties"] = False
            out["required"] = list(out["properties"])
        return out
    return walk(full)


class Provider(Protocol):
    name: str

    def complete(self, system: str, user: str, schema: dict | None, *, code: bool = False) -> str: ...


_counting = threading.Lock()
USED = {"calls": 0, "tokens_in": 0, "tokens_out": 0}  # tokens this process has asked Snowflake for; the account pays for them


def _count(usage: dict | None) -> None:
    with _counting:
        USED["calls"] += 1
        USED["tokens_in"] += int((usage or {}).get("prompt_tokens") or 0)
        USED["tokens_out"] += int((usage or {}).get("completion_tokens") or 0)


class SnowflakeCortex:
    """Two ways to the same models: the REST API, and the SQL function AI_COMPLETE for accounts that may not use REST."""
    MAX_TOKENS = 32000  # what the model thinks before it answers counts too; with 16000, two of thirteen long programs were cut off
    _sql_only: set[str] = set()  # accounts that refused REST, so we do not ask again

    def __init__(self, s: Settings, transport: httpx.BaseTransport | None = None):
        at = urlsplit(s.snowflake_account_url)
        if at.scheme != "https" or not (at.hostname or "").endswith((".snowflakecomputing.com", ".snowflakecomputing.cn")):
            raise ModelUnavailable("SNOWFLAKE_ACCOUNT_URL must look like https://<account>.snowflakecomputing.com")  # the token goes nowhere else
        self.s = s
        self.name, self.code_name = (f"Snowflake Cortex ({m})" for m in (s.snowflake_model, s.snowflake_code_model))
        self.http = httpx.Client(timeout=300, transport=transport, headers={
            "Authorization": f"Bearer {s.snowflake_token}", "Accept": "application/json",
            "X-Snowflake-Authorization-Token-Type": s.snowflake_token_type})

    def complete(self, system, user, schema, *, code=False):
        model, url = self.s.snowflake_code_model if code else self.s.snowflake_model, self.s.snowflake_account_url
        if self.s.snowflake_api != "sql" and url not in self._sql_only:
            try:
                return self._rest(model, system, user, schema)
            except ModelUnavailable as e:
                if self.s.snowflake_api == "rest" or "not allowed to access this endpoint" not in str(e):
                    raise
                self._sql_only.add(url)
        return self._sql(model, system, user)

    def _send(self, method: str, path: str, body: dict | None = None) -> httpx.Response:
        for attempt in range(5):
            try:
                r = self.http.request(method, self.s.snowflake_account_url + path, json=body)
            except httpx.TransportError as e:
                fault = f"cannot reach Snowflake: {type(e).__name__}"
            else:
                if r.status_code in (200, 202):
                    return r
                detail = r.text[:300]
                if r.status_code in (401, 402, 403, 404, 422) or (r.status_code == 400 and "throttled" not in detail):
                    raise ModelUnavailable(f"Snowflake refused the request (HTTP {r.status_code}): {detail}")
                fault = f"HTTP {r.status_code}"
            if attempt < 4:
                time.sleep(min(40, 2 ** (attempt + 1)) * (0.5 + random.random() / 2))
        raise ModelBusy(f"Snowflake Cortex is busy: {fault}")

    def _rest(self, model: str, system: str, user: str, schema: dict | None) -> str:
        body: dict = {"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                      "max_completion_tokens": self.MAX_TOKENS}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "answer", "schema": schema}}
        got = self._send("POST", "/api/v2/cortex/v1/chat/completions", body).json()
        _count(got.get("usage"))
        choice = (got.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content")
        if not text:
            raise ModelBusy("Snowflake returned an empty answer")
        if choice.get("finish_reason") == "length":
            raise ValueError("the answer was cut off at the token limit")
        return text

    def _sql(self, model: str, system: str, user: str) -> str:
        """All texts travel as bound values, never inside the statement. AI_COMPLETE can enforce a schema too, but then one answer in five came
        back as an empty form full of zeros (December 2026). `ask` puts the schema in the prompt and checks the answer, which works better."""
        values = [model, f"{system}\n\n{user}", json.dumps({"max_tokens": self.MAX_TOKENS})]
        args = "model => ?, prompt => ?, model_parameters => PARSE_JSON(?)::OBJECT"
        body = {"statement": f"SELECT AI_COMPLETE({args}, show_details => TRUE, return_error_details => TRUE)", "timeout": 900,
                "warehouse": self.s.snowflake_warehouse, "bindings": {str(i): {"type": "TEXT", "value": v} for i, v in enumerate(values, 1)}}
        if self.s.snowflake_role:
            body["role"] = self.s.snowflake_role
        r, end = self._send("POST", "/api/v2/statements", body), time.monotonic() + 960
        while r.status_code == 202:  # still running
            if time.monotonic() > end:
                raise ModelBusy("Snowflake took longer than 16 minutes")
            time.sleep(1)
            r = self._send("GET", f"/api/v2/statements/{quote(r.json()['statementHandle'], safe='')}")
        answer = json.loads(r.json()["data"][0][0] or "{}")
        if answer.get("error"):
            raise ModelBusy(f"Snowflake could not answer: {str(answer['error'])[:300]}")
        value = answer.get("value", answer)
        value = json.loads(value) if isinstance(value, str) else value or {}
        _count(value.get("usage"))
        if (value.get("usage") or {}).get("completion_tokens", 0) >= self.MAX_TOKENS:
            raise ValueError("the answer was cut off at the token limit")
        if not (text := ((value.get("choices") or [{}])[0].get("messages") or "").strip()):
            raise ModelBusy("Snowflake returned an empty answer")
        return text


class ClaudeCLI:
    def __init__(self, s: Settings):
        exe = shutil.which("claude")
        if not exe:
            raise ModelUnavailable("the `claude` command is not installed")
        self.exe, self.model = exe, s.claude_cli_model
        self.name = f"Claude CLI ({s.claude_cli_model})"

    def complete(self, system, user, schema, *, code=False):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDECODE", "SNOWFLAKE_", "RADAR_"))}
        with tempfile.TemporaryDirectory() as cwd:  # an empty folder: no project files or instructions leak in
            # On Windows `claude` is a .cmd script, which cuts multi-line arguments short. Long text goes through a file and stdin.
            rules = os.path.join(cwd, "system.txt")
            with open(rules, "w", encoding="utf-8") as f:
                f.write(system)
            cmd = [self.exe, "-p", "--model", self.model, "--tools", "", "--strict-mcp-config", "--setting-sources", "",
                   "--no-session-persistence", "--output-format", "json", "--system-prompt-file", rules]
            try:
                r = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", timeout=600, cwd=cwd, env=env)
            except subprocess.TimeoutExpired as e:
                raise ModelBusy("the Claude CLI took longer than 10 minutes") from e
        try:
            out = json.loads(r.stdout)
        except json.JSONDecodeError as e:
            raise ModelBusy(f"the Claude CLI failed (exit {r.returncode}): {(r.stderr or r.stdout)[:300]}") from e
        if out.get("is_error"):
            raise ModelBusy(f"the Claude CLI reported an error: {str(out.get('result'))[:300]}")
        return out.get("result") or ""


def get_provider(s: Settings | None = None) -> Provider:
    s = s or get_settings()
    choice = s.llm_provider.lower()
    if choice == "auto":
        choice = "snowflake" if s.snowflake_account_url and s.snowflake_token else "none"
    if choice == "snowflake":
        if not (s.snowflake_account_url and s.snowflake_token):
            raise ModelUnavailable("set SNOWFLAKE_ACCOUNT_URL and SNOWFLAKE_TOKEN in .env")
        return SnowflakeCortex(s)
    if choice == "claude-cli":
        return ClaudeCLI(s)
    raise ModelUnavailable("no model is set up: add your Snowflake details to .env")


def _json_in(text: str, model: type[BaseModel]) -> str:
    """The JSON object in an answer that may have a code fence or a sentence around it. If only a program was asked for, a bare program will do."""
    t = text.strip()
    if t.startswith("{"):
        return t
    if set(model.model_fields) == {"code"} and (programs := re.findall(r"```(?:python|py)\s*\n(.*?)\n```", t, re.S)):
        return json.dumps({"code": max(programs, key=len)})
    return t[t.find("{"): t.rfind("}") + 1] or t


def ask(provider: Provider, model: type[M], system: str, user: str, *, tries: int = 3, code: bool = False,
        check: Callable[[M], list[str]] | None = None) -> M:
    """Ask, check against the contract, and send the exact complaint back if it does not fit.
    `check` adds complaints about the content. An answer that still has some after the last try is returned: the caller decides what to do with it."""
    schema, prompt, error, answer = portable_schema(model), user, None, None
    # Say the limits in words too: providers enforce the shape at best, never the lengths.
    system = f"{system}\n\nAnswer with one JSON object that fits this JSON Schema, including every length limit:\n{json.dumps(model.model_json_schema())}"
    for _ in range(tries):
        text, task = provider.complete(system, prompt, schema, code=code), user
        try:
            answer = model.model_validate_json(_json_in(text, model))
            if not (complaints := check(answer) if check else []):
                return answer
            error = "; ".join(complaints[:12])
        except ValidationError as e:
            error = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:12])
            if len(text) < 20000 and all(x["type"] == "string_too_long" for x in e.errors()):
                task = "Shorten the texts named below and change nothing else."  # no need to pay for the whole paper again
        log.info("asked again: %s", error[:200])
        prompt = f"{task}\n\nYour last answer did not fit. Fix exactly these problems and answer again in full:\n{error}\n\nLast answer:\n{text[:20000]}"
    if answer is not None:
        return answer
    raise ValueError(f"the model's answer never fitted the contract: {error}")
