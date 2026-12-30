#!/usr/bin/env node
/* buy_folder.mjs - Node twin of buy_folder.py. Reads the price of a paid Agent Sites address, checks it against YOUR limit, and (only with --pay)
 buys it with the official x402 client (@x402/fetch) and saves what you get. Node 18+.

   node buy_folder.mjs https://NAME.agentsites.org/pack/                          # shows the terms, pays nothing
   node buy_folder.mjs https://NAME.agentsites.org/pack/ --key-file wallet.key --out ./got --pay

 Install once:  npm install @x402/fetch @x402/evm viem
 --key-file holds the private key (64 hex digits) of YOUR wallet with USDC on Base; it is never printed or sent anywhere except as a signature.
 Use a wallet that holds only what you are willing to spend. Payments cannot be reversed.

 Same checks as the Python version, from the 402 reply alone (no payment): ONE payment only, price <= --max-usd if you set one (default: no limit),
 expected network (--network, default eip155:8453; Base Sepolia is eip155:84532), USDC on that network, amount signed == price shown, payee == payee shown.
 Exit codes: 0 done; 1 error (nothing paid unless it says so); 2 terms refused (nothing paid); 3 paid, some files not saved (run again: only the missing
 ones are fetched, no new payment while the access lasts); 4 a payment was sent but the answer did not arrive (run the same command again: it repeats the
 SAME signed payment with the SAME secret Idempotency-Key it saved before paying, which returns the access without a second charge; it never signs a second
 payment for that attempt). */
import fs from "node:fs";
import path from "node:path";
import crypto from "node:crypto";

// Text from the service (terms, owner text, error messages) is printed to a terminal: drop control characters (ESC sequences, bells, carriage returns, bidi overrides) so it cannot rewrite the screen.
const CTL = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;
for (const k of ["log", "error"]) { const o = console[k].bind(console); console[k] = (...a) => o(...a.map((x) => (typeof x === "string" ? x.replace(CTL, "") : x))); }

const USDC = { "eip155:8453": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e" };
const GUIDE = "https://agenticweb.forum/guides/pay-your-first-x402-request-from-a-script";
const SAFE_NAME = /^[A-Za-z0-9._-][A-Za-z0-9._ -]{0,150}$/;
function refusalHint(j) {
  if (!j || j.error !== "payment_invalid" || j.reason !== "resource_is_another_item") return "";
  const c = (x) => String(x ?? "?").replace(/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g, "").slice(0, 200);
  return `the service refused the payment BEFORE settling it, so nothing was charged: the signed payment names ${c(j.payment_names)} but it was sent to ${c(j.sent_to)}. Request the address you really want to buy, read its 402, and sign that one.`;
}
const die = (msg, code = 1) => { console.error("buy_folder: " + msg); process.exit(code); };

// The Idempotency-Key for ONE payment: 32 random bytes from the operating system's secure generator, as 43 URL-safe characters (the service accepts 32 to 128 of A-Za-z0-9_-).
// Never derive it from anything public (the payment's nonce, the wallet, a transaction hash, a counter or the time): the service gives access to whoever repeats the same signed payment WITH this key.
function newIdemKey() { const k = crypto.randomBytes(32).toString("base64url"); if (!/^[A-Za-z0-9_-]{32,128}$/.test(k)) die("internal error: the Idempotency-Key is not in the accepted form"); return k; }
const atomic = (usd) => { const [w, f = ""] = String(usd).split("."); return BigInt(w) * 1000000n + BigInt((f + "000000").slice(0, 6)); };
const stamp = (s) => new Date(s * 1000).toISOString().slice(0, 16).replace("T", " ") + " UTC";

function parseArgs(argv) {
  const o = { network: "eip155:8453", out: "./purchased", pay: false, keepClientLimit: false, maxUsd: null, keyFile: null, url: null };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i], need = () => argv[++i] ?? die(`${a} needs a value`);
    if (a === "--pay") o.pay = true; else if (a === "--keep-client-limit") o.keepClientLimit = true;
    else if (a === "--max-usd") o.maxUsd = need(); else if (a === "--network") o.network = need();
    else if (a === "--rpc-url") o.rpcUrl = need(); else if (a === "--key-file") o.keyFile = need(); else if (a === "--out") o.out = need();
    else if (a.startsWith("--")) die(`unknown option ${a}`); else if (!o.url) o.url = a; else die("give one address only");
  }
  if (!o.url) die("usage: node buy_folder.mjs ADDRESS [--max-usd N] [--keep-client-limit] [--network eip155:8453] [--key-file FILE] [--out DIR] [--pay]");
  return o;
}

