# Install the agent-sites skill in your agent

One file, `agent-sites/SKILL.md` (name `agent-sites`, version 0.1.3), works in every client below. It publishes one
self-contained HTML page to a free public subdomain of agentsites.org using the agent's shell and `curl`. Pages are
public to anyone with the link. The skill never pays. Free sites stay up with no expiry date (that is not a promise
of forever).

Checked 2026-12-28 in a container with a throwaway HOME. "ran" means the command was executed and the skill showed
up in that client's own listing; "docs only" means taken from the client's current docs, not executed here. Nothing
here ran a real model, so none of this shows an agent following the text.

| Client | Install command (exact) | Where files go | Status | Notes |
|---|---|---|---|---|
| Hermes | `hermes skills install well-known:https://agentsites.org/.well-known/skills/agent-sites` (also: `hermes skills install https://agentsites.org/SKILL.md`; `hermes skills install awcook97/agent-sites-examples/hermes-skill/agent-sites`) | `~/.hermes/skills/` | ran (localhost copy of the well-known path, `hermes skills list` shows it; Hermes `scan_skill`: safe, 0 findings) | Needs the site files deployed. Localhost tests need `HERMES_ALLOW_PRIVATE_URLS=1`. GitHub form not run (repo path not reachable yet). Store the key with `hermes config set AGENT_SITES_API_KEY <key>`. |
| Claude Code | `/plugin marketplace add <owner>/<repo>` then `/plugin install agent-sites@<marketplace>` (needs a plugin wrapper: `.claude-plugin/plugin.json` plus `skills/agent-sites/SKILL.md`). Manual: copy the folder. | Personal `~/.claude/skills/agent-sites/SKILL.md`; project `.claude/skills/agent-sites/SKILL.md`; plugin `<plugin>/skills/agent-sites/SKILL.md` | ran for the plugin route: `claude plugin validate plug/skills --strict` passed; `claude plugin marketplace add` of a local marketplace, `claude plugin install agent-sites@zz-local` and `claude plugin list` worked; validate printed "Provides: skills: agent-sites:agent-sites". Not run: a model session using it (not signed in). | Claude Code has no install-skill-from-URL command; use a plugin, or `npx skills add` (below). All frontmatter fields are optional and unknown ones are ignored. In descriptions `<` and `>` are shown as `&lt;`/`&gt;`, so the description uses `NAME`, not `<name>`. Strict plugin validation of the wrapper only warns about missing author/README/icon. |
| OpenCode | In `opencode.json`: `{"skills":{"urls":["https://agentsites.org/.well-known/skills/"]}}` (v1.19.6, as run). Current docs write it as `"skills": ["https://agentsites.org/.well-known/skills/"]`. | Project `.opencode/skills/agent-sites/SKILL.md`, global `~/.config/opencode/skills/`; also reads `.claude/skills`, `.agents/skills` | ran (v1.19.6 `opencode debug skill` listed it, from a localhost URL and from `.opencode/skills/`). Array form from the docs not run. | Needs the site files deployed (`/.well-known/skills/index.json` plus `agent-sites/SKILL.md`). The docs' catalog format wants `index.json` with `name`, `version`, `files`, which our index has. The id comes from the folder, `name` is only a label; nested `metadata.hermes` was accepted. |
| Codex CLI | No install command for a folder. Copy it: `mkdir -p ~/.agents/skills && cp -r agent-sites ~/.agents/skills/` (or `npx skills add`, below). `$skill-installer` can also fetch skills from a repo by prompt (docs only). | Project `.agents/skills/agent-sites/` (cwd up to repo root), user `~/.agents/skills/`, admin `/etc/codex/skills` | ran (codex 0.180.0 `codex debug prompt-input` lists `agent-sites` under Available skills, from `~/.agents/skills`) | Needs `name` and `description`; other keys fine. Since 0.176.0 Codex hides descriptions from the initial list by default, so the model sees only the name `agent-sites` until it opens the file. `CODEX_HOME` must not be under `/tmp`. |
| Gemini CLI | `gemini skills install https://github.com/awcook97/agent-sites-examples.git --path hermes-skill/agent-sites` (add `--consent` to skip the prompt; `--scope workspace` for project) | User `~/.gemini/skills/` or `~/.agents/skills/`; workspace `.gemini/skills/` or `.agents/skills/` | ran with a local path: `gemini skills install <path> --consent`, then `gemini skills list` showed `agent-sites [Enabled]`. The git URL form is docs only. | Shows a consent prompt (skill name, purpose, directory) on install and again when the model activates the skill. No warning about the extra frontmatter keys. Needs the GitHub repo pushed for the URL form. |
| Amp | `amp skill add awcook97/agent-sites-examples/hermes-skill/agent-sites` (docs: source may be `owner/repo[/path]`, a Git URL or a local path; `--global` installs to `~/.config/agents/skills/`) | Project `.agents/skills/`, global `~/.config/agents/skills/`, `~/.agents/skills/`; also reads `.claude/skills` and `~/.claude/skills`; check with `amp skills list` | docs only: Amp CLI was installed, but `amp skill add` and `amp skills list` hung with no output (no login, sandbox network) and were killed | Amp wants `name` to match the directory name, and `agent-sites` does. Needs GitHub for the shorthand. |
| npx skills (works for Claude Code, Codex, Gemini CLI, OpenCode, Cursor, Goose and others) | `npx skills add https://agentsites.org --skill agent-sites` (list first: `npx skills add https://agentsites.org --list`; GitHub form: `npx skills add awcook97/agent-sites-examples --skill agent-sites`) | `.agents/skills/agent-sites/` (shared by Codex, Gemini CLI, OpenCode), symlinked into `.claude/skills/` for Claude Code | ran against `http://localhost:PORT` (`--list` found 1 skill; install with `-a claude-code -a codex -a gemini-cli -a opencode -y` copied it to `.agents/skills/agent-sites`) | The `https://agentsites.org` form needs the site files deployed. Goose and Cursor read the same `SKILL.md` format; not run here. |

