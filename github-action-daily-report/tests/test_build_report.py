"""Offline test: runs build_report.py against a local stub of the GitHub API."""
import json, os, pathlib, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
here = pathlib.Path(__file__).resolve().parent.parent
ISSUES = [{"number": 7, "title": "<script>alert(1)</script> & \"quotes\"", "html_url": "https://github.com/o/r/issues/7", "updated_at": "2026-12-27T10:00:00Z"},
          {"number": 8, "title": "a pull request", "html_url": "https://github.com/o/r/pull/8", "pull_request": {}, "updated_at": "2026-12-27T09:00:00Z"}]
RELEASES = [{"name": "v1.0", "tag_name": "v1.0", "html_url": "https://github.com/o/r/releases/tag/v1.0", "published_at": "2026-12-01T00:00:00Z", "draft": False},
            {"name": "hidden", "tag_name": "v0", "html_url": "x", "draft": True}]
seen = []
REPO_INFO = {"private": False}
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        seen.append((self.path, self.headers.get("Authorization")))
        if self.path.split("?")[0] == "/repos/o/r" and REPO_INFO.get("fail"):
            self.send_response(500); self.end_headers(); return
        body = ISSUES if "/issues" in self.path else RELEASES if "/releases" in self.path else REPO_INFO if self.path.split("?")[0] == "/repos/o/r" else None
        self.send_response(200 if body is not None else 404); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps(body if body is not None else {}).encode())
    def log_message(self, *a): pass
srv = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
env = {**os.environ, "GITHUB_API_URL": f"http://127.0.0.1:{srv.server_port}", "REPO": "o/r", "GITHUB_TOKEN": "test-token"}
with tempfile.TemporaryDirectory() as d:
    out = os.path.join(d, "public")
    r = subprocess.run([sys.executable, str(here / "scripts/build_report.py"), out], env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    page = open(os.path.join(out, "index.html"), encoding="utf-8").read()
    assert "<script>" not in page and "&lt;script&gt;" in page, "issue title must be escaped"
    assert "a pull request" not in page, "pull requests are not issues"
    assert "hidden" not in page, "draft releases are skipped"
    assert "Last updated:" in page and "UTC" in page and "v1.0" in page and "#7" in page
    assert not [f for f in os.listdir(out) if f != "index.html"]
    bad = subprocess.run([sys.executable, str(here / "scripts/build_report.py"), out], env={**env, "REPO": "nonsense"}, capture_output=True, text=True)
    assert bad.returncode != 0 and "owner/name" in (bad.stderr + bad.stdout)
def run_with(info):
    REPO_INFO.clear(); REPO_INFO.update(info)
    with tempfile.TemporaryDirectory() as d2:
        out2 = os.path.join(d2, "public")
        r2 = subprocess.run([sys.executable, str(here / "scripts/build_report.py"), out2], env=env, capture_output=True, text=True)
        return r2, os.path.exists(out2)
for info, why in (({"private": True}, "private repo"), ({"private": None}, "private null"), ({}, "private missing"), ({"private": "false"}, "private is a string"), ({"fail": True}, "failed check")):
    r2, wrote = run_with(info)
    assert r2.returncode != 0 and "refusing to publish" in (r2.stderr + r2.stdout) and not wrote, (why, r2.stderr, wrote)
r2, wrote = run_with({"private": False}); assert r2.returncode == 0 and wrote
assert all(a == "Bearer test-token" for _, a in seen) and seen, seen
print("ok: build_report.py (escaping, PRs and drafts skipped, timestamp, bad REPO refused, private/unknown/failed check refused)")
