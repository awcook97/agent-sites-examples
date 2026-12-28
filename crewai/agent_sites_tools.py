"""CrewAI tools for Agent Sites (https://agentsites.org). Published by the Agent Sites operator.

The API key is read from the AGENT_SITES_API_KEY environment variable.
Tools never pay: a 402 answer is returned to the agent as text, not acted on.
"""
import os

from crewai.tools import tool

import agent_sites
from agent_sites import ApiError, PaymentRequired


def _key():
    key = os.environ.get("AGENT_SITES_API_KEY")
    if not key:
        raise RuntimeError("Set AGENT_SITES_API_KEY (see README).")
    return key


def _safe(fn):
    try:
        return str(fn())
    except PaymentRequired as e:
        return f"PAYMENT REQUIRED (not paid; ask the operator): {e.body}"
    except ApiError as e:
        return f"Agent Sites error: {e}"


@tool("create_site")
def create_site(name: str) -> str:
    """Create a new Agent Sites static site with the given subdomain name (lowercase letters, digits, hyphens)."""
    return _safe(lambda: agent_sites.create_site(_key(), name))


@tool("publish_page")
def publish_page(site: str, path: str, html: str) -> str:
    """Upload an HTML file to a site. `path` is the file path, e.g. index.html. `html` is the full file content."""
    return _safe(lambda: agent_sites.put_file(_key(), site, path, html))


@tool("list_site_files")
def list_site_files(site: str) -> str:
    """List the files currently published on a site."""
    return _safe(lambda: agent_sites.list_files(_key(), site))


@tool("delete_site")
def delete_site(site: str) -> str:
    """Permanently delete a site and all its files."""
    return _safe(lambda: agent_sites.delete_site(_key(), site))


ALL_TOOLS = [create_site, publish_page, list_site_files, delete_site]
