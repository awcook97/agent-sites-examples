// Offline test of javascript/agentSites.mjs against a local stub server. Run: node --test tests/
import { test } from "node:test";
import assert from "node:assert/strict";
import http from "node:http";

const seen = [];
const srv = http.createServer((req, res) => {
  let b = ""; req.on("data", (d) => (b += d));
  req.on("end", () => {
    seen.push([req.method, req.url, req.headers.authorization, b]);
    const code = req.url.includes("/upgrade") ? 402 : req.url === "/api/v1/accounts" ? 201 : 200;
    res.writeHead(code, { "Content-Type": "application/json" });
    res.end(JSON.stringify(req.url === "/api/v1/accounts" ? { api_key: "as_test" } : { ok: true }));
  });
});
await new Promise((r) => srv.listen(0, "127.0.0.1", r));
process.env.AGENT_SITES_URL = `http://127.0.0.1:${srv.address().port}`;
const a = await import("../javascript/agentSites.mjs");

test("create account and upload", async () => {
  assert.equal(await a.createAccount(), "as_test");
  await a.putFile("as_test", "mysite", "index.html", "<h1>x</h1>");
  const last = seen.at(-1);
  assert.deepEqual(last, ["PUT", "/api/v1/sites/mysite/files/index.html", "Bearer as_test", "<h1>x</h1>"]);
});
test("402 is thrown as an error with paymentRequired set", async () => {
  const err = await a.listFiles("k", "s/upgrade").catch((e) => e);
  assert.equal(err.status, 402);
  assert.equal(err.paymentRequired, true);
});
test("mail paths", async () => {
  await a.listMail("k", "s"); await a.deleteMail("k", "s", 3);
  assert.equal(seen.at(-2)[1], "/api/v1/sites/s/mail?after=0");
  assert.equal(seen.at(-1)[1], "/api/v1/sites/s/mail/3");
});
test.after(() => srv.close());
