"""Write public/index.html: a daily report of this repository's open issues and latest releases.

Reads from the GitHub REST API (GITHUB_API_URL, default https://api.github.com). It REFUSES to run unless GET /repos/OWNER/NAME
answers with "private": false exactly, because the page is published to the open web and a private repository's issue titles must never go there.
GITHUB_TOKEN is optional and only raises the rate limit; give it read-only permissions.
No Agent Sites key is used or needed here: the publish step is a separate workflow step.
Standard library only (Python 3.9+). Usage: REPO=owner/name python3 scripts/build_report.py [outdir]
"""
import html
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("GITHUB_API_URL", "https://api.github.com").rstrip("/")
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY", "")
OUT = sys.argv[1] if len(sys.argv) > 1 else "public"
MAX_ISSUES, MAX_RELEASES = 15, 5


def get(path):
    h = {"Accept": "application/vnd.github+json", "User-Agent": "agent-sites-daily-report"}
    tok = os.environ.get("GITHUB_TOKEN")
    if tok:
        h["Authorization"] = "Bearer " + tok
    with urllib.request.urlopen(urllib.request.Request(API + path, headers=h), timeout=30) as r:
        return json.load(r)


def e(v):
    return html.escape(str(v), quote=True)


def day(s):
    return (s or "")[:10]


def require_public(repo):
    """Refuse unless the repository is public: anything else (private, internal, unknown, check failed) stops the run."""
    try:
        info = get(f"/repos/{repo}")
        private = info.get("private") if isinstance(info, dict) else None
    except Exception as ex:  # network error, 404, 403, bad JSON: all refuse
        raise SystemExit(f"refusing to publish: could not check that {repo} is public ({type(ex).__name__}). Nothing was written.")
    if private is not False:
        raise SystemExit(f"refusing to publish: {repo} is not confirmed public (private={private!r}). This page goes to the open web and would show issue titles. Nothing was written.")


def build(repo, now=None):
    if repo.count("/") != 1 or not all(repo.split("/")):
        raise SystemExit("set REPO=owner/name")
    require_public(repo)
    now = now or datetime.now(timezone.utc)
    issues = [i for i in get(f"/repos/{repo}/issues?state=open&per_page=50&sort=updated") if "pull_request" not in i][:MAX_ISSUES]
    releases = [r for r in get(f"/repos/{repo}/releases?per_page={MAX_RELEASES}") if not r.get("draft")][:MAX_RELEASES]
    stamp = now.strftime("%Y-%m-%d %H:%M UTC")
    rows_i = "".join(f'<li><a href="{e(i["html_url"])}">#{e(i["number"])}</a> {e(i["title"])} <small>(updated {e(day(i.get("updated_at")))})</small></li>' for i in issues) or "<li>No open issues.</li>"
    rows_r = "".join(f'<li><a href="{e(r["html_url"])}">{e(r.get("name") or r.get("tag_name"))}</a> <small>({e(day(r.get("published_at")))})</small></li>' for r in releases) or "<li>No releases yet.</li>"
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Daily report: {e(repo)}</title>
<style>body{{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem}}small{{color:#555}}</style></head>
<body><h1>Daily report: {e(repo)}</h1>
<p><strong>Last updated: {e(stamp)}.</strong> If this is more than two days ago, the scheduled run has stopped.</p>
<h2>Open issues ({len(issues)} shown, newest activity first)</h2><ul>{rows_i}</ul>
<h2>Latest releases</h2><ul>{rows_r}</ul>
<p><small>Public repository data only (the script refuses private repositories), written by a GitHub Action and published with the Agent Sites publish action.</small></p>
</body></html>
"""


if __name__ == "__main__":
    page = build(REPO)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    print(f"wrote {OUT}/index.html ({len(page)} bytes)")
