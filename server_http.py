"""Remote (HTTP) entrypoint for the Garmin MCP server.

Same tools as garmin_mcp.py, served over Streamable HTTP so claude.ai / mobile
can use it as a custom connector.

Auth: the MCP endpoint lives at /<MCP_SECRET>/mcp. Anyone without the secret
gets 404. Keep the full URL private (it acts as the password).

Env:
  GARMIN_API_KEY   Garmin Personal API key
  MCP_SECRET       long random string (>= 32 chars)
  PORT             listen port (default 7860, Hugging Face Spaces default)
"""

import os
import sys

import uvicorn
from starlette.responses import PlainTextResponse

from garmin_mcp import mcp

try:  # mcp >= 2
    from mcp.server.transport_security import TransportSecuritySettings
except ImportError:  # pragma: no cover
    TransportSecuritySettings = None

SECRET = os.environ.get("MCP_SECRET", "")
if len(SECRET) < 32 or not SECRET.replace("-", "").replace("_", "").isalnum():
    sys.exit("MCP_SECRET must be >= 32 chars, letters/digits/-/_ only")
if not os.environ.get("GARMIN_API_KEY"):
    sys.exit("GARMIN_API_KEY not set")

kwargs = dict(
    streamable_http_path=f"/{SECRET}/mcp",
    stateless_http=True,
    json_response=True,
)
if TransportSecuritySettings is not None:
    # Behind the host's HTTPS proxy the Host header varies; the secret path is the guard.
    kwargs["transport_security"] = TransportSecuritySettings(enable_dns_rebinding_protection=False)

app = mcp.streamable_http_app(**kwargs)


async def health(request):
    return PlainTextResponse("ok")


app.add_route("/", health)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", "7860")),
                access_log=False)  # access log would print the secret path