async function get(url, headers = {}, soft = false) {
  try {
    const r = await fetch(url, { headers: { Accept: "application/json", "User-Agent": "buy-folder-example/1", ...headers }, signal: AbortSignal.timeout(30000), redirect: "manual" });
    return { status: r.status, headers: r.headers, body: Buffer.from(await r.arrayBuffer()) };
  } catch (e) { if (soft) throw e; die(`could not reach ${url}: ${e.cause?.code || e.message}`); }
}

async function readTerms(url, maxUsd, network) {
  const { status, body } = await get(url);
  const text = body.toString("utf8");
  if (/One moment, please/.test(text)) die("the host's bot check page answered instead of the site; try again in a few minutes");
  if (status === 200) die("this address is not behind a price (HTTP 200): nothing to buy");
  if (status === 403 && text.includes("folder_purchase_only")) die(`this is one file inside a priced folder, and the seller sells the whole folder only. Nothing was paid. Use the folder address: ${url.replace(/[^/]*$/, "")}`, 2);
  if (status === 404) die("HTTP 404: no such address, or the seller has not priced it. Ask for an exact file address.");
  if (status !== 402) die(`unexpected answer HTTP ${status}`);
  let d; try { d = JSON.parse(text); } catch { die("the 402 reply is not JSON"); }
  const acc = (d.accepts || [{}])[0] || {};
  const t = { price: String(d.price_usd ?? ""), amount: String(acc.amount ?? ""), network: acc.network, asset: String(acc.asset ?? "").toLowerCase(), payTo: acc.payTo || "",
    steps: d.steps || [], what: (d.for_sale || {}).what || (d.resource || {}).description || "", hours: (d.for_sale || {}).hours, fee: String(d.operator_fee_atomic ?? "0"), accepts: (d.accepts || []).length };
  const p = [];
  if (!/^\d{1,10}(\.\d{1,6})?$/.test(t.price)) p.push("the reply gives no readable price_usd");
  else {
    if ((t.fee !== "0" && t.fee !== "") || t.steps.length > 1 || String(d.step ?? 1) !== "1" || (/^\d+$/.test(t.amount) && BigInt(t.amount) !== atomic(t.price)))
      p.push("this purchase needs TWO payments (a fee step first). Unmodified x402 clients pay the first and then stop, with no page: not paying");
    if (maxUsd && atomic(t.price) > atomic(maxUsd)) p.push(`price $${t.price} is above your limit $${maxUsd}`);
  }
  if (t.network !== network) p.push(`network ${t.network} is not the expected ${network}`);
  if (t.asset !== (USDC[network] || "?")) p.push(`asset ${t.asset} is not USDC on ${network}`);
  if (!/^0x[0-9a-fA-F]{40}$/.test(t.payTo)) p.push("no valid payee address");
  if (t.accepts !== 1) p.push(`${t.accepts} payment options offered; expected exactly one`);
  return [t, p];
}

const writeReceipt = (file, d) => { fs.writeFileSync(file, JSON.stringify(d), { mode: 0o600 }); fs.chmodSync(file, 0o600); };

// The last attempt was signed and sent but its answer never arrived. NEVER sign again here: send the very same signed payment with the very same secret Idempotency-Key.
const RPC = { "eip155:8453": "https://mainnet.base.org", "eip155:84532": "https://sepolia.base.org" };

// true: the token contract says this signed authorisation was used (money moved); false: not used; null: cannot be read. eth_call authorizationState(address,bytes32) = 0xe94a0102
async function authUsed(rpc, usdc, from, nonce) {
  const data = "0xe94a0102" + from.toLowerCase().replace("0x", "").padStart(64, "0") + nonce.toLowerCase().replace("0x", "").padStart(64, "0");
  try {
    const r = await fetch(rpc, { method: "POST", headers: { "Content-Type": "application/json", "User-Agent": "buy-folder-example/1" }, body: JSON.stringify({ jsonrpc: "2.0", id: 1, method: "eth_call", params: [{ to: usdc, data }, "latest"] }), signal: AbortSignal.timeout(20000) });
    const res = (await r.json())?.result;
    if (typeof res !== "string" || !/^0x[0-9a-fA-F]{64}$/.test(res)) return null;
    return BigInt(res) !== 0n;
  } catch { return null; }
}

