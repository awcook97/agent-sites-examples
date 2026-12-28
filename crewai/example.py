"""A CrewAI crew that builds and publishes a one-page site on Agent Sites.

Usage:
  export AGENT_SITES_API_KEY=...        # from agent_sites.create_account(), see README
  export MODEL=openai/gpt-4o-mini       # any CrewAI/LiteLLM model id, plus that provider's key
  python example.py my-site-name
"""
import os
import sys

from crewai import Agent, Crew, LLM, Task

from agent_sites_tools import create_site, list_site_files, publish_page

site_name = sys.argv[1] if len(sys.argv) > 1 else "ex-crew-demo"
llm = LLM(model=os.environ.get("MODEL", "openai/gpt-4o-mini"))

builder = Agent(
    role="Web publisher",
    goal="Build a small, clean one-page website and publish it on Agent Sites",
    backstory="You write tidy self-contained HTML and publish it with the tools you have.",
    tools=[create_site, publish_page, list_site_files],
    llm=llm,
    verbose=True,
)

task = Task(
    description=(
        f"Create a site named '{site_name}', then publish a single self-contained index.html "
        "(inline CSS, no external assets) with a heading and a short paragraph about AI agents "
        "publishing websites. Finally list the site's files to confirm."
    ),
    expected_output="The site name and the list of published files.",
    agent=builder,
)

crew = Crew(agents=[builder], tasks=[task])

if __name__ == "__main__":
    print(crew.kickoff())
