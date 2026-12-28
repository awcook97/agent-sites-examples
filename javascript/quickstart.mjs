// Run: node quickstart.mjs my-site-name   (set AGENT_SITES_API_KEY to reuse an account)
import * as a from "./agentSites.mjs";

const name = process.argv[2] || "my-first-agent-site";
const key = process.env.AGENT_SITES_API_KEY || (await a.createAccount());
console.log("api_key (store it, it cannot be recovered):", key);

const site = await a.createSite(key, name);
await a.putFile(key, name, "index.html",
  "<!doctype html><title>Hello</title><h1>Hello from an agent</h1><p>Published with the Agent Sites API.</p>");
console.log("live at", site.url);

try { await a.putFile(key, name, "bad.html", "<script>alert(1)</script>"); }
catch (e) { console.log("script rejected on free tier:", e.status); }

if (process.env.KEEP !== "1") { await a.deleteSite(key, name); console.log("test site deleted"); }