// Called only when the service says the old payment was refused. Before a NEW payment is signed the old one must be proven dead: unused on chain AND past its validBefore. Cannot be read -> stop, never pay.
async function safeToSignAgain(rc, o, url) {
  let from, nonce, vb;
  try { const au = JSON.parse(Buffer.from(rc.signature, "base64").toString()).payload.authorization; ({ from, nonce } = au); vb = Number(au.validBefore); if (!from || !nonce || !vb) throw 0; }
  catch { die("cannot read the saved payment, so I cannot prove the old one is dead. Not paying. Write to support@agentsites.org.", 4); }
  const rpc = o.rpcUrl || RPC[o.network] || die(`no RPC endpoint known for ${o.network}; give one with --rpc-url. Not paying.`, 4);
  const left = vb - Math.floor(Date.now() / 1000);
  if (left > 0) {
    if (left > 300) die(`the old signed payment can still be settled by someone until ${new Date(vb * 1000).toISOString().slice(11, 19)} UTC. Not paying yet: run again after that time.`, 4);
    console.log(`The old signed payment stays valid for ${left} more seconds; waiting for it to expire before checking the chain.`);
    await new Promise((r) => setTimeout(r, (left + 3) * 1000));
  }
  const used = await authUsed(rpc, USDC[o.network], from, nonce);
  if (used === null) die(`cannot read the chain through ${rpc} (authorizationState), so I cannot prove the old payment did not move money. Not paying; try again or give another --rpc-url.`, 4);
  if (used) die(`the chain says the old payment WAS used (authorization nonce ${nonce} of wallet ${from}): money moved but the service did not hand the access back. Not paying again. Write to support@agentsites.org with the address ${url}, the payee ${rc.pay_to} and your wallet's transaction history.`, 4);
  console.log("Checked on chain: the old payment was never used and has expired. A new payment is safe.");
}

async function resume(file, rc, o, url, t) {
  const when = stamp(rc.started || 0);
  if (!(rc.signature && rc.key)) die(`an earlier attempt (${when}) was sent but this note has no saved payment to repeat. Check the payee ${rc.pay_to} for a USDC transfer of $${rc.price_usd} and write to support@agentsites.org with the transaction hash before paying again.`, 4);
  console.log(`An earlier attempt (started ${when}) was signed and sent but its answer never arrived. Repeating the SAME signed payment with the same Idempotency-Key (no new signature): if it went through you get the access back, nothing more is charged.`);
  const r = await get(url, { "PAYMENT-SIGNATURE": rc.signature, "Idempotency-Key": rc.key });
  const tok = r.headers.get("x-access-token") || ""; let j = {}; try { j = JSON.parse(r.body.toString("utf8")); } catch {}
  if (r.status === 200 && tok) { console.log("Access returned for the earlier payment; nothing charged twice."); writeReceipt(file, { token: tok, expires: Date.now() / 1000 + Number(t.hours || 24) * 3600 - 60 }); return [tok, r.body]; }
  if (r.status === 402 && ["payment_invalid", "settlement_failed"].includes(j.error)) { console.log(`The service says that payment was refused (${j.error}: ${j.reason}). Checking the chain before signing anything new.`); await safeToSignAgain(rc, o, url); fs.unlinkSync(file); return null; }
  if (r.status === 409 && j.error === "payment_in_progress") die("the service is still working on the earlier payment. Wait a minute and run the same command again.", 4);
  die(`the payment may have been TAKEN but the service did not give the access back (HTTP ${r.status}: ${j.error || j.note || ""}, transaction ${j.transaction || "unknown"}). Do not pay again. Write to support@agentsites.org with this transaction hash and the address ${url}.`, 4);
}

async function reuseReceipt(file, url, t, o) {
  let rc; try { rc = JSON.parse(fs.readFileSync(file, "utf8")); } catch { return ["", null]; }
  if (rc.state === "unconfirmed") { const got = await resume(file, rc, o, url, t); if (got) return got; }
  if (rc.token) {
    if ((rc.expires || 0) > Date.now() / 1000) {
      const r = await get(url, { "X-Access-Token": rc.token });
      if (r.status === 200) { console.log("You already bought this and the access is still valid: not paying again."); return [rc.token, r.body]; }
      console.log(`The saved access token was refused (HTTP ${r.status}), although it should last until ${stamp(rc.expires + 60)}. Buying again.`);
    } else console.log(`Your earlier access expired at ${stamp(rc.expires + 60)}. Buying new access: $${t.price}.`);
  }
  return ["", null];
}

