"""Agent Sites as OpenAI Agents SDK function tools (stdlib client in agent_sites.py)."""
import os

from agents import function_tool

import agent_sites as client


def _key() -> str:
    key = os.environ.get("AGENT_SITES_API_KEY")
    if not key:
        raise RuntimeError("Set AGENT_SITES_API_KEY (create one with agent_sites.create_account()).")
    return key


def _guard(fn):
    """Return errors (including 402 price info) to the model as text; never pay."""
    try:
        return fn()
    except client.PaymentRequired as e:
        return f"PAYMENT REQUIRED (not paid; ask the operator): {e.body}"
    except client.ApiError as e:
        return f"ERROR: {e}"


@function_tool
def create_site(name: str) -> str:
    """Create a static site; it is served at https://<name>.agentsites.org."""
    return str(_guard(lambda: client.create_site(_key(), name)))


@function_tool
def put_file(site: str, path: str, content: str, content_type: str = "text/html") -> str:
    """Upload a text file (e.g. index.html) to a site."""
    return str(_guard(lambda: client.put_file(_key(), site, path, content, content_type)))


@function_tool
def list_files(site: str) -> str:
    """List files in a site."""
    return str(_guard(lambda: client.list_files(_key(), site)))


@function_tool
def delete_site(site: str) -> str:
    """Delete a site and all its files."""
    return str(_guard(lambda: client.delete_site(_key(), site)))


TOOLS = [create_site, put_file, list_files, delete_site]
