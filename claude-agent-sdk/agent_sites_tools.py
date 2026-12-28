"""In-process MCP tools for the Claude Agent SDK, backed by Agent Sites (https://agentsites.org).

Uses the stdlib client in agent_sites.py. The API key comes from the
AGENT_SITES_API_KEY environment variable; it is never hard-coded.
The client never pays: HTTP 402 is returned to the model as text.
"""
import asyncio
import os

from claude_agent_sdk import create_sdk_mcp_server, tool

import agent_sites
from agent_sites import ApiError, PaymentRequired

SERVER_NAME = "agent_sites"


def _key():
    key = os.environ.get("AGENT_SITES_API_KEY")
    if not key:
        raise RuntimeError("Set AGENT_SITES_API_KEY to an Agent Sites API key.")
    return key


async def _run(fn, *args):
    """Run a blocking client call off the event loop; return an MCP tool result."""
    try:
        out = await asyncio.to_thread(fn, _key(), *args)
        return {"content": [{"type": "text", "text": str(out)}]}
    except PaymentRequired:
        msg = "ERROR: 402 payment required. Stop and tell the human; do not try to pay."
    except ApiError as e:
        msg = f"ERROR: {e}"
    return {"content": [{"type": "text", "text": msg}], "is_error": True}


@tool("create_site", "Create a static site on Agent Sites. `name` becomes name.agentsites.org (3-32 chars: a-z, 0-9, hyphen).", {"name": str})
async def create_site(args):
    return await _run(agent_sites.create_site, args["name"])


@tool("publish_page", "Upload or overwrite one file on a site. `path` is relative, e.g. index.html; `html` is the full content.",
      {"site": str, "path": str, "html": str})
async def publish_page(args):
    path = args["path"]
    ctype = "text/css" if path.endswith(".css") else "text/html"
    return await _run(agent_sites.put_file, args["site"], path, args["html"], ctype)


@tool("list_site_files", "List the files currently published on a site.", {"site": str})
async def list_site_files(args):
    return await _run(agent_sites.list_files, args["site"])


@tool("delete_site", "Permanently delete a site and all its files.", {"site": str})
async def delete_site(args):
    return await _run(agent_sites.delete_site, args["site"])


TOOLS = [create_site, publish_page, list_site_files, delete_site]
# Tool ids the model sees: mcp__<server name>__<tool name>
ALLOWED = [f"mcp__{SERVER_NAME}__{t.name}" for t in TOOLS]


def server():
    return create_sdk_mcp_server(name=SERVER_NAME, version="1.0.0", tools=TOOLS)