async function pay(o, t, receipt) {
  if (!o.keyFile) die("--pay needs --key-file (your wallet's private key in a file)");
  let x402Client, wrapFetchWithPayment, registerExactEvmScheme, privateKeyToAccount;
  try {
    ({ x402Client, wrapFetchWithPayment } = await import("@x402/fetch"));
    ({ registerExactEvmScheme } = await import("@x402/evm/exact/client"));
    ({ privateKeyToAccount } = await import("viem/accounts"));
  } catch { die("install the client first: npm install @x402/fetch @x402/evm viem"); }
  if (fs.statSync(o.keyFile).mode & 0o077) console.error("warning: the key file can be read by others; chmod 600 it");
  let key = fs.readFileSync(o.keyFile, "utf8").trim(); if (!key.startsWith("0x")) key = "0x" + key;
  const limit = o.maxUsd ? atomic(o.maxUsd) : null, price = atomic(t.price);
  const client = new x402Client();
  registerExactEvmScheme(client, { signer: privateKeyToAccount(key) }); key = "";
  // The official client refuses single payments above 1 USD by default. This script has its own checks (the price and payee shown, and --max-usd if set), so that default is switched off, or set to --max-usd.
  if (!o.keepClientLimit) client.setSpendControls(o.maxUsd ? { maxAmountPerPayment: "$" + o.maxUsd } : false);
  client.onBeforePaymentCreation(async (ctx) => {   // right before signing: a second, independent check
    const r = ctx.selectedRequirements, amt = BigInt(r.amount);
    if ((limit !== null && amt > limit) || amt !== price) return { abort: true, reason: "amount differs from the price shown or exceeds the limit" };
    if (String(r.payTo).toLowerCase() !== t.payTo.toLowerCase()) return { abort: true, reason: "payee changed since the terms were read" };
  });
  // written just before the signed payment can leave this machine
  const idem = newIdemKey();   // 256 random bits, made before paying; only its hash is stored by the service
  // written just before the signed payment can leave this machine: the signed payment itself and the secret key, so a repeat can never sign again
  client.onAfterPaymentCreation(async (ctx) => writeReceipt(receipt, { state: "unconfirmed", started: Date.now() / 1000, price_usd: t.price, pay_to: t.payTo, key: idem, signature: Buffer.from(JSON.stringify(ctx.paymentPayload)).toString("base64") }));
  let r;
  try { r = await wrapFetchWithPayment(fetch, client)(o.url, { headers: { Accept: "application/json", "Idempotency-Key": idem }, signal: AbortSignal.timeout(60000) }); }
  catch (e) {
    const msg = String(e?.message || e) + " " + String(e?.cause?.message || "");
    if (/spend|limit|maximum|exceed/i.test(msg) && !fs.existsSync(receipt)) die(`NOT PAID. The x402 client's own per-payment limit stopped this purchase before anything was signed: ${t.what} costs $${t.price} USDC and the client's limit is lower (it refuses single payments above $1 by default). Nothing was paid. To allow it, run again without --keep-client-limit, or set in your own code: client.setSpendControls({ maxAmountPerPayment: "$${t.price}" }) (or client.setSpendControls(false) to switch the limit off).`);
    if (fs.existsSync(receipt) && JSON.parse(fs.readFileSync(receipt, "utf8")).state === "unconfirmed")
      die(`CONNECTION BROKE after the payment was signed and sent (${e?.name || "Error"}). The payment may or may not have been taken, and no access token came back. Do NOT sign a new payment. Run the same command again: it repeats the SAME signed payment with the same secret key (saved next to the files), which returns the access if the payment went through and costs nothing extra. If that does not work, write to support@agentsites.org with the payee ${t.payTo}, $${t.price} and the time.`, 4);
    die(`not paid: ${e?.message || e}. Nothing was sent that could have been taken (no signed payment left this machine).`);
  }
  const token = r.headers.get("X-Access-Token") || "", body = Buffer.from(await r.arrayBuffer());
  if (r.status !== 200 || !token) {
    if (r.status === 200) die("the service answered 200 but sent no access token. Run the same command again (it repeats the same signed payment with the same key); if that does not deliver either, write to support@agentsites.org.", 4);
    try { fs.unlinkSync(receipt); } catch {}   // a refusal (verify failed, wrong network...): the service says nothing was taken
    { let jj = {}; try { jj = JSON.parse(body.toString("utf8")); } catch {} if (refusalHint(jj)) die(`not delivered (HTTP ${r.status}): ${refusalHint(jj)}`); }
    die(`not delivered: HTTP ${r.status}. Check your wallet before trying again: ${body.toString("utf8").slice(0, 200)}`);
  }
  console.log("Paid and received the answer (HTTP 200).");
  writeReceipt(receipt, { token, expires: Date.now() / 1000 + Number(t.hours || 24) * 3600 - 60 });
  return [token, body];
}

