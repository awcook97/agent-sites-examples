#!/usr/bin/env node
/* buy_upgrade.mjs - Node twin of buy_upgrade.py: an agent buys an upgrade for ITS OWN site (JavaScript tier, extra pages, form inbox, data store, ...) the honest way:
 reads the terms, shows them to its owner, WAITS for an explicit yes that names the amount, pays exactly that amount in ONE payment with the official x402 client
 (@x402/fetch), saves a receipt with the end date, optionally uploads the new pages, reports. The same script does renewals. Node 18+.
 Install once:  npm install @x402/fetch @x402/evm viem

   node buy_upgrade.mjs SITE --addon javascript --api-key-file site.key                                   # shows the terms for the owner, pays NOTHING (exit 10)
   node buy_upgrade.mjs SITE --addon javascript --api-key-file site.key --key-file wallet.key --yes-usd 5.00   # only after the owner said yes to $5.00
   node buy_upgrade.mjs SITE --addon pages --pages 2 ...                                                  # extra pages (when the service offers them)
   node buy_upgrade.mjs SITE --addon javascript --api-key-file site.key --check-renewal                    # cron: exit 10 when the end date is within 30 days

 --addon: javascript, forms, data, private, analytics, pro, pages, history (one path, --path FILE). --years N (1-10). --upload DIR sends the files of DIR after the purchase (--upload-only: no purchase).
 --api-key-file holds the SITE's api key (or AGENT_SITES_API_KEY); --key-file holds the private key of YOUR wallet (USDC on Base). Neither is printed.
 The owner's yes is --yes-usd AMOUNT and must equal the price shown. Without it nothing is paid, ever. Payments cannot be reversed.
 Exit codes: 0 done (or nothing due); 1 error (nothing paid unless it says so); 2 terms refused or approved amount differs (nothing paid); 3 paid, some files not uploaded;
 4 stopped: the payment's fate is unknown or the service refused extra pages (this script never signs a second payment without proof); 10 the OWNER must decide. */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

// Text from the service (terms, owner text, error messages) is printed to a terminal: drop control characters (ESC sequences, bells, carriage returns, bidi overrides) so it cannot rewrite the screen.
const CTL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;
for (const k of ["log", "error"]) { const o = console[k].bind(console); console[k] = (...a) => o(...a.map((x) => (typeof x === "string" ? x.replace(CTL, "") : x))); }

const USDC = { "eip155:8453": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e" };
const RPC = { "eip155:8453": "https://mainnet.base.org", "eip155:84532": "https://sepolia.base.org" };
const ROUTES = { javascript: "upgrade", forms: "forms", data: "buy/data", private: "buy/private", analytics: "buy/analytics", pro: "buy/pro", pages: "buy/pages", history: "buy/history" };
const NOEND = ["pages", "history"];   // add-ons with no end date: one payment, nothing to renew, no end date to check
const RENEW_DAYS = 30;
function refusalHint(j) {
  if (!j || j.error !== "payment_invalid" || j.reason !== "resource_is_another_item") return "";
  const c = (x) => String(x ?? "?").replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g, "").slice(0, 200);
  return `the service refused the payment BEFORE settling it, so nothing was charged: the signed payment names ${c(j.payment_names)} but it was sent to ${c(j.sent_to)}. Request the address you really want to buy, read its 402, and sign that one.`;
}
const die = (msg, code = 1) => { console.error("buy_upgrade: " + msg); process.exit(code); };

