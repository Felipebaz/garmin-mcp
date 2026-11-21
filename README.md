# Garmin MCP

Personal, read-only MCP server for the [Garmin Connect Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api).

Tools: `sleep`, `sleep_range`, `hrv`, `hrv_range`, `body_battery`, `stress`, `steps`,
`daily_summary`, `activities`, `activity_details`, `raw_get`.

## Local (stdio)

```
pip install -r requirements.txt
GARMIN_API_KEY=... python garmin_mcp.py
```

## Remote (Streamable HTTP, e.g. Render free tier)

Env vars (set as secrets on the host, never commit them):

- `GARMIN_API_KEY` – Garmin Personal API key
- `MCP_SECRET` – random string, >= 32 chars (`python -c "import secrets; print(secrets.token_urlsafe(32))"`)

MCP endpoint: `https://<host>/<MCP_SECRET>/mcp` (anything else returns 404). `/` is a health check.
