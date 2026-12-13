"""MCP server for the Garmin Connect Personal API (read-only).

Env:
  GARMIN_API_KEY                 Personal API key (connect.garmin.com -> Settings -> Personal API Key)
  GARMIN_PERSONAL_API_BASE_URL   optional, default https://personal.connectapi.garmin.com
  GARMIN_TOKEN_CACHE             optional, file for the bearer token (default: <tmp>/garmin_mcp_token.json)

Dates are YYYY-MM-DD, ranges inclusive. Omitted dates default to today / last 7 days.
"""

import base64
import json
import os
import tempfile
import time
from datetime import date, timedelta
from typing import Any

import httpx
try:  # mcp >= 2
    from mcp.server.mcpserver import MCPServer as FastMCP
except ImportError:  # mcp 1.x
    from mcp.server.fastmcp import FastMCP

BASE_URL = os.environ.get(
    "GARMIN_PERSONAL_API_BASE_URL", "https://personal.connectapi.garmin.com"
).rstrip("/")
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
REFRESH_MARGIN_S = 3600  # renew token when < 1h left
TOKEN_CACHE = os.environ.get(
    "GARMIN_TOKEN_CACHE", os.path.join(tempfile.gettempdir(), "garmin_mcp_token.json")
)

mcp = FastMCP("garmin")
_http = httpx.Client(base_url=BASE_URL, timeout=30)
_token: dict[str, Any] = {"value": None, "exp": 0.0}


# ---------------------------------------------------------------- auth

def _jwt_exp(token: str) -> float:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    return float(json.loads(base64.urlsafe_b64decode(payload))["exp"])


class AuthError(Exception):
    pass


def _token_fresh() -> bool:
    return bool(_token["value"]) and _token["exp"] - time.time() > REFRESH_MARGIN_S


def _load_cached_token() -> None:
    # Survives process restarts (stdio sessions, container restarts without a wipe).
    try:
        with open(TOKEN_CACHE) as f:
            data = json.load(f)
        _token.update(value=data["value"], exp=float(data["exp"]))
    except (OSError, ValueError, KeyError, TypeError):
        pass


def _save_cached_token() -> None:
    try:
        with open(TOKEN_CACHE, "w") as f:
            json.dump(_token, f)
    except OSError:
        pass


def _bearer() -> str:
    if _token_fresh():
        return _token["value"]
    _load_cached_token()
    if _token_fresh():
        return _token["value"]
    key = os.environ.get("GARMIN_API_KEY")
    if not key:
        raise AuthError("GARMIN_API_KEY not set")
    for attempt in range(3):
        r = _http.post(TOKEN_PATH, headers={"Authorization": f"ApiKey {key}", "Accept": "*/*"})
        if r.status_code != 429 or attempt == 2:
            break
        try:
            wait = min(float(r.headers.get("Retry-After", "")), 10.0)
        except ValueError:
            wait = 2.0 * (attempt + 1)
        time.sleep(wait)
    if r.status_code >= 400:
        raise AuthError(f"Token request failed: {r.status_code} {r.text[:300]}")
    tok = r.text.strip()  # body is the raw JWT, not JSON
    _token.update(value=tok, exp=_jwt_exp(tok))
    _save_cached_token()
    return tok


def _get(path: str, params: dict | None = None) -> str:
    params = {k: v for k, v in (params or {}).items() if v is not None}
    for attempt in range(2):
        try:
            bearer = _bearer()
        except AuthError as e:
            return f"Auth error: {e}"
        r = _http.get(
            path,
            params=params,
            headers={"Authorization": f"Bearer {bearer}", "Accept": "application/json"},
        )
        if r.status_code == 401 and attempt == 0:
            _token.update(value=None, exp=0.0)  # force new token, retry once
            try:
                os.remove(TOKEN_CACHE)
            except OSError:
                pass
            continue
        break
    if r.status_code >= 400:
        return f"Error {r.status_code} on GET {path}: {r.text[:500]}"
    if not r.content:
        return "No data."
    try:
        return json.dumps(r.json(), ensure_ascii=False)
    except ValueError:
        return r.text