// The Idempotency-Key for ONE payment: 32 random bytes from the operating system's secure generator, as 43 URL-safe characters (the service accepts 32 to 128 of A-Za-z0-9_-).
// Never derive it from anything public (the payment's nonce, the wallet, a transaction hash, a counter or the time): the service gives access to whoever repeats the same signed payment WITH this key.
function newIdemKey() { const k = crypto.randomBytes(32).toString("base64url"); if (!/^[A-Za-z0-9_-]{32,128}$/.test(k)) die("internal error: the Idempotency-Key is not in the accepted form"); return k; }
const atomic = (usd) => { const [w, f = ""] = String(usd).split("."); return BigInt(w) * 1000000n + BigInt((f + "000000").slice(0, 6)); };
const fmt = (price) => { const a = atomic(price), w = a / 1000000n, f = String(a % 1000000n).padStart(6, "0").replace(/0+$/, ""); return `${w}.${f.padEnd(2, "0")}`; };
const when = (ts) => new Date(ts * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC";
const now = () => Date.now() / 1000;

async function http(method, url, headers = {}, body, timeout = 30000) {
  const h = { Accept: "application/json", "User-Agent": "buy-upgrade-example/1", ...headers };
  let data; if (body !== undefined) { data = typeof body === "string" || Buffer.isBuffer(body) ? body : JSON.stringify(body); if (typeof body === "object" && !Buffer.isBuffer(body)) h["Content-Type"] = "application/json"; }
  const r = await fetch(url, { method, headers: h, body: data, signal: AbortSignal.timeout(timeout), redirect: "manual" });
  return { status: r.status, headers: r.headers, body: Buffer.from(await r.arrayBuffer()) };
}
const jb = (b) => { try { const j = JSON.parse(b.toString("utf8")); return j && typeof j === "object" && !Array.isArray(j) ? j : {}; } catch { return {}; } };
const parseTs = (v) => { if (typeof v === "number" && v > 0) return Math.floor(v); if (typeof v === "string" && v) { const t = Date.parse(v); return Number.isNaN(t) ? null : Math.floor(t / 1000); } return null; };

function parseArgs(argv) {
  const o = { years: 1, pages: 1, baseUrl: "https://agentsites.org", network: "eip155:8453", out: "./receipts" };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i], need = () => argv[++i] ?? die(`${a} needs a value`);
    if (a === "--addon") o.addon = need(); else if (a === "--years") o.years = Number(need()); else if (a === "--pages") o.pages = Number(need()); else if (a === "--path") o.path = need();
    else if (a === "--api-key-file") o.apiKeyFile = need(); else if (a === "--key-file") o.keyFile = need(); else if (a === "--base-url") o.baseUrl = need();
    else if (a === "--network") o.network = need(); else if (a === "--rpc-url") o.rpcUrl = need(); else if (a === "--yes-usd") o.yesUsd = need(); else if (a === "--out") o.out = need();
    else if (a === "--upload") o.upload = need(); else if (a === "--upload-only") o.uploadOnly = true; else if (a === "--check-renewal") o.checkRenewal = true; else if (a === "--again") o.again = true;
    else if (a.startsWith("--")) die(`unknown option ${a}`); else if (!o.site) o.site = a; else die("give one site name only");
  }
  if (!o.site || !ROUTES[o.addon]) die(`usage: node buy_upgrade.mjs SITE --addon {${Object.keys(ROUTES).join("|")}} [--years N] [--pages N] [--path FILE (history)] --api-key-file FILE [--yes-usd AMOUNT --key-file WALLET] [--upload DIR] [--check-renewal]`);
  return o;
}

class Site {
  constructor(o) {
    this.o = o; this.name = o.site; this.base = o.baseUrl.replace(/\/+$/, "");
    this.key = (o.apiKeyFile ? fs.readFileSync(o.apiKeyFile, "utf8") : process.env.AGENT_SITES_API_KEY || "").trim();
    if (!this.key) die("give the site's api key: --api-key-file FILE or AGENT_SITES_API_KEY");
    this.auth = { Authorization: "Bearer " + this.key };
    this.route = `${this.base}/api/v1/sites/${this.name}/${ROUTES[o.addon]}`;
    this.url = this.route + (!NOEND.includes(o.addon) && o.years > 1 ? `?years=${o.years}` : "");
    this.body = o.addon === "pages" ? { pages: o.pages, years: o.years || 1 } : o.addon === "history" ? { path: o.path } : undefined;
  }
  async activeUntil() {
    if (NOEND.includes(this.o.addon)) return null;
    const r = await http("GET", `${this.base}/api/v1/sites/${this.name}/buy-requirements?addon=${this.o.addon}&years=1`, this.auth);
    return r.status === 200 ? parseTs(jb(r.body).active_until) : null;
  }
}

function pageLimit(d, what) {
  const lines = [`buy_upgrade: ${what}: the service refused because of the page limit. ${String(d.message || "").slice(0, 600)}`, ...(Array.isArray(d.options) ? d.options.slice(0, 6) : []).map((x) => "  " + String(x).slice(0, 500)),
    "Nothing was paid. Extra pages need the owner's yes and their own wallet; the free way is one page with sections (#about). Exit code 4."];
  console.error(lines.join("\n")); process.exit(4);
}

