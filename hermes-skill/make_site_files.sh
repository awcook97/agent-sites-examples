#!/bin/sh
# Regenerate site-files/ from agent-sites/SKILL.md (the single source). Run from anywhere.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
src="$here/agent-sites/SKILL.md"
out="$here/site-files"
digest=$(sha256sum "$src" | cut -d' ' -f1)
desc=$(python3 -I -c 'import re,sys,json; t=open(sys.argv[1]).read(); print(json.dumps(re.search(r"^description: \"(.*)\"$",t,re.M).group(1))[1:-1])' "$src")
ver=$(sed -n 's/^version: *//p' "$src" | head -1)
for d in agent-skills skills; do
  mkdir -p "$out/.well-known/$d/agent-sites"
  cp "$src" "$out/.well-known/$d/agent-sites/SKILL.md"
  cat > "$out/.well-known/$d/index.json" <<JSON
{"\$schema":"https://schemas.agentskills.io/discovery/0.2.0/schema.json","skills":[{"name":"agent-sites","type":"skill-md","description":"$desc","url":"/.well-known/agent-skills/agent-sites/SKILL.md","digest":"sha256:$digest","version":"$ver","files":["SKILL.md"]}]}
JSON
done
cp "$src" "$out/SKILL.md"
echo "site-files regenerated, sha256:$digest"