# ---------------------------------------------------------------- date helpers

def _day(d: str | None) -> str:
    return d or date.today().isoformat()


def _range(start: str | None, end: str | None, default_days: int = 7) -> tuple[str, str]:
    e = end or date.today().isoformat()
    s = start or (date.fromisoformat(e) - timedelta(days=default_days - 1)).isoformat()
    return s, e


# ---------------------------------------------------------------- tools

@mcp.tool()
def sleep(day: str | None = None) -> str:
    """Sleep for one night (stages, duration, score). `day` = YYYY-MM-DD of the
    wake-up date; default today (i.e. last night)."""
    return _get("/sleep-service/sleep/dailySleep", {"date": _day(day)})


@mcp.tool()
def sleep_range(start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily sleep summaries for a date range (YYYY-MM-DD, inclusive, max ~31 days).
    Default: last 7 days."""
    s, e = _range(start_date, end_date)
    return _get("/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": s, "endDate": e})


@mcp.tool()
def hrv(day: str | None = None) -> str:
    """Overnight HRV for one date (YYYY-MM-DD, default today): nightly avg, baseline, status."""
    return _get(f"/hrv-service/hrv/{_day(day)}")


@mcp.tool()
def hrv_range(start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily HRV summaries for a date range (YYYY-MM-DD, inclusive). Default: last 7 days."""
    s, e = _range(start_date, end_date)
    return _get(f"/hrv-service/hrv/daily/{s}/{e}")


@mcp.tool()
def body_battery(start_date: str | None = None, end_date: str | None = None) -> str:
    """Body Battery daily reports (charged/drained, highs/lows) for a date range
    (YYYY-MM-DD, inclusive). Default: last 7 days."""
    s, e = _range(start_date, end_date)
    return _get("/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": s, "endDate": e})


@mcp.tool()
def stress(start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily stress stats for a date range (YYYY-MM-DD, inclusive, max 28 days). Default: last 7 days."""
    s, e = _range(start_date, end_date)
    return _get(f"/usersummary-service/stats/stress/daily/{s}/{e}")


@mcp.tool()
def steps(start_date: str | None = None, end_date: str | None = None) -> str:
    """Daily step counts for a date range (YYYY-MM-DD, inclusive, max 28 days). Default: last 7 days."""
    s, e = _range(start_date, end_date)
    return _get(f"/usersummary-service/stats/steps/daily/{s}/{e}")


@mcp.tool()
def daily_summary(start_date: str | None = None, end_date: str | None = None) -> str:
    """Full daily summaries (steps, calories, resting HR, stress, intensity minutes...)
    for a date range (YYYY-MM-DD, inclusive). Same start and end = one day. Default: today."""
    s, e = _range(start_date, end_date, default_days=1)
    return _get("/usersummary-service/v2/dailysummaries", {"startDate": s, "endDate": e})


@mcp.tool()
def activities(
    limit: int = 20,
    start: int = 0,
    start_date: str | None = None,
    end_date: str | None = None,
    activity_type: str | None = None,
) -> str:
    """List recent activities (newest first). Optional filters: date range
    (YYYY-MM-DD) and activity_type (e.g. 'running', 'cycling'). `start` = pagination offset."""
    return _get(
        "/activitylist-service/activities/search/activities",
        {
            "start": start,
            "limit": limit,
            "startDate": start_date,
            "endDate": end_date,
            "activityType": activity_type,
        },
    )


@mcp.tool()
def activity_details(activity_id: int) -> str:
    """Full details of one activity by its numeric ID (get IDs from `activities`)."""
    return _get(f"/activity-service/activity/{int(activity_id)}")


@mcp.tool()
def raw_get(path: str, params: dict[str, str] | None = None) -> str:
    """Escape hatch: GET any Personal API path (e.g. '/wellness-service/...') with
    optional query params. Use only if no other tool covers the data."""
    if not path.startswith("/"):
        path = "/" + path
    return _get(path, params)


if __name__ == "__main__":
    mcp.run()  # stdio
