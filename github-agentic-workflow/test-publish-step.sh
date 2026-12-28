#!/usr/bin/env bash
# Runs the publish step's shell logic (extracted verbatim from the workflow .md)
# against a live Agent Sites service. Needs: python3 with PyYAML, curl.
# Usage: AGENT_SITES_API_KEY=... ./test-publish-step.sh <site-name>
# The site must already exist and belong to the key. Nothing is written into this directory.
set -uo pipefail
SITE="${1:?site name}"; : "${AGENT_SITES_API_KEY:?set AGENT_SITES_API_KEY}"
HERE="$(cd "$(dirname "$0")" && pwd)"; T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
python3 -I - "$HERE/agent-sites-daily-report.md" "$T/step.sh" <<'PY'
import sys, yaml
fm = open(sys.argv[1]).read().split('---')[1]
step = yaml.safe_load(fm)['safe-outputs']['jobs']['publish-report']['steps'][0]
open(sys.argv[2], 'w').write(step['run'])
PY
run() { # name, json, expect-exit
  printf '%s' "$2" > "$T/out.json"
  GH_AW_AGENT_OUTPUT="$T/out.json" AGENT_SITES_SITE="$SITE" GITHUB_STEP_SUMMARY="$T/sum.md" GITHUB_OUTPUT="$T/gho" \
    bash "$T/step.sh" > "$T/log" 2>&1; rc=$?
  if { [ "$3" = ok ] && [ $rc -eq 0 ]; } || { [ "$3" = fail ] && [ $rc -ne 0 ]; }; then echo "PASS  $1 (exit $rc)"; else echo "FAIL  $1 (exit $rc)"; sed 's/^/      /' "$T/log"; FAILED=1; fi
}
GOOD='{"items":[{"type":"publish_report","title":"Daily <b>report</b>","report":"Line 1\nAn <b>escaped</b> tag & ampersand\nLine 3"}]}'
run "valid item"            "$GOOD" ok
echo "      page: $(grep -o 'https://[^ ]*' "$T/sum.md" | head -1)"
run "script tag refused"    '{"items":[{"type":"publish_report","title":"t","report":"x <script>alert(1)</script>"}]}' fail
run "iframe refused"        '{"items":[{"type":"publish_report","title":"t","report":"<IFRAME src=x>"}]}' fail
run "event handler refused" '{"items":[{"type":"publish_report","title":"t","report":"<img src=x onerror=alert(1)>"}]}' fail
run "javascript: refused"   '{"items":[{"type":"publish_report","title":"t","report":"[a](javascript:alert(1))"}]}' fail
run "oversize refused"      "{\"items\":[{\"type\":\"publish_report\",\"title\":\"t\",\"report\":\"$(head -c 20001 /dev/zero | tr '\0' a)\"}]}" fail
run "two items refused"     '{"items":[{"type":"publish_report","title":"a","report":"a"},{"type":"publish_report","title":"b","report":"b"}]}' fail
run "no item refused"       '{"items":[{"type":"other"}]}' fail
run "malformed JSON refused" '{not json' fail
AGENT_SITES_API_KEY=wrong-key run "bad key rejected by service" "$GOOD" fail
exit ${FAILED:-0}