async function readTerms(s, network) {
  let r; try { r = await http("POST", s.url, s.auth, s.body); } catch (e) { die(`could not reach the service: ${e.cause?.code || e.message}`); }
  const j = jb(r.body);
  if ((r.status === 400 || r.status === 404) && s.o.addon === "history") die(`HTTP ${r.status}: ${j.error || "refused"} ${String(j.message || "").slice(0, 300)}. The file must exist on the site first; nothing was paid.`, 2);
  if (r.status === 404) die(`HTTP 404: ${j.error || "no such site or add-on"}. Check the site name and that the api key is the site owner's.`);
  if (r.status === 403 && j.error === "page_limit") pageLimit(j, "asking for extra pages");
  if (r.status === 401) die("the service refused the api key (401).");
  if (r.status === 409 && j.error === "history_already_bought") { console.log(`Version history for ${s.o.path} on ${s.o.site} is already bought: nothing to pay. List the versions with history_check.py.`); process.exit(0); }
  if (r.status === 200) die(`the service answered 200 without asking for money (${j.error || j.note || "already active?"}). Nothing to pay.`);
  if (r.status !== 402) die(`unexpected answer HTTP ${r.status}: ${String(j.error || r.body.toString().slice(0, 120))}`);
  const acc = (j.accepts || [{}])[0] || {};
  const t = { price: String(j.price_usd ?? ""), amount: String(acc.amount ?? ""), network: acc.network, asset: String(acc.asset ?? "").toLowerCase(), payTo: acc.payTo || "", what: (j.resource || {}).description || "", ownerText: j.for_your_owner, accepts: (j.accepts || []).length, steps: j.steps || [] };
  const p = [];
  if (!/^\d{1,10}(\.\d{1,6})?$/.test(t.price)) p.push("the reply gives no readable price_usd");
  else if (/^\d+$/.test(t.amount) && BigInt(t.amount) !== atomic(t.price)) p.push("the amount to sign differs from the price shown");
  if (t.steps.length > 1 || (j.operator_fee_atomic !== undefined && !["0", 0, ""].includes(j.operator_fee_atomic))) p.push("this purchase needs TWO payments; this script pays exactly one");
  if (t.network !== network) p.push(`network ${t.network} is not the expected ${network}`);
  if (t.asset !== (USDC[network] || "?")) p.push(`asset ${t.asset} is not USDC on ${network}`);
  if (!/^0x[0-9a-fA-F]{40}$/.test(t.payTo)) p.push("no valid payee address");
  if (t.accepts !== 1) p.push(`${t.accepts} payment options offered; expected exactly one`);
  return [t, p];
}

function ownerText(o, t, until) {
  if (t.ownerText) return String(t.ownerText).slice(0, 2000);
  const yrs = !NOEND.includes(o.addon) && o.years > 1 ? ` for ${o.years} year(s)` : "";
  return `Site ${o.site} wants to buy: ${t.what}${yrs}.\n  Cost: $${fmt(t.price)} USDC, ONE payment, from your wallet to ${t.payTo} on ${t.network}.\n` +
    `  ${o.addon === "history" ? "One payment for this ONE path (" + o.path + "); no yearly fee; it starts with the version that is current now, earlier versions do not exist. Another path is another purchase." : until && until > now() ? "Active now until " + when(until) + "; this adds to it." : "Not active now."}\n  Payments are final, except one for something you paid for and did not get (write to support@agentsites.org with the transaction id); payments cannot be reversed by the service. Nothing is paid unless you answer with an explicit yes that names the amount.`;
}

const receiptPath = (o) => path.join(o.out, `.upgrade-${o.site}-${o.addon}${o.addon === "history" ? "-" + crypto.createHash("sha1").update(o.path).digest("hex").slice(0, 10) : ""}.json`);   // history is bought per path: another path is another purchase
const save = (p, d) => { fs.mkdirSync(path.dirname(p), { recursive: true }); fs.writeFileSync(p, JSON.stringify(d), { mode: 0o600 }); fs.chmodSync(p, 0o600); };

async function authUsed(rpc, usdc, from, nonce) {
  const data = "0xe94a0102" + from.toLowerCase().replace("0x", "").padStart(64, "0") + nonce.toLowerCase().replace("0x", "").padStart(64, "0");
  try { const r = await http("POST", rpc, {}, { jsonrpc: "2.0", id: 1, method: "eth_call", params: [{ to: usdc, data }, "latest"] }, 20000); const res = jb(r.body).result; return typeof res === "string" && /^0x[0-9a-fA-F]{64}$/.test(res) ? BigInt(res) !== 0n : null; } catch { return null; }
}

