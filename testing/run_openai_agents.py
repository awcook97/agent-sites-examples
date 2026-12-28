"""Run openai-agents/example.py end to end against the scripted stand-in model.

  OPENAI_BASE_URL=http://127.0.0.1:8765/v1 OPENAI_API_KEY=dummy AGENT_SITES_API_KEY=... \
    python run_openai_agents.py tools|mcp [site-name]

The Agents SDK defaults to the Responses API; the stand-in speaks Chat Completions,
so this wrapper switches the SDK to chat_completions and turns tracing off.
Nothing else in example.py is changed except the task text (to use an ex-loop- name).
"""
import asyncio, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "openai-agents"))
from agents import set_default_openai_api, set_tracing_disabled
import example

set_default_openai_api("chat_completions")
set_tracing_disabled(True)
mode = sys.argv[1] if len(sys.argv) > 1 else "tools"
name = sys.argv[2] if len(sys.argv) > 2 else "ex-loop-oai"
example.TASK = f"Publish a one-page site named {name} saying hello."
asyncio.run(example.main(mode))
