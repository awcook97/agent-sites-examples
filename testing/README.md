# Testing the LLM loop without a real model

`fake_openai_server.py PORT` is a stdlib-only, **scripted** stand-in model, not a smart one. It serves OpenAI
`/v1/chat/completions` and Anthropic `/v1/messages` (JSON and SSE). On each request it counts the tool results
already in the messages and returns the next tool call: create_site, put_file/publish_page (index.html),
list_files/list_site_files, delete_site (steps whose tool is not offered are skipped), then a final text message.
The site name is the first `ex-loop-...`, `ex-cas-...`, `ex-her-...` (Hermes) or `zz-test-...` token in the user message.

```
python fake_openai_server.py 8765 &
export AGENT_SITES_API_KEY=...            # your key; never commit it
# LangChain (Anthropic path)  : ANTHROPIC_BASE_URL=http://127.0.0.1:8765 ANTHROPIC_API_KEY=dummy MODEL=anthropic:claude-sonnet-4-5 python ../langchain/example.py "Create site ex-loop-x ..."
# LangChain (OpenAI path)     : OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_API_KEY=dummy MODEL=openai:gpt-4o-mini ...
# CrewAI                      : OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_API_KEY=dummy MODEL=openai/gpt-4o-mini python ../crewai/example.py ex-loop-x
# OpenAI Agents (tools / mcp) : OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_API_KEY=dummy python run_openai_agents.py tools|mcp ex-loop-x
# Claude Agent SDK            : ENABLE_TOOL_SEARCH=false ANTHROPIC_BASE_URL=http://127.0.0.1:8765 ANTHROPIC_API_KEY=dummy python ../claude-agent-sdk/example.py tools "Create site ex-cas-x ..."
python check_sites.py --delete            # list and delete leftover ex-loop-* sites
```

This runs against the live service, so it creates real (free) sites; the script deletes them. Set `FAKE_LOG=file`
to log each request and the last tool result. It proves tool wiring and loop mechanics only; model quality is untested.
