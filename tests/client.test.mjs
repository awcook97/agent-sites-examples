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

// Bot check handling: a second stub with a counter-based mode.
const PAGE = "<html><head><title>One moment, please...</title></head><body>checking</body></html>";
let S;
const reset = (o = {}) => (S = { bcLeft: 0, always: false, landThenBc: false, sites: new Set(), files: {}, log: [], ...o });
const bsrv = http.createServer((req, res) => {
  let b = ""; req.on("data", (d) => (b += d));
  req.on("end", () => {
    S.log.push(req.method);
    const page = () => { res.writeHead(200, { "Content-Type": "text/html" }); res.end(PAGE); };
    const send = (c, o, t = "application/json") => { res.writeHead(c, { "Content-Type": t }); res.end(typeof o === "string" ? o : JSON.stringify(o)); };
    if (S.always) return page();
    const landed = ["POST", "PUT", "DELETE"].includes(req.method) && S.landThenBc && !S.log.slice(0, -1).includes(req.method);
    if (!landed && S.bcLeft > 0) { S.bcLeft--; return page(); }
    const parts = req.url.split("/"); let out;
    if (req.url === "/api/v1/sites" && req.method === "POST") { S.sites.add(JSON.parse(b).name); out = [201, { name: JSON.parse(b).name }]; }
    else if (parts.length === 5 && parts[3] === "sites") {
      const ok = S.sites.has(parts[4]); if (req.method === "DELETE") S.sites.delete(parts[4]);
      out = ok || (req.method === "DELETE" && landed) ? [200, { name: parts[4] }] : [404, { error: "not_found" }];
    } else if (req.url.includes("/files/")) {
      if (req.method === "PUT") { if (req.headers["if-none-match"] && req.url in S.files) out = [412, { error: "precondition_failed" }]; else { S.files[req.url] = b; out = [200, { ok: true }]; } }
      else out = req.url in S.files ? [200, S.files[req.url], "text/plain"] : [404, { error: "not_found" }];
    } else if (req.url === "/api/v1/missing") out = [404, { error: "not_found" }];
    else if (req.url === "/api/v1/boom") out = [500, { error: "boom" }];
    else out = [200, { ok: true }];
    if (landed) return page();
    send(...out);
  });
});
await new Promise((r) => bsrv.listen(0, "127.0.0.1", r));
process.env.AGENT_SITES_RETRY_BASE_MS = "0";
process.env.AGENT_SITES_URL = `http://127.0.0.1:${bsrv.address().port}`;
// the module reads BASE at import time, so a fresh import points at the second stub
const bc = await import("../javascript/agentSites.mjs?botcheck");
test("bot check: GET succeeds after retries", async () => {
  reset({ bcLeft: 3 });
  assert.deepEqual(await bc.listFiles("k", "s"), { ok: true }); assert.equal(S.log.length, 4);
});
test("bot check: gives up after exactly 5 tries with a typed error", async () => {
  reset({ always: true });
  const e = await bc.listFiles("k", "s").catch((x) => x);
  assert.ok(e instanceof bc.BotCheckError); assert.match(e.message, /One moment, please/); assert.match(e.message, /does not try to solve or bypass/);
  assert.equal(S.log.length, 5);
});
test("bot check: POST /sites is verified with GET, not repeated", async () => {
  reset({ landThenBc: true });
  assert.deepEqual(await bc.createSite("k", "zz-test-x"), { name: "zz-test-x" });
  assert.deepEqual(S.log, ["POST", "GET"]);
  reset({ bcLeft: 1 }); await bc.createSite("k", "zz-test-y");
  assert.deepEqual(S.log, ["POST", "GET", "POST"]);
});
test("bot check: unconditional write is not repeated", async () => {
  reset({ always: true });
  const e = await bc.putFile("k", "s", "a.html", "x").catch((x) => x);
  assert.ok(e.botCheck && e.writeUnknown); assert.equal(S.log.length, 1);
});
test("bot check: deleteSite GET-first", async () => {
  reset({ landThenBc: true, sites: new Set(["zz-test-d"]) });
  await bc.deleteSite("k", "zz-test-d"); assert.deepEqual(S.log, ["DELETE", "GET"]); assert.ok(!S.sites.has("zz-test-d"));
});
test("bot check: JSON 404 and 500 are not retried", async () => {
  for (const [path, code] of [["/api/v1/missing", 404], ["/api/v1/boom", 500]]) {
    reset(); const e = await bc._call("GET", path, { key: "k" }).catch((x) => x);
    assert.ok(!e.botCheck); assert.equal(e.status, code);
    assert.equal(S.log.length, 1);
  }
});
test("bot check: conditional PUT 412 verifies the file", async () => {
  reset({ landThenBc: true });
  const ok = await bc._call("PUT", "/api/v1/sites/s/files/a.html", { key: "k", raw: "<p>x</p>", headers: { "If-None-Match": "*" } });
  assert.equal(ok.ok, true); assert.deepEqual(S.log, ["PUT", "PUT", "GET"]);
  reset({ bcLeft: 1, files: { "/api/v1/sites/s/files/a.html": "someone else" } });
  const e = await bc._call("PUT", "/api/v1/sites/s/files/a.html", { key: "k", raw: "<p>x</p>", headers: { "If-None-Match": "*" } }).catch((x) => x);
  assert.equal(e.status, 412);
});
test.after(() => { srv.close(); bsrv.close(); });