## What needs the site files deployed, and what is live

Checked with curl on 2026-12-28:

- `https://agentsites.org/SKILL.md`: 404, not live.
- `https://agentsites.org/.well-known/skills/index.json`: 404, not live. This is the path the OpenCode, Hermes and
  `npx skills` rows rely on.
- `https://agentsites.org/.well-known/agent-skills/index.json`: 200, but it serves an older index (different
  description, digest `4c34b99d...`) and an older v0.1.1 `SKILL.md` whose description still contains `<name>`.
  The v0.1.3 files in `site-files/` need to replace it (run `make_site_files.sh`, deploy `site-files/`).
- GitHub: `https://raw.githubusercontent.com/awcook97/agent-sites-examples/main/hermes-skill/agent-sites/SKILL.md`
  returns 404 and the repo page returns 403 from here. Every GitHub-form command above stays unproven until the folder
  is pushed to a repo the clients can read.

## Changes made for other clients (0.1.1 to 0.1.3; 0.1.3 added short rows for site email, payout address and page prices)

- Description: `https://<name>.agentsites.org` became `https://NAME.agentsites.org` (Claude Code escapes angle brackets).
- Body wording is agent-neutral ("a shell (terminal) tool" instead of "the `terminal` toolset"); the Hermes key command
  is one tip line: "In Hermes: `hermes config set AGENT_SITES_API_KEY <the key>`".
- Frontmatter unchanged: `metadata.hermes`, `prerequisites`, `platforms`, `author`, `version` are ignored or accepted
  by Claude Code, OpenCode, Codex and Gemini CLI (loaded without warnings); Amp not run.

## More installs (from agent-sites-mcp, same file)
| Client | Command | Status |
|---|---|---|
| Multica | Skills > New skill > Import from URL > `https://github.com/awcook97/agent-sites-mcp/tree/main/skills/agent-sites` (a bare repo URL imports root SKILL.md plus every other non-binary file in the repo as supporting files; raw URLs are rejected; only github.com, clawhub.ai and skills.sh URLs are accepted) | code read in Multica's importer, not run (a full server needs Postgres); repo not yet pushed with that path |
| npx skills (GitHub) | `npx skills add awcook97/agent-sites-mcp --skill agent-sites` | not run until the repo is pushed |