async function safeToSignAgain(rc, o) {
  let from, nonce, vb;
  try { const au = JSON.parse(Buffer.from(rc.signature, "base64").toString()).payload.authorization; ({ from, nonce } = au); vb = Number(au.validBefore); if (!from || !nonce || !vb) throw 0; }
  catch { die("cannot read the saved payment, so I cannot prove the old one is dead. Not paying. Write to support@agentsites.org.", 4); }
  const rpc = o.rpcUrl || RPC[o.network] || die("no RPC endpoint known; give --rpc-url. Not paying.", 4);
  const left = vb - Math.floor(now());
  if (left > 0) {
    if (left > 300) die(`the old signed payment can still be settled until ${when(vb)}. Not paying yet: run again after that time.`, 4);
    console.log(`The old signed payment stays valid for ${left} more seconds; waiting before checking the chain.`); await new Promise((r) => setTimeout(r, (left + 3) * 1000));
  }
  const used = await authUsed(rpc, USDC[o.network], from, nonce);
  if (used === null) die(`cannot read the chain through ${rpc}, so I cannot prove the old payment did not move money. Not paying.`, 4);
  if (used) die(`the chain says the old payment WAS used (wallet ${from}, nonce ${nonce}) but the end date did not move. Not paying again. Write to support@agentsites.org with the site name and your wallet history.`, 4);
  console.log("Checked on chain: the old payment was never used and has expired. A new payment is safe.");
}

async function landed(s, rc) {
  if (NOEND.includes(s.o.addon)) return [true, null];
  const n = await s.activeUntil();
  return [n !== null && n >= (rc.until_before || 0) + (rc.years || 1) * 365 * 86400 - 3 * 86400 && n > now(), n];
}

async function finish(s, o, rc, tx = "") {
  const [ok, until] = await landed(s, rc);
  save(receiptPath(o), { state: "paid", site: o.site, addon: o.addon, amount_usd: rc.amount_usd, years: rc.years, pay_to: rc.pay_to, network: o.network, transaction: tx, paid_at: Math.floor(now()), active_until: until });
  console.log(`PAID $${rc.amount_usd} for ${o.addon} on ${o.site}. ` + (until ? `Active until ${when(until)}. ` : "") + `Receipt: ${receiptPath(o)}` + (tx ? ` (transaction ${tx})` : ""));
  if (!ok) console.log("WARNING: the service did not (yet) show a later end date. Check GET buy-requirements before relying on it.");
  return true;
}

async function resume(s, o, rc) {
  console.log(`An earlier attempt (${when(rc.started || 0)}) was signed and sent but its answer never arrived. Checking what the service says before anything else.`);
  let [ok] = NOEND.includes(o.addon) ? [false] : await landed(s, rc);
  if (ok) { console.log("The end date moved: the purchase landed."); return finish(s, o, rc); }
  if (!rc.signature) die("no saved payment to repeat. Check your wallet and the payee, and write to support@agentsites.org before paying again.", 4);
  console.log("The end date did not move. Repeating the SAME signed payment (the service never charges the same signature twice).");
  const r = await http("POST", s.url, { ...s.auth, "PAYMENT-SIGNATURE": rc.signature, "Idempotency-Key": rc.key || "" }, s.body); const j = jb(r.body);
  if (r.status === 200 && !String(j.note || "").includes("duplicate")) return finish(s, o, rc, String(j.transaction || ""));
  [ok] = NOEND.includes(o.addon) ? [false] : await landed(s, rc);
  if (ok) return finish(s, o, rc, String(j.transaction || ""));
  if (r.status === 402 && ["payment_invalid", "settlement_failed"].includes(j.error)) {
    console.log(`The service refused that payment (${j.error}: ${j.reason}). Checking the chain before signing anything new.`);
    await safeToSignAgain(rc, o); fs.unlinkSync(receiptPath(o)); return null;
  }
  if (r.status === 409 && j.error === "payment_in_progress") die("the service is still working on the earlier payment. Wait a minute and run the same command again.", 4);
  die(`the payment may have been TAKEN but the end date did not move (HTTP ${r.status}: ${j.error || j.note || ""}, transaction ${j.transaction || "unknown"}). Do not pay again. Write to support@agentsites.org with the site name and this transaction hash.`, 4);
}

