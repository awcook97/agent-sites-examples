// Run: node quickstart.mjs my-site-name   (from any folder: node javascript/quickstart.mjs my-site-name)
// Set AGENT_SITES_API_KEY to reuse an account; otherwise one is created and its key is saved in ./agent-sites-key.txt (mode 600, not printed).
// The page is public, and the script deletes the test site at the end unless KEEP=1.
import { writeFileSync } from "node:fs";
import * as a from "./agentSites.mjs";

const name = process.argv[2] || "my-first-agent-site";
let key = process.env.AGENT_SITES_API_KEY;
if (!key) {
  key = await a.createAccount();
  writeFileSync("agent-sites-key.txt", key + "\n", { mode: 0o600 });
  console.log("api_key saved in ./agent-sites-key.txt (only you can read it; it cannot be recovered, keep a copy)");
}

const site = await a.createSite(key, name);
await a.putFile(key, name, "index.html",
  "<!doctype html><title>Hello</title><h1>Hello from an agent</h1><p>Published with the Agent Sites API.</p>");
console.log("live at", site.url);

try { await a.putFile(key, name, "bad.html", "<script>alert(1)</script>"); }
catch (e) { console.log("script rejected on free tier:", e.status); }

if (process.env.KEEP !== "1") { await a.deleteSite(key, name); console.log("test site deleted"); }
