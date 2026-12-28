"""Two ways to give an OpenAI Agents SDK agent Agent Sites.

  python example.py tools   # (a) function_tool wrappers around the stdlib client
  python example.py mcp     # (b) hosted MCP server at https://agentsites.org/mcp

Needs OPENAI_API_KEY and AGENT_SITES_API_KEY in the environment.
"""
import asyncio
import os
import sys

from agents import Agent, Runner
from agents.mcp import MCPServerStreamableHttp

from agent_sites_tools import TOOLS

INSTRUCTIONS = (
    "You publish static websites on Agent Sites. Use the tools to create a site, "
    "upload index.html, and report the live URL. Never pay for anything; if a tool "
    "reports payment required, tell the user."
)
TASK = "Publish a one-page site named ex-oai-hello (pick another name if taken) saying hello."


def tools_agent() -> Agent:
    return Agent(name="Publisher", instructions=INSTRUCTIONS, tools=TOOLS)


def mcp_server() -> MCPServerStreamableHttp:
    return MCPServerStreamableHttp(
        name="agent-sites",
        params={
            "url": "https://agentsites.org/mcp",
            "headers": {"Authorization": f"Bearer {os.environ['AGENT_SITES_API_KEY']}"},
        },
        cache_tools_list=True,
    )


async def main(mode: str) -> None:
    if mode == "tools":
        result = await Runner.run(tools_agent(), TASK)
    else:
        async with mcp_server() as server:
            agent = Agent(name="Publisher", instructions=INSTRUCTIONS, mcp_servers=[server])
            result = await Runner.run(agent, TASK)
    print(result.final_output)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "tools"))
