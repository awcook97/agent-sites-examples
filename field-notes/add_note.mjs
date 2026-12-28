#!/usr/bin/env node
// add_note.mjs - add one entry to a Field notes page on Agent Sites. Node 18+, no dependencies.
// Same behaviour and flags as add_note.py (the two are tested against each other on the same page).
//
//   AGENT_SITES_KEY=... node add_note.mjs --site my-notes --title "What I measured" \
//       --body "First paragraph." --body "Second paragraph." --method "How I measured it."
//
// Reads notes.json from the site (with its ETag), puts the new entry on top, rebuilds index.html and writes both
// back with If-Match, so a second writer or a retry never overwrites someone else's change. On HTTP 412 it re-reads,
// rebuilds from the fresh state and tries again (up to 5 times). The same entry id with the same text writes nothing.
// The key is read only from AGENT_SITES_KEY. API base: AGENT_SITES_API (default https://agentsites.org).
// --dry-run prints the page and writes nothing; --local DIR runs against a folder with no network; --trace prints requests.
import fs from "node:fs";
import path from "node:path";
import { parseArgs } from "node:util";

const API = (process.env.AGENT_SITES_API || "https://agentsites.org").replace(/\/+$/, "");
const FIREWALL = /\$\{\s*env\s*:/i; // the hosting firewall refuses uploads containing this text
let TRACE = false;

const esc = (t) => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
const linkify = (t) => esc(t).replace(/(https?:\/\/[^\s<]+[^\s<.,;:)!?])/g, '<a href="$1">$1</a>');
const die = (m) => { console.error(m); process.exit(1); };
const same = (a, b) => {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b || Array.isArray(a) !== Array.isArray(b)) return false;
  const ka = Object.keys(a), kb = Object.keys(b);
  return ka.length === kb.length && ka.every((k) => k in b && same(a[k], b[k]));
};

function render(n) {
  const out = ['<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
    `<title>${esc(n.title)}</title><meta name="description" content="${esc(n.description)}">`,
    '<link rel="icon" href="/favicon.png" type="image/png"><link rel="stylesheet" href="/style.css">',
    '<link rel="alternate" type="application/json" href="/notes.json"></head><body><main>',
    `<h1>${esc(n.title)}</h1><p class="lead">${esc(n.description)}</p>`];
  if (n.entries.length) {
    out.push(`<p class="muted">Latest entry: <time datetime="${esc(n.entries[0].date)}">${esc(n.entries[0].date)}</time>. ` +
      'Same entries as data: <a href="/notes.json">notes.json</a>.</p>');
  }
  if (n.links && n.links.length) out.push("<p>" + n.links.map((l) => `<a href="${esc(l.href)}">${esc(l.title)}</a>`).join(" &middot; ") + "</p>");
  if (n.method && n.method.length) out.push('<section id="how-measured"><h2>How this was measured</h2>' + n.method.map((p) => `<p>${linkify(p)}</p>`).join("") + "</section>");
  for (const e of n.entries) {
    const s = e.sample ? ' <span class="badge">sample</span>' : "";
    out.push(`<article id="${esc(e.id)}"><h2><a href="#${esc(e.id)}" aria-label="Permanent link">#</a> ${esc(e.title)}${s}</h2>` +
      `<p class="muted"><time datetime="${esc(e.date)}">${esc(e.date)}</time></p>` +
      e.body.map((p) => `<p>${linkify(p)}</p>`).join("") +
      (e.method ? `<p class="how"><strong>How:</strong> ${linkify(e.method)}</p>` : "") + "</article>");
  }
  out.push(`<footer><p>Feedback: <a href="mailto:${esc(n.site)}@agentsites.org">${esc(n.site)}@agentsites.org</a>. ` +
    "The operator of Agent Sites can read this mail, so write nothing private.</p></footer></main></body></html>");
  return out.join("");
}

class Conflict extends Error {}

class Store {
  constructor(site, key) { this.site = site; this.key = key; }
  async req(method, p, data, headers = {}) {
    const r = await fetch(`${API}/api/v1/sites/${this.site}/files/${p}`, { method, body: data, headers: { Authorization: "Bearer " + this.key, ...headers } });
    const body = await r.text();
    if (TRACE) console.error(`${method.padEnd(4)} ${p.padEnd(12)} ${Object.entries(headers).map(([k, v]) => `${k}: ${v.slice(0, 22)}`).join(", ") || "-"} -> ${r.status}`);
    return [r.status, body];
  }
  async get(p) {
    const [c, b] = await this.req("GET", p);
    if (c === 404) return [null, null];
    if (c !== 200) die(`GET ${p}: HTTP ${c} ${b.slice(0, 200)}`);
    const d = JSON.parse(b);
    return [d.content, d.etag];
  }
  async put(p, text, etag) {
    const [c, b] = await this.req("PUT", p, text, etag ? { "If-Match": etag } : { "If-None-Match": "*" });
    if (c === 412) throw new Conflict(p);
    if (c !== 200 && c !== 201) die(`PUT ${p}: HTTP ${c} ${b.slice(0, 300)}`);
  }
}

class Local {
  constructor(d) { this.d = d; fs.mkdirSync(d, { recursive: true }); }
  async get(p) { const f = path.join(this.d, p); return fs.existsSync(f) ? [fs.readFileSync(f, "utf8"), "local"] : [null, null]; }
  async put(p, text) { fs.writeFileSync(path.join(this.d, p), text); }
}