async function pay(s, o, t) {
  if (!o.keyFile) die("paying needs --key-file (your wallet's private key in a file)");
  let x402Client, wrapFetchWithPayment, registerExactEvmScheme, privateKeyToAccount;
  try { ({ x402Client, wrapFetchWithPayment } = await import("@x402/fetch")); ({ registerExactEvmScheme } = await import("@x402/evm/exact/client")); ({ privateKeyToAccount } = await import("viem/accounts")); }
  catch { die("install the client first: npm install @x402/fetch @x402/evm viem"); }
  if (fs.statSync(o.keyFile).mode & 0o077) console.error("warning: the key file can be read by others; chmod 600 it");
  let key = fs.readFileSync(o.keyFile, "utf8").trim(); if (!key.startsWith("0x")) key = "0x" + key;
  const approved = atomic(o.yesUsd), client = new x402Client();
  registerExactEvmScheme(client, { signer: privateKeyToAccount(key) }); key = "";
  client.setSpendControls({ maxAmountPerPayment: "$" + o.yesUsd });   // the client's own limit is the approved amount
  client.onBeforePaymentCreation(async (ctx) => {
    const r = ctx.selectedRequirements;
    if (BigInt(r.amount) !== approved) return { abort: true, reason: "amount differs from the amount the owner approved" };
    if (String(r.payTo).toLowerCase() !== t.payTo.toLowerCase()) return { abort: true, reason: "payee changed since the terms were read" };
  });
  const untilBefore = (await s.activeUntil()) || 0, idem = newIdemKey();
  const baseRc = { state: "unconfirmed", started: now(), site: o.site, addon: o.addon, amount_usd: o.yesUsd, years: o.years || 1, pay_to: t.payTo, until_before: untilBefore, key: idem };
  client.onAfterPaymentCreation(async (ctx) => save(receiptPath(o), { ...baseRc, signature: Buffer.from(JSON.stringify(ctx.paymentPayload)).toString("base64") }));
  let r;
  try {
    r = await wrapFetchWithPayment(fetch, client)(s.url, { method: "POST", headers: { ...s.auth, "Idempotency-Key": idem, Accept: "application/json", ...(s.body ? { "Content-Type": "application/json" } : {}) }, body: s.body ? JSON.stringify(s.body) : undefined, signal: AbortSignal.timeout(60000) });
  } catch (e) {
    if (fs.existsSync(receiptPath(o)) && JSON.parse(fs.readFileSync(receiptPath(o), "utf8")).state === "unconfirmed")
      die(`CONNECTION BROKE after the payment was signed and sent (${e?.name || "Error"}). It may or may not have been taken. Do NOT sign a new payment. Run the same command again: it first checks the end date, then repeats the SAME signed payment, which is never charged twice.`, 4);
    die(`NOT PAID: ${e?.message || e}. Nothing was signed that could have been taken.`, 1);
  }
  const body = Buffer.from(await r.arrayBuffer());
  if (r.status !== 200) {
    const j = jb(body); if (r.status === 403 && j.error === "page_limit") pageLimit(j, "buying");
    try { fs.unlinkSync(receiptPath(o)); } catch {}
    if (refusalHint(j)) die(`not delivered (HTTP ${r.status}): ${refusalHint(j)}`);
    die(`not delivered: HTTP ${r.status} ${String(j.error || body.toString().slice(0, 200))}. Check your wallet before trying again.`);
  }
  let tx = ""; try { tx = JSON.parse(Buffer.from(r.headers.get("PAYMENT-RESPONSE") || "", "base64").toString() || "{}").transaction || ""; } catch {}
  return finish(s, o, baseRc, tx);
}

async function upload(s, o) {
  let sent = 0; const bad = [];
  const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).filter((e) => !e.name.startsWith(".")).sort((a, b) => a.name.localeCompare(b.name)).flatMap((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : [path.join(d, e.name)]));
  for (const p of walk(o.upload)) {
    const rel = path.relative(o.upload, p).split(path.sep).join("/"); let r;
    try { r = await http("PUT", `${s.base}/api/v1/sites/${s.name}/files/${rel.split("/").map(encodeURIComponent).join("/")}`, { ...s.auth, "Content-Type": "application/octet-stream" }, fs.readFileSync(p), 60000); } catch (e) { r = { status: 0, body: Buffer.from(String(e.message)) }; }
    const j = jb(r.body);
    if (r.status === 403 && j.error === "page_limit") { console.log(`${sent} file(s) were uploaded before this one.`); pageLimit(j, `uploading ${rel}`); }
    if (r.status === 200 || r.status === 201) { sent++; console.log(`uploaded ${rel}`); } else { bad.push(rel); console.log(`could not upload ${rel}: HTTP ${r.status} ${String(j.error || "")}`); }
  }
  console.log(`Uploaded ${sent} file(s).` + (bad.length ? ` NOT uploaded: ${bad.join(", ")}` : ""));
  return bad;
}

