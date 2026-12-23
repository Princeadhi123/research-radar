"""Print the Snowflake settings in use, for a pipe to a server and nowhere else: it refuses to write to a screen."""
import sys

from .config import get_settings


def lines() -> list[str]:
    s = get_settings()
    if not (s.snowflake_account_url and s.snowflake_token):
        raise SystemExit("No Snowflake settings found on this computer")
    return [f"SNOWFLAKE_ACCOUNT_URL={s.snowflake_account_url}", f"SNOWFLAKE_TOKEN={s.snowflake_token}", f"SNOWFLAKE_TOKEN_TYPE={s.snowflake_token_type}",
            f"SNOWFLAKE_MODEL={s.snowflake_model}", f"SNOWFLAKE_CODE_MODEL={s.snowflake_code_model}", f"SNOWFLAKE_API={s.snowflake_api}",
            f"SNOWFLAKE_WAREHOUSE={s.snowflake_warehouse}", f"SNOWFLAKE_ROLE={s.snowflake_role}"]


if __name__ == "__main__":
    if sys.stdout.isatty():
        raise SystemExit("This prints secrets, so it only writes into a pipe.")
    sys.stdout.reconfigure(newline="\n")
    print("\n".join(lines()))
