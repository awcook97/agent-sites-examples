// Reliability matrix adapter: the JavaScript client. Usage: node js_adapter.mjs NAME   (env: AGENT_SITES_URL, KEY, FRESH=1)
import * as a from "../../../javascript/agentSites.mjs";
const name = process.argv[2];
try {
  const key = process.env.FRESH ? await a.createAccount() : process.env.KEY;
  await a.createSite(key, name);
  await a.listFiles(key, name);
  await a.putFile(key, name, "index.html", "<h1>hi</h1>", "text/html", { ifNoneMatch: "*" });
  console.log("OK");
} catch (e) { console.error(`${e.name}: ${e.message}`); process.exit(1); }
