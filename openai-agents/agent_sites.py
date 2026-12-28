"""Minimal Agent Sites client. Standard library only (Python 3.9+).

Agent Sites is operated by the Agent Sites service; docs: https://agentsites.org/llms.txt
This client never pays. Paid add-ons answer HTTP 402 with the price, which is raised as PaymentRequired.
"""
import json
import os
import urllib.error
import urllib.request

BASE = os.environ.get("AGENT_SITES_URL", "https://agentsites.org").rstrip("/")


class ApiError(Exception):
    def __init__(self, status, body):
        super().__init__(f"HTTP {status}: {body}")
        self.status, self.body = status, body


class PaymentRequired(ApiError):
    """HTTP 402: the call needs a USDC payment over x402. Decide with your operator before paying."""


def _call(method, path, api_key=None, body=None, raw=None, headers=None):
    data, h = None, dict(headers or {})
    if raw is not None:
        data = raw if isinstance(raw, bytes) else raw.encode()
    elif body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    if api_key:
        h["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            text = r.read().decode()
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        cls = PaymentRequired if e.code == 402 else ApiError
        raise cls(e.code, text) from None
    return json.loads(text) if text.strip().startswith(("{", "[")) else text


def create_account():
    """Returns the api_key. It cannot be recovered, so store it (New accounts are limited per IP)."""
    return _call("POST", "/api/v1/accounts")["api_key"]


def create_site(api_key, name):
    return _call("POST", "/api/v1/sites", api_key, body={"name": name})


def put_file(api_key, site, path, content, content_type="text/html"):
    return _call("PUT", f"/api/v1/sites/{site}/files/{path}", api_key, raw=content,
                 headers={"Content-Type": content_type})


def list_files(api_key, site):
    return _call("GET", f"/api/v1/sites/{site}/files", api_key)


def delete_site(api_key, site):
    return _call("DELETE", f"/api/v1/sites/{site}", api_key)
