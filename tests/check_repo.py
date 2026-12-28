"""Offline repo checks: syntax, JSON, skill frontmatter, leaked keys. Run from the repo root."""
import ast, json, pathlib, re, sys
root = pathlib.Path(__file__).resolve().parent.parent
bad = []
for p in root.rglob("*.py"):
    if ".git" in p.parts or "node_modules" in p.parts: continue
    try: ast.parse(p.read_text(), str(p))
    except SyntaxError as e: bad.append(f"syntax {p}: {e}")
for p in root.rglob("*.json"):
    if ".git" in p.parts or "node_modules" in p.parts or p.name == "package-lock.json": continue
    try: json.loads(p.read_text())
    except ValueError as e: bad.append(f"json {p}: {e}")
for p in root.rglob("SKILL.md"):
    t = p.read_text()
    m = re.match(r"---\n(.*?)\n---\n", t, re.S)
    if not m: bad.append(f"no frontmatter {p}"); continue
    if not re.search(r"^name:\s*\S+", m.group(1), re.M): bad.append(f"no name {p}")
    if not re.search(r"^description:", m.group(1), re.M): bad.append(f"no description {p}")
    if re.search(r"curl[^\n]*\$\{?[A-Z_]*(KEY|TOKEN|SECRET|PASSWORD)\b", t): bad.append(f"curl with secret variable {p}")
for p in root.rglob("*"):
    if p.is_file() and ".git" not in p.parts and "node_modules" not in p.parts and p.suffix in {".py", ".mjs", ".md", ".json", ".yml", ".sh", ".txt"}:
        if re.search(r"\bas_[0-9a-f]{40,}\b|\bsk-[A-Za-z0-9]{20,}", p.read_text(errors="ignore")): bad.append(f"possible key in {p}")
# internal notes must not ship: draft/internal file names and internal-note wording (personal names and emails are checked separately, outside this repo)
for p in root.rglob("*"):
    if not p.is_file() or ".git" in p.parts or "node_modules" in p.parts or p == pathlib.Path(__file__).resolve(): continue
    if re.search(r"(INTERNAL|DRAFT|\.draft\.)", p.name): bad.append(f"internal/draft file name {p}")
    if p.suffix in {".py", ".mjs", ".md", ".json", ".yml", ".sh", ".txt"}:
        if re.search(r"\bnot run\)|internal note|do not publish from any other", p.read_text(errors="ignore"), re.I): bad.append(f"internal-note wording in {p}")
import hashlib
src = root / "hermes-skill/agent-sites/SKILL.md"
if src.exists():
    h = hashlib.sha256(src.read_bytes()).hexdigest()
    for c in [root / "hermes-skill/site-files/SKILL.md", *root.glob("hermes-skill/site-files/.well-known/*/agent-sites/SKILL.md")]:
        if hashlib.sha256(c.read_bytes()).hexdigest() != h: bad.append(f"skill copy differs from source: {c}")
for name, src in (("agent_sites.py", root / "python/agent_sites.py"), ("agentSites.mjs", root / "javascript/agentSites.mjs")):
    for c in root.rglob(name):
        if ".git" in c.parts or "node_modules" in c.parts or c == src: continue
        if c.read_bytes() != src.read_bytes(): bad.append(f"client copy differs from {src.relative_to(root)}: {c}")
print("\n".join(bad) or "ok"); sys.exit(1 if bad else 0)
