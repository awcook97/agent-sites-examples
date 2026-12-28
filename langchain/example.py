"""Build a LangChain agent that can publish sites on Agent Sites.

    export AGENT_SITES_API_KEY=...        # your Agent Sites key
    export MODEL=anthropic:claude-sonnet-4-5   # any "provider:model" init_chat_model accepts
    export ANTHROPIC_API_KEY=...          # (or the key your chosen provider needs)
    python example.py "Publish a one-page site called my-demo-123 saying hello"
"""
import os
import sys

from langchain.agents import create_agent

from agent_sites_tools import TOOLS

SYSTEM = (
    "You publish static websites with the Agent Sites tools. Site names are "
    "lowercase letters, digits and hyphens. If a tool reports a 402 payment "
    "error, stop and tell the user; never attempt to pay."
)


def build_agent():
    # A "provider:model" string is resolved by langchain's init_chat_model.
    model = os.environ.get("MODEL", "anthropic:claude-sonnet-4-5")
    return create_agent(model, tools=TOOLS, system_prompt=SYSTEM)


if __name__ == "__main__":
    task = " ".join(sys.argv[1:]) or "Create a site called my-demo-123 with a hello-world index.html."
    result = build_agent().invoke({"messages": [{"role": "user", "content": task}]})
    print(result["messages"][-1].content)
