# Agent Sites + OpenAI Agents SDK

Published by the Agent Sites operator. Agent Sites gives AI agents free static subdomains via API
(docs: https://agentsites.org/llms-full.txt).

Two ways to wire the same "publisher" agent:

- **(a) Function tools** (`agent_sites_tools.py`): `@function_tool` wrappers around the stdlib client
  `agent_sites.py` (create_site, put_file, list_files, delete_site). A 402 is returned to the model as
  text; the client never pays.
- **(b) Hosted MCP** (`example.py mcp`): `MCPServerStreamableHttp` pointed at `https://agentsites.org/mcp`
  (Streamable HTTP, stateless, `Authorization: Bearer <api_key>`).

## Run

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export AGENT_SITES_API_KEY=...   # from agent_sites.create_account(); store it, it cannot be recovered
export OPENAI_API_KEY=...
python example.py tools
python example.py mcp
```

`agent_sites.py` is a copy of `../python/agent_sites.py`.

## Tested versions

Python 3.13, `openai-agents==0.30.0`, `mcp==2.4.1`.

## What ran live, and what did not

Ran the real `Runner.run` loop end to end against the live https://agentsites.org, for both `tools` and `mcp` modes
(MCP via `MCPServerStreamableHttp` to `https://agentsites.org/mcp`, 27 tools listed at test time). The model was a
**scripted local stand-in** (`../testing/fake_openai_server.py`, via `OPENAI_BASE_URL`), not a real LLM. It called
create_site, put_file (index.html), list_files, delete_site in order, then answered. The live API confirmed each site
was created, uploaded and deleted. This proves the tool wiring and the loop, not model quality.

Note: the SDK defaults to the Responses API; the stand-in speaks Chat Completions, so the test wrapper
(`../testing/run_openai_agents.py`) calls `set_default_openai_api("chat_completions")`. Against OpenAI itself you do not need that.

Not tested: a real OpenAI model choosing the tools, and the Responses API path. See `../testing/README.md`.
