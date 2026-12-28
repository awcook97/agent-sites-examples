# Discovery test, 2026-12-28 (no sign-in; CLIs in /tmp, throwaway HOME)

## What https://agentsites.org serves (curl)
| path | status | content-type | bytes |
|---|---|---|---|
| /.well-known/agent-skills/index.json | 200 | application/json | 592 |
| /.well-known/skills/index.json | 200 | application/json | 592 (same index) |
| /.well-known/skills/agent-sites/SKILL.md | 200 | text/markdown | 7908 |
| /.well-known/agent-skills/agent-sites/SKILL.md | 200 | text/markdown | 7908 (sha256 3213edfd... = index digest = local SKILL.md v0.1.3) |
| /SKILL.md | 200 | text/markdown | 7908 |
| /llms.txt | 200 | text/markdown | 9496 |
| /.well-known/ai-catalog.json | 200 | application/ai-catalog+json | 256 (one entry -> /mcp/server-card) |
| /mcp/server-card | 200 | application/mcp-server-card+json | 1112 |
| /.well-known/mcp/server-card.json, /.well-known/mcp/server.json, /.well-known/agent-card.json, /.well-known/mcp.json | 404 | application/json | 87 |
Index lists 1 skill (agent-sites, type skill-md, version 0.1.3, digest, files [SKILL.md]).

## Results
"Auto" = finds the site with no domain given. Every client below needs the user to give the domain.
| client | discovers by itself? | needs user-supplied domain? | ran vs agentsites.org? | result / notes |
|---|---|---|---|---|
| npx skills 1.12.2 | no | yes (`skills add agentsites.org`) | YES: `--list`, then `-y` install | "Discovering skills from well-known endpoint", found 1 skill agent-sites with description; installed to .agents/skills/agent-sites/SKILL.md |
| Hermes 0.19.0 (pip hermes-agent) | no | yes (`well-known:https://agentsites.org/.well-known/skills/agent-sites`) | YES: inspect + install | Source well-known, trust community, scan SAFE, installed, SKILL.md only. `hermes skills search agentsites.org`: no results (search is not domain discovery) |
| OpenCode 1.19.6 | no | yes (config `skills.urls: [".../.well-known/skills/"]`) | YES: `opencode debug skill` | loaded agent-sites into ~/.cache/opencode/skills/; frontmatter not shown in content, name/description ok |
| Gemini CLI 0.180.0 | no | yes, but git URL or local path only | YES: `gemini skills install https://agentsites.org` | FAILED: tried git clone, "repository not found". Does not read well-known. `gemini skills list`: none |
| Codex 1.12 CLI (0.180.0) | no | n/a | partial: only `--help` | has `mcp`/`plugin` subcommands; no skills well-known fetch seen. Not tested further |
| Claude Code | no (docs fetched: no well-known mention) | yes: copy to .claude/skills or plugin | not run | docs only. `npx skills` can symlink into it |
| Amp | not found in docs fetched | - | not run | docs only; `npx skills` lists Amp as a target |
| Cline, Windsurf, Roo Code, Continue | docs fetched: no well-known/llms.txt skill discovery found | - | not run | docs only (pages fetched; grep only) |
| Goose, Cursor, Kilo Code, Zed, OpenHands, Aider | not checked in detail | - | not run | not tested; Goose docs URL 404 |
| MCP clients | server-card/ai-catalog are spec-draft paths; no client verified | - | not run | not tested |
| A2A agent-card | /.well-known/agent-card.json is 404 for us | - | curl only | we are not an A2A agent; skip unless wanted |

## Gaps on our side
- Nothing broken for npx skills, Hermes, OpenCode: all three resolved index, digest-matching SKILL.md.
- No client tested auto-discovers a site it was not given; discovery is always "user names domain".
- /.well-known/agent-skills/ and /.well-known/skills/ (bare dir) 404; harmless.
- /.well-known/mcp/server-card.json 404 (we use /mcp/server-card); add an alias if a client wants the .well-known form.
- 404 body is JSON (87 B) even for well-known paths; fine.
- Not covered: SKILL-0.1.4.draft.md (not live, not tested); no run of any agent loop with a model (no keys).