async function after(s, o) {
  if (o.upload && fs.existsSync(o.upload) && fs.statSync(o.upload).isDirectory()) { const bad = await upload(s, o); if (bad.length) process.exit(3); }
  console.log("Done.");
}

async function main() {
  const o = parseArgs(process.argv.slice(2));
  if (!/^[a-z0-9-]{3,32}$/.test(o.site)) die("site names are 3-32 characters: a-z 0-9 -");
  if (!(o.years >= 1 && o.years <= 10)) die("--years must be 1 to 10");
  if (o.yesUsd !== undefined && !/^\d{1,10}(\.\d{1,6})?$/.test(o.yesUsd)) die("--yes-usd must look like 5 or 5.00");
  if (o.addon === "history") {
    o.path = String(o.path || "").replace(/^\/+/, "");
    if (!o.path || o.path.length > 300 || o.path.split("/").includes("..") || /[\u0000-\u001f\u007f]/.test(o.path)) die("--addon history needs --path FILE, the one page or file to keep versions of (no .. and no control characters)", 2);
  } else if (o.path) die("--path is only for --addon history", 2);
  const s = new Site(o), rp = receiptPath(o);
  if (o.uploadOnly) { if (!(o.upload && fs.existsSync(o.upload))) die("--upload-only needs --upload DIR"); if ((await upload(s, o)).length) process.exit(3); return; }
  if (o.checkRenewal) {
    const until = await s.activeUntil();
    if (NOEND.includes(o.addon) || until === null) die("this add-on has no end date to check");
    if (until > now() + RENEW_DAYS * 86400) { console.log(`${o.addon} on ${o.site} is active until ${when(until)} (${Math.floor((until - now()) / 86400)} days): nothing due.`); return; }
    console.log(`RENEWAL DUE: ${o.addon} on ${o.site} ` + (until <= now() ? `ended ${when(until)}.` : `ends ${when(until)} (${Math.floor((until - now()) / 86400)} days left).`) + " Asking the owner below.");
  }
  let rc = null; try { rc = JSON.parse(fs.readFileSync(rp, "utf8")); } catch {}
  if (rc && rc.state === "paid" && !o.checkRenewal && !o.again && ((await s.activeUntil()) || rc.active_until || 0) > now() + RENEW_DAYS * 86400) {
    console.log(`Already bought: the receipt shows ${o.addon} on ${o.site} paid $${rc.amount_usd} and active until ${when((await s.activeUntil()) || rc.active_until)}. Nothing to do (use --again to add more time on purpose).`); return after(s, o);
  }
  if (rc && rc.state === "unconfirmed" && o.yesUsd && o.keyFile) { if (await resume(s, o, rc)) return after(s, o); }
  else if (rc && rc.state === "unconfirmed") console.log("NOTE: an earlier attempt was signed and sent without a confirmed answer. Run again with --yes-usd (same amount) to settle it; nothing is signed twice.");
  const [t, problems] = await readTerms(s, o.network), until = await s.activeUntil();
  console.log(ownerText(o, t, until));
  if (problems.length) { problems.forEach((x) => console.log("REFUSED: " + x)); console.log("Nothing was paid."); process.exit(2); }
  if (!o.yesUsd) { console.log(`\nNOT PAID. Waiting for the owner. Only after an explicit yes that names $${fmt(t.price)}, run again with --yes-usd ${fmt(t.price)} (and --key-file). Exit 10 = owner decision needed.`); process.exit(10); }
  if (atomic(o.yesUsd) !== atomic(t.price)) die(`the owner approved $${o.yesUsd} but the price now is $${fmt(t.price)}. Nothing was paid. Ask again with the current price.`, 2);
  await pay(s, o, t); await after(s, o);
}
main().catch((e) => die(String(e?.message || e)));
