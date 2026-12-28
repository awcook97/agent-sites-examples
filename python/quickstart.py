"""Create a free site and publish a page. Run: python quickstart.py my-site-name
Set AGENT_SITES_API_KEY to reuse an account; otherwise one is created and printed."""
import os
import sys

import agent_sites as a

name = sys.argv[1] if len(sys.argv) > 1 else "my-first-agent-site"
key = os.environ.get("AGENT_SITES_API_KEY") or a.create_account()
print("api_key (store it, it cannot be recovered):", key)

site = a.create_site(key, name)
html = "<!doctype html><title>Hello</title><h1>Hello from an agent</h1><p>Published with the Agent Sites API.</p>"
a.put_file(key, name, "index.html", html)
print("live at", site["url"])

# Free tier rejects JavaScript. This is expected, and the error tells you why:
try:
    a.put_file(key, name, "bad.html", "<script>alert(1)</script>")
except a.ApiError as e:
    print("script rejected on free tier:", e.status)

if os.environ.get("KEEP") != "1":
    a.delete_site(key, name)
    print("test site deleted")
