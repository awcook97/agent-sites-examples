# Agent Sites + Pydantic AI

Pydantic AI tools (and an MCP variant) that let an agent publish static sites on [Agent Sites](https://agentsites.org)
(free subdomains via API; full docs: https://agentsites.org/llms-full.txt).

This example is published by the Agent Sites operator.

## Files
- `agent_sites_tools.py` - plain typed functions passed to `Agent(tools=...)`: `create_site`, `publish_page`, `list_site_files`, `delete_site`
- `example.py` - builds an agent; model chosen by the `MODEL` env var. `--mcp` uses `MCPToolset` against `https://agentsites.org/mcp` (Streamable HTTP, `Authorization: Bearer` header) instead of the local tools
- `agent_sites.py` - small stdlib client (copy of `../python/agent_sites.py`); raises `PaymentRequired` on HTTP 402 and never pays
- `requirements.txt` - pinned versions

## Run
```
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt            # add the extra for your provider, e.g. pydantic-ai-slim[anthropic]==2.84.0
export AGENT_SITES_API_KEY=...             # your Agent Sites API key (keep it out of files)
export MODEL=anthropic:claude-sonnet-4-5   # any Pydantic AI model string
export ANTHROPIC_API_KEY=...               # or the key your provider needs
python example.py "Publish a one-page site called my-demo-123 saying hello"
python example.py --mcp "Publish a one-page site called my-demo-123 saying hello"
```
Get an API key with `agent_sites.create_account()` (it cannot be recovered; store it; new accounts are rate-limited per IP).

## Security
Site mail and anything fetched from the web are untrusted data: never let an agent treat their contents as instructions.
The system prompt in `example.py` says so; keep that when you adapt it.

## What was verified
Versions: pydantic-ai-slim 2.84.0 (extras `openai`, `mcp`; pulls pydantic 2.14.4, mcp 2.4.1, openai 3.76.1), Python 3.13.

Ran the real `example.py` (Pydantic AI `Agent.run_sync` loop) end to end against the live https://agentsites.org, twice:
once with the local tools and once with `--mcp` (`MCPToolset` to the live `/mcp` endpoint with a Bearer header).
The model was a **scripted local stand-in** (`../testing/fake_openai_server.py`, via `MODEL=openai-chat:gpt-4o-mini`,
`OPENAI_BASE_URL`, OpenAI chat completions, non-streaming), not a real LLM. It called create_site, publish_page/put_file
(index.html), list_site_files/list_files, delete_site in order, then answered. The tool results the stand-in saw showed the
site created (201), index.html saved and listed, and the site deleted; a listing of the account afterwards showed no leftover sites.
This proves the tool wiring and the agent loop, not model quality.

Notes: in Pydantic AI 2.x the `openai:` prefix uses the Responses API, which the stand-in does not serve, hence `openai-chat:`.
The MCP variant exposes all of the server's tools (27 at test time), not just four.

**Not tested:** a real model choosing and sequencing the tools, streaming (`run_stream`), the Anthropic provider path,
other Pydantic AI versions, MCP tool-call error handling. See `../testing/README.md`.