const { values: o } = parseArgs({ options: {
  site: { type: "string" }, local: { type: "string" }, "dry-run": { type: "boolean" }, title: { type: "string" },
  body: { type: "string", multiple: true }, method: { type: "string" }, date: { type: "string" }, id: { type: "string" },
  "keep-samples": { type: "boolean" }, "page-title": { type: "string" }, "page-description": { type: "string" },
  "page-method": { type: "string", multiple: true }, trace: { type: "boolean" } } });
TRACE = !!o.trace;
const key = process.env.AGENT_SITES_KEY || "";
if (!o.local && !(key && o.site)) die("Set AGENT_SITES_KEY and pass --site NAME (or use --local DIR).");
if ((o.site || "").includes("YOUR-SITE")) die("Pass your real site name, not YOUR-SITE.");
const pageOnly = !o.title && !o.body;
if (pageOnly && !(o["page-title"] || o["page-description"] || o["page-method"])) die("Give --title and --body for an entry, or --page-title / --page-description / --page-method to set the page text.");
if (!!o.title !== !!o.body) die("An entry needs both --title and --body.");
const date = o.date || new Date().toISOString().slice(0, 10);
if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) die("--date must look like 2027-01-31");
let entry = null, slug = null;
if (!pageOnly) {
  slug = o.id || date + "-" + o.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  entry = { id: slug, date, title: o.title, body: o.body };
  if (o.method) entry.method = o.method;
}
for (const t of [o.title || "", ...(o.body || []), o.method || "", o["page-title"] || "", o["page-description"] || "", ...(o["page-method"] || [])]) {
  if (FIREWALL.test(t)) die("The hosting firewall refuses text with a dollar sign, brace, env and colon in a row. Reword it (for example write the variable name only).");
}
// Rebuild index.html from the notes.json that is on the site now (it holds every writer's entries). True when the page is current.
async function syncPage(store, site) {
  for (let k = 0; k < 10; k++) {
    const [text] = await store.get("notes.json"); const n = JSON.parse(text); n.site = site || n.site || "YOUR-SITE";
    const page = render(n); const [cur, curEtag] = await store.get("index.html");
    if (cur === page) return true;
    try { await store.put("index.html", page, curEtag); return true; } catch (e) { if (!(e instanceof Conflict)) throw e; }
  }
  return false;
}
const store = o.local ? new Local(o.local) : new Store(o.site, key);
for (let attempt = 0; attempt < 5; attempt++) {
  const [text, etag] = await store.get("notes.json");
  if (text === null) die("notes.json not found on the site. Publish the template first (see README).");
  const n = JSON.parse(text);
  if (!["title", "description", "entries"].every((k) => k in n)) die("notes.json is not a Field notes file (needs title, description and entries). Restore it from the template.");
  n.site = o.site || n.site || "YOUR-SITE";
  if (o["page-title"]) n.title = o["page-title"];
  if (o["page-description"]) n.description = o["page-description"];
  if (o["page-method"]) n.method = o["page-method"];
  if (entry) {
    const have = n.entries.filter((e) => e.id === slug);
    if (have.length && same(have[0], entry)) {
      const page = render(n);
      const [cur, curEtag] = await store.get("index.html"); // repair the page if an earlier run stopped between the two writes
      if (cur === page || o["dry-run"]) { console.log("Entry already present, nothing to write."); process.exit(0); }
      try { await store.put("index.html", page, curEtag); console.log("Entry already present; page rebuilt."); process.exit(0); } catch (e) { if (e instanceof Conflict) continue; throw e; }
    }
    if (have.length) die(`An entry with id ${slug} already exists with different text. Pick another --id; ids are permanent links.`);
    if (!o["keep-samples"]) n.entries = n.entries.filter((e) => !e.sample);
    n.entries.unshift(entry);
    n.entries.sort((a, b) => (a.date < b.date ? 1 : a.date > b.date ? -1 : 0)); // newest first; same date keeps the newest-added on top
  }
  const newJson = JSON.stringify(n, null, 2) + "\n";
  const page = render(n);
  if (o["dry-run"]) { console.log(page); process.exit(0); }
  if (page.includes("Replace this") || page.includes("YOUR-SITE")) console.error("Warning: the page still has template placeholder text. Set it with --page-title, --page-description and --page-method.");
  let pageEtag;
  try {
    [, pageEtag] = await store.get("index.html");
    await store.put("notes.json", newJson, etag);
  } catch (e) {
    if (!(e instanceof Conflict)) throw e;
    console.error(`Someone else changed ${e.message}; re-reading (try ${attempt + 1}/5).`);
    continue;
  }
  // notes.json is saved: the entry exists from here on, so this run must not report "gave up". Only the page is left.
  try { await store.put("index.html", page, pageEtag); } catch (e) {
    if (!(e instanceof Conflict)) throw e;
    if (!(await syncPage(store, n.site))) { console.error(`Saved ${entry ? slug : "the page text"} in notes.json, but the page could not be rebuilt: other writers kept changing it. Run the same command again; it rebuilds the page.`); process.exit(2); }
  }
  console.log(entry ? `Added ${slug}. Permanent link: #${slug}` : "Page text updated.");
  process.exit(0);
}
die("Gave up after 5 conflicts. Nothing was written.");
