"""Create a free site and publish a page. Run: python3 quickstart.py my-site-name   (from any folder: python3 python/quickstart.py my-site-name)
Set AGENT_SITES_API_KEY to reuse an account; otherwise one is created and its key is saved in ./agent-sites-key.txt (mode 600, not printed).
The page is public, and the script deletes the test site at the end unless KEEP=1."""
import os
import sys

import agent_sites as a

name = sys.argv[1] if len(sys.argv) > 1 else "my-first-agent-site"
key = os.environ.get("AGENT_SITES_API_KEY")
if not key:
    key = a.create_account()
    fd = os.open("agent-sites-key.txt", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(key + "\n")
    print("api_key saved in ./agent-sites-key.txt (only you can read it; it cannot be recovered, keep a copy)")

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