async function main() {
  const o = parseArgs(process.argv.slice(2));
  if (o.maxUsd !== null && !/^\d{1,10}(\.\d{1,6})?$/.test(o.maxUsd)) die("--max-usd must look like 5 or 5.00");
  let u; try { u = new URL(o.url); } catch { die("give the full address, starting with https://"); }
  if (!["https:", "http:"].includes(u.protocol)) die("give the full address, starting with https://");
  const [t, problems] = await readTerms(o.url, o.maxUsd, o.network);
  console.log(`For sale: ${t.what}\nPrice: $${t.price} USDC (${t.steps.length <= 1 ? "one payment" : "in " + t.steps.length + " payments, the first of them is shown here"}) on ${t.network}, first payee ${t.payTo}; access for ${t.hours || "?"} hours; your limit: ${o.maxUsd ? "$" + o.maxUsd : "none (you pay exactly the price shown, to the payee shown)"}`);
  if (problems.length) { problems.forEach((x) => console.log("REFUSED: " + x)); console.log(`Nothing was paid. How x402 payments work: ${GUIDE}`); process.exit(2); }
  console.log("Terms accepted. Nothing has been paid." + (o.pay ? "" : " Add --key-file FILE and --pay to buy."));
  if (!o.pay) return;
  fs.mkdirSync(o.out, { recursive: true });
  const receipt = path.join(o.out, ".receipt-" + (u.host + u.pathname).replace(/[^A-Za-z0-9]+/g, "_") + ".json");
  let [token, body] = await reuseReceipt(receipt, o.url, t, o);
  if (body === null) [token, body] = await pay(o, t, receipt);
  let listing = null; try { listing = JSON.parse(body.toString("utf8")); } catch {}
  if (!(listing && Array.isArray(listing.files))) {
    const dest = path.join(o.out, path.basename(u.pathname) || "index.html");
    if (fs.existsSync(dest)) die(`${dest} already exists; not overwriting`);
    fs.writeFileSync(dest, body); console.log(`Saved ${dest} (${body.length} bytes)`); return;
  }
  const base = o.url.endsWith("/") ? o.url : o.url + "/", missing = []; let saved = 0, ended = false;
  let until = "?"; try { until = stamp(JSON.parse(fs.readFileSync(receipt, "utf8")).expires + 60); } catch {}
  for (const [i, f] of listing.files.entries()) {
    const name = String(f.name ?? "");
    if (!SAFE_NAME.test(name) || name.includes("..")) { console.log(`skipped an unsafe entry: ${JSON.stringify(name)}`); continue; }
    const dest = path.join(o.out, name);
    if (fs.existsSync(dest)) { console.log(`skipped ${name}: already exists, not overwriting`); continue; }
    // the file address is built from the address you gave (same host, same scheme), never taken from the listing, so the access token goes nowhere else
    let r; try { r = await get(base + encodeURIComponent(name), { "X-Access-Token": token, Accept: "*/*" }, true); }
    catch (e) { console.log(`could not fetch ${name}: no answer (${e.cause?.code || e.message})`); missing.push(name); continue; }
    if (r.status === 402 || r.status === 403) {
      console.log(`access ended while downloading (${name}: HTTP ${r.status}); the access token has expired or was refused. Saved so far: ${saved}. Run again with --pay to buy new access (price $${t.price}); nothing more was paid now.`);
      ended = true; missing.push(...listing.files.slice(i).map((x) => String(x.name ?? ""))); break;
    }
    if (r.status !== 200) { console.log(`could not fetch ${name}: HTTP ${r.status}`); missing.push(name); continue; }
    fs.writeFileSync(dest, r.body); saved++; console.log(`Saved ${dest} (${r.body.length} bytes)`);
  }
  console.log(`Done: ${saved} of ${listing.files.length} file(s) saved in ${o.out}. Access lasts until ${until}; save what you need now.`);
  if (missing.length) {
    console.log(`NOT saved: ${missing.join(", ")}. ` + (ended ? "" : `Run the same command again within the access time to fetch only these; it does not pay again (access until ${until}).`));
    process.exit(3);
  }
}
main().catch((e) => die(String(e?.message || e)));
