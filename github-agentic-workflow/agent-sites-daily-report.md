---
description: Writes a short daily report and publishes it as a public page on Agent Sites.
on:
  schedule: daily
  workflow_dispatch:
permissions:
  contents: read
engine: copilot
timeout-minutes: 15
safe-outputs:
  jobs:
    publish-report:
      description: "Publish the daily report as a public web page on Agent Sites. Call exactly once. The report is PUBLIC: never include secrets, tokens, private repository content or personal data."
      runs-on: ubuntu-latest
      output: "Report sent to the publish job."
      permissions:
        contents: read
      inputs:
        title:
          description: "Page title, plain text, max 120 characters"
          required: true
          type: string
        report:
          description: "The report as plain text or simple Markdown, max 20000 characters. It is shown as text; HTML is not interpreted."
          required: true
          type: string
          max-length: 20000
      steps:
        - name: Publish report to Agent Sites
          id: publish
          env:
            # EDIT: the site you created once (see README). Not a secret.
            AGENT_SITES_SITE: "my-daily-report"
            # The only secret. It exists only in this step and is masked.
            AGENT_SITES_API_KEY: ${{ secrets.AGENT_SITES_API_KEY }}
          run: |
            set -euo pipefail
            if [ -z "${AGENT_SITES_API_KEY:-}" ]; then
              echo "::error::Repository secret AGENT_SITES_API_KEY is not set"
              exit 1
            fi
            echo "::add-mask::${AGENT_SITES_API_KEY}"
            if [ -z "${GH_AW_AGENT_OUTPUT:-}" ] || [ ! -f "$GH_AW_AGENT_OUTPUT" ]; then
              echo "::error::No agent output found"
              exit 1
            fi
            BASE="${AGENT_SITES_BASE:-https://agentsites.org}"
            PAGE_HOST="${AGENT_SITES_PAGE_HOST:-agentsites.org}"
            WORK="$(mktemp -d)"
            trap 'rm -rf "$WORK"' EXIT
            # Validate and build the page from agent-controlled content (python3, no network).
            python3 -I - "$GH_AW_AGENT_OUTPUT" "$WORK/index.html" "$AGENT_SITES_SITE" <<'PY'
            import sys, json, re, html, datetime
            src, dst, site = sys.argv[1:4]
            MAX_TITLE, MAX_REPORT, MAX_PAGE = 120, 20000, 60000
            def fail(msg):
                print("::error::" + msg); sys.exit(1)
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,30}[a-z0-9]", site):
                fail("AGENT_SITES_SITE must be 3-32 chars of a-z, 0-9, '-'")
            try:
                data = json.load(open(src, encoding="utf-8"))
            except Exception as e:
                fail("agent output is not valid JSON: %s" % type(e).__name__)
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list):
                fail("agent output has no items array")
            mine = [i for i in items if isinstance(i, dict) and i.get("type") == "publish_report"]
            if len(mine) == 0:
                fail("agent did not call publish-report")
            if len(mine) > 1:
                fail("refusing %d publish_report items; exactly one is allowed" % len(mine))
            BAD = [
                (r"<\s*/?\s*(script|iframe|object|embed|frame|frameset|meta|link|base|style|form|svg)\b", "HTML tag not allowed"),
                (r"\bon[a-z]{3,}\s*=", "inline event handler not allowed"),
                (r"javascript\s*:", "javascript: URL not allowed"),
            ]
            for n, it in enumerate(mine):          # loop over every matching item
                title, report = it.get("title"), it.get("report")
                if not isinstance(title, str) or not isinstance(report, str):
                    fail("item %d: title and report must be strings" % n)
                if not title.strip() or not report.strip():
                    fail("item %d: title and report must not be empty" % n)
                if len(title) > MAX_TITLE or len(report) > MAX_REPORT:
                    fail("item %d: too large (title<=%d, report<=%d chars)" % (n, MAX_TITLE, MAX_REPORT))
                for text in (title, report):
                    for pat, why in BAD:
                        if re.search(pat, text, re.I):
                            fail("item %d refused: %s" % (n, why))
                if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", title + report):
                    fail("item %d: control characters not allowed" % n)
                title = " ".join(title.split())
                page = (
                    '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
                    '<meta name="viewport" content="width=device-width,initial-scale=1">'
                    '<meta name="robots" content="noindex">'
                    '<title>%s</title>'
                    '<style>body{font:16px/1.5 system-ui,sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem}'
                    'pre{white-space:pre-wrap;word-wrap:break-word;font:inherit}footer{margin-top:2rem;color:#666;font-size:.85rem}</style>'
                    '</head><body><h1>%s</h1><pre>%s</pre>'
                    '<footer>Generated by a GitHub Agentic Workflow and published on Agent Sites on %s. '
                    'Content is AI-generated and unreviewed.</footer></body></html>\n'
                ) % (html.escape(title), html.escape(title), html.escape(report),
                     datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
                if len(page.encode("utf-8")) > MAX_PAGE:
                    fail("item %d: page too large" % n)
                if re.search(r"<\s*(script|iframe)|\son[a-z]+\s*=|javascript:", page, re.I):
                    fail("internal check: generated page contains forbidden markup")
                open(dst, "w", encoding="utf-8").write(page)
            PY
            if [ "${GH_AW_SAFE_OUTPUTS_STAGED:-}" = "true" ]; then
              echo "status=skipped" >> "${GITHUB_OUTPUT:-/dev/null}"
              echo "Staged mode: page validated and built, upload skipped." | tee -a "${GITHUB_STEP_SUMMARY:-/dev/null}"
              exit 0
            fi
            # PUT the one fixed file. The key goes in a 0600 header file, never on the command line.
            umask 077
            printf 'Authorization: Bearer %s\n' "$AGENT_SITES_API_KEY" > "$WORK/hdr"
            CODE=$(curl -sS -o "$WORK/resp" -w '%{http_code}' --max-time 60 -X PUT \
              -H @"$WORK/hdr" -H 'Content-Type: text/html; charset=utf-8' \
              --data-binary @"$WORK/index.html" \
              "$BASE/api/v1/sites/$AGENT_SITES_SITE/files/index.html")
            if [ "$CODE" != "200" ] && [ "$CODE" != "201" ]; then
              echo "::error::Agent Sites returned HTTP $CODE: $(head -c 300 "$WORK/resp" | tr -d '\r\n')"
              exit 1
            fi
            URL="https://${AGENT_SITES_SITE}.${PAGE_HOST}/"
            echo "url=$URL" >> "${GITHUB_OUTPUT:-/dev/null}"
            echo "status=success" >> "${GITHUB_OUTPUT:-/dev/null}"
            {
              echo "### Published to Agent Sites"
              echo ""
              echo "Page (public): $URL"
            } >> "${GITHUB_STEP_SUMMARY:-/dev/stdout}"
            echo "Published $URL"
---

# Daily report to Agent Sites

Write a short daily status report (at most about 25 lines of plain text) about the
repository's public activity from the last 24 hours: new and closed issues, merged
pull requests, and one suggestion for tomorrow. Use only information from public
issues and pull requests.

The report will be published on a PUBLIC web page. Never include secrets, tokens,
credentials, private repository content, personal data or anything you would not
post publicly. Do not include HTML, links with `javascript:` or scripts.

When the report is ready, call the `publish-report` tool exactly once with a short
`title` and the `report` text. Do not call it more than once.
