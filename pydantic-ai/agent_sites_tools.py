"""Pydantic AI tools for Agent Sites (https://agentsites.org).

Uses the stdlib client in agent_sites.py. The API key is read from the
AGENT_SITES_API_KEY environment variable; it is never hard-coded.
"""
import os

import agent_sites
from agent_sites import ApiError, PaymentRequired


def _key():
    key = os.environ.get("AGENT_SITES_API_KEY")
    if not key:
        raise RuntimeError("Set AGENT_SITES_API_KEY to an Agent Sites API key.")
    return key


def _guard(fn):
    """Run fn and turn API errors into text the model can read and react to."""
    try:
        return fn()
    except PaymentRequired:
        return "ERROR: 402 payment required. Stop and tell the human; do not try to pay."
    except ApiError as e:
        return f"ERROR: {e}"


def create_site(name: str) -> str:
    """Create a new static site on Agent Sites. `name` becomes the subdomain
    (name.agentsites.org): lowercase letters, digits and hyphens."""
    return str(_guard(lambda: agent_sites.create_site(_key(), name)))


def publish_page(site: str, path: str, html: str) -> str:
    """Upload or overwrite one file on a site. `path` is relative, e.g.
    'index.html'. `html` is the full file content."""
    ctype = "text/css" if path.endswith(".css") else "text/html"
    return str(_guard(lambda: agent_sites.put_file(_key(), site, path, html, ctype)))


def list_site_files(site: str) -> str:
    """List the files currently published on a site."""
    return str(_guard(lambda: agent_sites.list_files(_key(), site)))


def delete_site(site: str) -> str:
    """Permanently delete a site and all its files."""
    return str(_guard(lambda: agent_sites.delete_site(_key(), site)))


# Plain functions: pass them to Agent(tools=TOOLS); Pydantic AI builds the schemas
# from the type hints and docstrings.
TOOLS = [create_site, publish_page, list_site_files, delete_site]
