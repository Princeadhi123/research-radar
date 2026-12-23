"""All settings come from the environment (or a local .env). Nothing secret lives in code."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _read_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if path.is_file():
        for raw in path.read_text(encoding="utf-8-sig").splitlines():
            line = raw.strip().removeprefix("export ")
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                out[key.strip()] = value.strip().strip('"').strip("'")
    return {k: v for k, v in out.items() if v}


for _k, _v in _read_dotenv(ROOT / ".env").items():
    os.environ.setdefault(_k, _v)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name) or default  # a line left empty in .env means the default


def _snowflake(*names: str) -> str:
    """A Snowflake setting: from here, else from the .env of another project that RADAR_SNOWFLAKE_ENV points to.
    Only the names asked for are taken from that file. The secret stays there and is never copied."""
    other = _read_dotenv(Path(p)) if (p := _env("RADAR_SNOWFLAKE_ENV")) else {}
    return next((v for src in (os.environ, other) for n in names if (v := src.get(n))), "")


def _snowflake_url() -> str:
    url = _snowflake("SNOWFLAKE_ACCOUNT_URL", "SNOWFLAKE_ACCOUNT_HOST").rstrip("/")
    return url if not url or "://" in url else f"https://{url}"


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("RADAR_DATABASE_URL", f"sqlite:///{(ROOT / 'data' / 'radar.db').as_posix()}"))
    # auto = Snowflake if configured, else the local Claude CLI if enabled, else no model.
    llm_provider: str = field(default_factory=lambda: _env("RADAR_LLM_PROVIDER", "auto"))
    snowflake_account_url: str = field(default_factory=_snowflake_url)
    snowflake_token: str = field(default_factory=lambda: _snowflake("SNOWFLAKE_TOKEN", "SNOWFLAKE_PAT"), repr=False)
    snowflake_token_type: str = field(default_factory=lambda: _env("SNOWFLAKE_TOKEN_TYPE", "PROGRAMMATIC_ACCESS_TOKEN"))
    snowflake_model: str = field(default_factory=lambda: _env("SNOWFLAKE_MODEL", "claude-sonnet-5-5"))
    snowflake_code_model: str = field(default_factory=lambda: _env("SNOWFLAKE_CODE_MODEL", "claude-opus-5-5"))
    # auto = the REST API, or plain SQL (AI_COMPLETE) if the account may not use REST. rest or sql = only that one.
    snowflake_api: str = field(default_factory=lambda: _env("SNOWFLAKE_API", "auto"))
    snowflake_warehouse: str = field(default_factory=lambda: _snowflake("SNOWFLAKE_WAREHOUSE") or "COMPUTE_WH")
    snowflake_role: str = field(default_factory=lambda: _snowflake("SNOWFLAKE_ROLE"))
    claude_cli_model: str = field(default_factory=lambda: _env("RADAR_CLAUDE_CLI_MODEL", "sonnet"))
    # Generated code only ever runs inside a container. There is no "run it on the host" switch.
    sandbox_image: str = field(default_factory=lambda: _env("RADAR_SANDBOX_IMAGE", "radar-sandbox:latest"))
    sandbox_timeout: int = field(default_factory=lambda: int(_env("RADAR_SANDBOX_TIMEOUT", "180")))
    sandbox_memory: str = field(default_factory=lambda: _env("RADAR_SANDBOX_MEMORY", "2g"))
    sandbox_cpus: str = field(default_factory=lambda: _env("RADAR_SANDBOX_CPUS", "2"))
    # A server on the internet needs both; `radar password` makes the first. Behind the proxy the visitor's address comes from it.
    password_hash: str = field(default_factory=lambda: _env("RADAR_PASSWORD_HASH"), repr=False)
    session_key: str = field(default_factory=lambda: _env("RADAR_SESSION_KEY"), repr=False)
    behind_proxy: bool = field(default_factory=lambda: _env("RADAR_BEHIND_PROXY") == "1")
    admin_token: str = field(default_factory=lambda: _env("RADAR_ADMIN_TOKEN"), repr=False)
    top_n: int = field(default_factory=lambda: int(_env("RADAR_TOP_N", "3")))
    # A week runs Monday to Sunday; the weekly job covers the last complete one.
    schedule_utc: str = field(default_factory=lambda: _env("RADAR_SCHEDULE_UTC", "TUE 05:00"))


def get_settings() -> Settings:
    return Settings()
