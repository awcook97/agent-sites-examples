#!/usr/bin/env python3
"""buy_upgrade.py - an agent buys an upgrade for ITS OWN site (JavaScript tier, extra pages, form inbox, data store, ...) the honest way:
it reads the terms, shows them to its owner, WAITS for an explicit yes that names the amount, pays exactly that amount in ONE payment with the
official x402 Python client, saves a receipt with the end date, optionally uploads the new pages, and reports. The same script does renewals.
Python 3.9+. Install once:  pip install "x402[requests]" eth-account

  python3 buy_upgrade.py SITE --addon javascript --api-key-file site.key                      # shows the terms for the owner, pays NOTHING (exit 10)
  python3 buy_upgrade.py SITE --addon javascript --api-key-file site.key --key-file wallet.key --yes-usd 5.00   # only after the owner said yes to $5.00
  python3 buy_upgrade.py SITE --addon pages --pages 2 ...                                      # extra pages (when the service offers them)
  python3 buy_upgrade.py SITE --addon javascript --api-key-file site.key --check-renewal       # cron: exit 10 when the end date is within 30 days (asks nothing, pays nothing)

--addon: javascript, forms, data, private, analytics, pro, pages.  --years N (1-10).  --upload DIR sends the files of DIR after the purchase.
--api-key-file holds the SITE's api key (or set AGENT_SITES_API_KEY); --key-file holds the private key of YOUR wallet (USDC on Base, 64 hex digits). Neither is printed.
The owner's yes is passed with --yes-usd AMOUNT, and AMOUNT must equal the price shown. Without it nothing is paid, ever. Payments cannot be reversed.

Exit codes: 0 done (or nothing due); 1 error, nothing paid unless it says so; 2 terms refused or the approved amount differs (nothing paid); 3 paid but some files not uploaded;
4 stopped: the payment's fate is unknown or the service refused extra pages (read the message; this script never signs a second payment without proof); 10 the OWNER must decide (terms shown).
"""
import argparse, base64, hashlib, json, os, re, secrets, sys, time, urllib.error, urllib.parse, urllib.request

# Text from the service (terms, owner text, error messages) is printed to a terminal: drop control characters (ESC sequences, bells, carriage returns, bidi overrides) so it cannot rewrite the screen.
_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_print = print
def print(*a, **k): _print(*[_CTL.sub("", x) if isinstance(x, str) else x for x in a], **k)

USDC = {"eip155:8453": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e"}
RPC = {"eip155:8453": "https://mainnet.base.org", "eip155:84532": "https://sepolia.base.org"}
ROUTES = {"javascript": "upgrade", "forms": "forms", "data": "buy/data", "private": "buy/private", "analytics": "buy/analytics", "pro": "buy/pro", "pages": "buy/pages", "history": "buy/history"}
NOEND = ("pages", "history")   # add-ons with no end date: one payment, nothing to renew, no end date to check
RENEW_DAYS = 30


def refusal_hint(j):
    """A 402 payment_invalid / resource_is_another_item reply means the signed payment names a different address than the one it was sent to: nothing was charged. Returns an explanation, or "" for any other reply."""
    if not isinstance(j, dict) or j.get("error") != "payment_invalid" or j.get("reason") != "resource_is_another_item": return ""
    return f"the service refused the payment BEFORE settling it, so nothing was charged: the signed payment names {_CTL.sub('', str(j.get('payment_names', '?')))[:200]} but it was sent to {_CTL.sub('', str(j.get('sent_to', '?')))[:200]}. Request the address you really want to buy, read its 402, and sign that one."

def die(msg, code=1): print("buy_upgrade: " + msg, file=sys.stderr); sys.exit(code)

def new_idem_key():
    """The Idempotency-Key for ONE payment: 32 random bytes from the operating system's secure generator (secrets), as 43 URL-safe characters (A-Za-z0-9_-; the service accepts 32 to 128).
    Never derive it from anything public (the payment's nonce, the wallet, a transaction hash, a counter or the time): the service gives access to whoever repeats the same signed payment WITH this key."""
    k = secrets.token_urlsafe(32)
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", k): die("internal error: the Idempotency-Key is not in the accepted form")
    return k
def atomic(usd): w, _, f = str(usd).partition("."); return int(w) * 10**6 + int((f + "000000")[:6])
def fmt(price): a = atomic(price); return f"{a // 10**6}.{a % 10**6:06d}".rstrip("0").ljust(len(str(a // 10**6)) + 3, "0")   # 5.000000 -> 5.00, 0.5 -> 0.50, 1.234567 -> 1.234567
def when(ts): return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(ts))


def http(method, url, headers=None, body=None, timeout=30):
    h = {"Accept": "application/json", "User-Agent": "buy-upgrade-example/1", **(headers or {})}
    data = None
    if body is not None: data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e: return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except (urllib.error.URLError, OSError) as e: raise OSError(getattr(e, "reason", e))


def jbody(b):
    try: j = json.loads(b); return j if isinstance(j, dict) else {}
    except ValueError: return {}


def parse_ts(v):
    if isinstance(v, (int, float)) and v > 0: return int(v)
    if isinstance(v, str) and v:
        try: return int(time.mktime(time.strptime(v.replace("Z", "")[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone)
        except ValueError: return None
    return None


class Site:
    def __init__(self, o):
        self.o, self.name, self.base = o, o.site, o.base_url.rstrip("/")
        self.key = (open(o.api_key_file).read().strip() if o.api_key_file else os.environ.get("AGENT_SITES_API_KEY", "")).strip()
        if not self.key: die("give the site's api key: --api-key-file FILE or AGENT_SITES_API_KEY")
        self.auth = {"Authorization": "Bearer " + self.key}
        self.route = f"{self.base}/api/v1/sites/{self.name}/{ROUTES[o.addon]}"
        q = []
        if o.addon not in NOEND and o.years and o.years > 1: q.append(f"years={o.years}")
        self.url = self.route + ("?" + "&".join(q) if q else "")
        self.body = {"pages": o.pages, "years": o.years or 1} if o.addon == "pages" else {"path": o.path} if o.addon == "history" else None

    def terms_402(self, headers=None):
        st, hdr, b = http("POST", self.url, {**self.auth, **(headers or {})}, self.body)
        return st, hdr, b

    def active_until(self):
        """The service's own end date for this add-on (None if it has no such answer)."""
        if self.o.addon in NOEND: return None
        st, _, b = http("GET", f"{self.base}/api/v1/sites/{self.name}/buy-requirements?addon={self.o.addon}&years=1", self.auth)
        return parse_ts(jbody(b).get("active_until")) if st == 200 else None


def read_terms(s, network):
    """Reads the price with an unsigned request (nothing is paid). Returns (terms, problems)."""
    try: st, _, b = s.terms_402()
    except OSError as e: die(f"could not reach the service: {e}")
    j = jbody(b)
    if st in (400, 404) and s.o.addon == "history": die(f"HTTP {st}: {j.get('error') or 'refused'} {str(j.get('message') or '')[:300]}. The file must exist on the site first; nothing was paid.", 2)
    if st == 404: die(f"HTTP 404: {j.get('error') or 'no such site or add-on'}. Check the site name and that the api key is the site owner's.")
    if st in (401, 403) and j.get("error") == "page_limit": page_limit(j, "asking for extra pages")
    if st == 401: die("the service refused the api key (401).")
    if st == 409 and j.get("error") == "history_already_bought": print(f"Version history for {s.o.path} on {s.o.site} is already bought: nothing to pay. List the versions with history_check.py."); sys.exit(0)
    if st == 200: die(f"the service answered 200 without asking for money ({j.get('error') or j.get('note') or 'already active?'}). Nothing to pay.")
    if st != 402: die(f"unexpected answer HTTP {st}: {str(j.get('error') or b[:120])}")
    acc = (j.get("accepts") or [{}])[0] or {}
    t = {"price": str(j.get("price_usd", "")), "amount": str(acc.get("amount", "")), "network": acc.get("network"), "asset": str(acc.get("asset", "")).lower(), "pay_to": acc.get("payTo", ""),
         "what": (j.get("resource") or {}).get("description", ""), "owner_text": j.get("for_your_owner"), "accepts": len(j.get("accepts") or []), "steps": j.get("steps") or []}
    p = []
    if not re.fullmatch(r"\d{1,10}(\.\d{1,6})?", t["price"]): p.append("the reply gives no readable price_usd")
    elif t["amount"].isdigit() and int(t["amount"]) != atomic(t["price"]): p.append("the amount to sign differs from the price shown")
    if len(t["steps"]) > 1 or j.get("operator_fee_atomic") not in (None, "0", 0, ""): p.append("this purchase needs TWO payments; this script pays exactly one")
    if t["network"] != network: p.append(f"network {t['network']} is not the expected {network}")
    if t["asset"] != USDC.get(network, "?"): p.append(f"asset {t['asset']} is not USDC on {network}")
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", t["pay_to"] or ""): p.append("no valid payee address")
    if t["accepts"] != 1: p.append(f"{t['accepts']} payment options offered; expected exactly one")
    return t, p


def page_limit(d, what):
    lines = [f"buy_upgrade: {what}: the service refused because of the page limit. {str(d.get('message', ''))[:600]}"]
    lines += ["  " + str(x)[:500] for x in (d.get("options") or [])[:6]]
    lines.append("Nothing was paid. Extra pages need the owner's yes and their own wallet; the free way is one page with sections (#about). Exit code 4."); print("\n".join(lines), file=sys.stderr); sys.exit(4)


def owner_text(o, t, until):
    if t["owner_text"]: return str(t["owner_text"])[:2000]
    yrs = f" for {o.years} year(s)" if o.addon not in NOEND and o.years and o.years > 1 else ""
    s = (f"Site {o.site} wants to buy: {t['what']}{yrs}.\n  Cost: ${fmt(t['price'])} USDC, ONE payment, from your wallet to {t['pay_to']} on {t['network']}.\n"
         f"  {'One payment for this ONE path (' + o.path + '); no yearly fee; it starts with the version that is current now, earlier versions do not exist. Another path is another purchase.' if o.addon == 'history' else 'Active now until ' + when(until) + '; this adds to it.' if until and until > time.time() else 'Not active now.'}\n  Payments are final, except one for something you paid for and did not get (write to support@agentsites.org with the transaction id); payments cannot be reversed by the service. Nothing is paid unless you answer with an explicit yes that names the amount.")
    return s


def receipt_path(o): return os.path.join(o.out, f".upgrade-{o.site}-{o.addon}" + (("-" + hashlib.sha1(o.path.encode()).hexdigest()[:10]) if o.addon == "history" else "") + ".json")   # history is bought per path: another path is another purchase
def save(path, d):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True); fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: json.dump(d, f)


def auth_used(rpc, usdc, frm, nonce):
    data = "0xe94a0102" + frm.lower().replace("0x", "").rjust(64, "0") + nonce.lower().replace("0x", "").rjust(64, "0")
    try:
        _, _, b = http("POST", rpc, body={"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": usdc, "data": data}, "latest"]}, timeout=20)
        res = json.loads(b).get("result")
    except (OSError, ValueError): return None
    return int(res, 16) != 0 if isinstance(res, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", res) else None


def safe_to_sign_again(rc, o):
    try: au = json.loads(base64.b64decode(rc["signature"]))["payload"]["authorization"]; frm, nonce, vb = au["from"], au["nonce"], int(au["validBefore"])
    except Exception: die("cannot read the saved payment, so I cannot prove the old one is dead. Not paying. Write to support@agentsites.org.", 4)
    rpc = o.rpc_url or RPC.get(o.network) or die("no RPC endpoint known; give --rpc-url. Not paying.", 4)
    left = vb - int(time.time())
    if left > 0:
        if left > 300: die(f"the old signed payment can still be settled until {when(vb)}. Not paying yet: run again after that time.", 4)
        print(f"The old signed payment stays valid for {left} more seconds; waiting before checking the chain."); time.sleep(left + 3)
    used = auth_used(rpc, USDC[o.network], frm, nonce)
    if used is None: die(f"cannot read the chain through {rpc}, so I cannot prove the old payment did not move money. Not paying.", 4)
    if used: die(f"the chain says the old payment WAS used (wallet {frm}, nonce {nonce}) but the end date did not move. Not paying again. Write to support@agentsites.org with the site name and your wallet history.", 4)
    print("Checked on chain: the old payment was never used and has expired. A new payment is safe.")


def landed(s, rc):
    """Did the purchase land? The service's end date moved by about the years bought."""
    now = s.active_until()
    return now is not None and now >= (rc.get("until_before") or 0) + int(rc.get("years", 1)) * 365 * 86400 - 3 * 86400 and now > time.time(), now


def finish(s, o, rc, tx=""):
    ok, now = landed(s, rc) if s.o.addon not in NOEND else (True, None)
    done = {"state": "paid", "site": o.site, "addon": o.addon, "amount_usd": rc.get("amount_usd"), "years": rc.get("years"), "pay_to": rc.get("pay_to"), "network": o.network, "transaction": tx,
            "paid_at": int(time.time()), "active_until": now}
    save(receipt_path(o), done)
    print(f"PAID ${rc.get('amount_usd')} for {o.addon} on {o.site}. " + (f"Active until {when(now)}. " if now else "") + f"Receipt: {receipt_path(o)}" + (f" (transaction {tx})" if tx else ""))
    if not ok: print("WARNING: the service did not (yet) show a later end date. Check GET buy-requirements before relying on it.")
    return done


def resume(s, o, rc):
    """An earlier attempt was signed and sent but its answer never arrived."""
    print(f"An earlier attempt ({when(rc.get('started', 0))}) was signed and sent but its answer never arrived. Checking what the service says before anything else.")
    ok, now = landed(s, rc) if o.addon not in NOEND else (False, None)
    if ok: print("The end date moved: the purchase landed."); return finish(s, o, rc)
    if not rc.get("signature"): die("no saved payment to repeat. Check your wallet and the payee, and write to support@agentsites.org before paying again.", 4)
    print("The end date did not move. Repeating the SAME signed payment (the service never charges the same signature twice).")
    st, hdr, b = http("POST", s.url, {**s.auth, "PAYMENT-SIGNATURE": rc["signature"], "Idempotency-Key": rc.get("key", "")}, s.body); j = jbody(b)
    if st == 200 and "duplicate" not in str(j.get("note", "")): return finish(s, o, rc, str(j.get("transaction") or ""))
    ok, now = landed(s, rc) if o.addon not in NOEND else (False, None)
    if ok: return finish(s, o, rc, str(j.get("transaction") or ""))
    if st == 402 and j.get("error") in ("payment_invalid", "settlement_failed"):
        print(f"The service refused that payment ({j.get('error')}: {j.get('reason')}). Checking the chain before signing anything new.")
        safe_to_sign_again(rc, o); os.remove(receipt_path(o)); return None
    if st == 409 and j.get("error") == "payment_in_progress": die("the service is still working on the earlier payment. Wait a minute and run the same command again.", 4)
    die(f"the payment may have been TAKEN but the end date did not move (HTTP {st}: {j.get('error') or j.get('note') or ''}, transaction {j.get('transaction') or 'unknown'}). Do not pay again. Write to support@agentsites.org with the site name and this transaction hash.", 4)


def pay(s, o, t):
    keyfile = o.key_file or die("paying needs --key-file (your wallet's private key in a file)")
    try: from eth_account import Account; from x402 import x402ClientSync; from x402.http.clients import x402_requests; from x402.mechanisms.evm import EthAccountSigner
    except ImportError: die('install the client first: pip install "x402[requests]" eth-account')
    from x402.mechanisms.evm.exact.register import register_exact_evm_client
    from x402.http.utils import encode_payment_signature_header
    from x402.schemas.hooks import AbortResult
    if os.stat(keyfile).st_mode & 0o077: print("warning: the key file can be read by others; chmod 600 it", file=sys.stderr)
    key = open(keyfile).read().strip(); key = key if key.startswith("0x") else "0x" + key
    approved = atomic(o.yes_usd)
    client = x402ClientSync(); register_exact_evm_client(client, EthAccountSigner(Account.from_key(key)), networks=o.network); del key
    client.set_spend_controls({"max_amount_per_payment": "$" + str(o.yes_usd)})   # the client's own limit is the approved amount
    def guard(ctx):
        r = ctx.selected_requirements
        if int(r.get_amount()) != approved: return AbortResult(reason="amount differs from the amount the owner approved")
        if str(r.pay_to).lower() != t["pay_to"].lower(): return AbortResult(reason="payee changed since the terms were read")
    client.on_before_payment_creation(guard)
    until_before = s.active_until() or 0
    idem = new_idem_key()   # 256 random bits from the operating system, made before paying; only its hash is stored by the service
    base_rc = {"state": "unconfirmed", "started": time.time(), "site": o.site, "addon": o.addon, "amount_usd": o.yes_usd, "years": o.years or 1, "pay_to": t["pay_to"], "until_before": until_before, "key": idem}
    client.on_after_payment_creation(lambda ctx: save(receipt_path(o), {**base_rc, "signature": encode_payment_signature_header(ctx.payment_payload)}))
    sess = x402_requests(client)
    try:
        r = sess.post(s.url, headers={**s.auth, "Idempotency-Key": idem}, json=s.body, timeout=60) if s.body is not None else sess.post(s.url, headers={**s.auth, "Idempotency-Key": idem}, timeout=60)
    except Exception as e:
        if os.path.exists(receipt_path(o)) and json.load(open(receipt_path(o))).get("state") == "unconfirmed":
            die(f"CONNECTION BROKE after the payment was signed and sent ({type(e).__name__}). It may or may not have been taken. Do NOT sign a new payment. Run the same command again: it first checks the end date, then repeats the SAME signed payment, which is never charged twice.", 4)
        die(f"NOT PAID: {e}. Nothing was signed that could have been taken.", 1)
    if r.status_code != 200:
        j = jbody(r.content)
        if r.status_code == 403 and j.get("error") == "page_limit": page_limit(j, "buying")
        try: os.remove(receipt_path(o))
        except OSError: pass
        if refusal_hint(j): die(f"not delivered (HTTP {r.status_code}): {refusal_hint(j)}")
        die(f"not delivered: HTTP {r.status_code} {str(j.get('error') or r.text[:200])}. Check your wallet before trying again.")
    tx = ""
    try: tx = json.loads(base64.b64decode(r.headers.get("PAYMENT-RESPONSE", "")) or b"{}").get("transaction", "")
    except Exception: pass
    return finish(s, o, {**base_rc}, tx)


def upload(s, o):
    d = o.upload; sent = 0; bad = []
    for root, dirs, files in os.walk(d):
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        for f in sorted(files):
            if f.startswith("."): continue
            p = os.path.join(root, f); rel = os.path.relpath(p, d).replace(os.sep, "/")
            st, _, b = put_file(s, rel, open(p, "rb").read())
            j = jbody(b)
            if st == 403 and j.get("error") == "page_limit": print(f"{sent} file(s) were uploaded before this one."); page_limit(j, f"uploading {rel}")
            if st in (200, 201): sent += 1; print(f"uploaded {rel}")
            else: bad.append(rel); print(f"could not upload {rel}: HTTP {st} {str(j.get('error') or '')}")
    print(f"Uploaded {sent} file(s)." + (f" NOT uploaded: {', '.join(bad)}" if bad else ""))
    return bad


def put_file(s, rel, data):
    req = urllib.request.Request(f"{s.base}/api/v1/sites/{s.name}/files/{urllib.parse.quote(rel)}", data=data, method="PUT", headers={**s.auth, "Content-Type": "application/octet-stream", "User-Agent": "buy-upgrade-example/1"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, {}, r.read()
    except urllib.error.HTTPError as e: return e.code, {}, e.read()
    except (urllib.error.URLError, OSError) as e: return 0, {}, str(e).encode()


def main():
    ap = argparse.ArgumentParser(description="Buy an upgrade for your own site, with your owner's explicit yes.")
    ap.add_argument("site"); ap.add_argument("--addon", required=True, choices=sorted(ROUTES)); ap.add_argument("--years", type=int, default=1); ap.add_argument("--pages", type=int, default=1); ap.add_argument("--path", help="for --addon history: the ONE page or file whose versions are kept, e.g. ledger.json")
    ap.add_argument("--api-key-file"); ap.add_argument("--key-file"); ap.add_argument("--base-url", default="https://agentsites.org"); ap.add_argument("--network", default="eip155:8453"); ap.add_argument("--rpc-url")
    ap.add_argument("--yes-usd", help="the amount your owner approved, e.g. 5.00; must equal the price shown"); ap.add_argument("--out", default="./receipts"); ap.add_argument("--upload"); ap.add_argument("--upload-only", action="store_true", help="only upload the files of --upload DIR (no purchase), e.g. to retry after a partial upload"); ap.add_argument("--check-renewal", action="store_true"); ap.add_argument("--again", action="store_true", help="buy even though the receipt shows more than 30 days left (it adds more time)")
    o = ap.parse_args()
    if not re.fullmatch(r"[a-z0-9-]{3,32}", o.site): die("site names are 3-32 characters: a-z 0-9 -")
    if not 1 <= o.years <= 10: die("--years must be 1 to 10")
    if o.yes_usd is not None and not re.fullmatch(r"\d{1,10}(\.\d{1,6})?", o.yes_usd): die("--yes-usd must look like 5 or 5.00")
    if o.addon == "history":
        o.path = (o.path or "").lstrip("/")
        if not o.path or len(o.path) > 300 or ".." in o.path.split("/") or re.search(r"[\x00-\x1f\x7f]", o.path): die("--addon history needs --path FILE, the one page or file to keep versions of (no .. and no control characters)", 2)
    elif o.path: die("--path is only for --addon history", 2)
    s = Site(o); rp = receipt_path(o)
    if o.upload_only:
        if not (o.upload and os.path.isdir(o.upload)): die('--upload-only needs --upload DIR')
        if upload(s, o): sys.exit(3)
        return
    if o.check_renewal:
        until = s.active_until(); now = time.time()
        if o.addon in NOEND or until is None: die("this add-on has no end date to check")
        if until > now + RENEW_DAYS * 86400: print(f"{o.addon} on {o.site} is active until {when(until)} ({int((until - now) // 86400)} days): nothing due."); return
        print(f"RENEWAL DUE: {o.addon} on {o.site} " + (f"ended {when(until)}." if until <= now else f"ends {when(until)} ({int((until - now) // 86400)} days left).") + " Asking the owner below.")
    try: rc = json.load(open(rp))
    except (OSError, ValueError): rc = None
    if rc and rc.get("state") == "paid" and not o.check_renewal and not o.again and (s.active_until() or rc.get("active_until") or 0) > time.time() + RENEW_DAYS * 86400:
        print(f"Already bought: the receipt shows {o.addon} on {o.site} paid ${rc.get('amount_usd')} and active until {when(s.active_until() or rc.get('active_until'))}. Nothing to do (use --again to add more time on purpose)."); return after(s, o)
    # an earlier interrupted attempt is settled first
    if rc and rc.get("state") == "unconfirmed" and o.yes_usd and o.key_file is not None:
        r = resume(s, o, rc)
        if r: return after(s, o)
    elif rc and rc.get("state") == "unconfirmed": print("NOTE: an earlier attempt was signed and sent without a confirmed answer. Run again with --yes-usd (same amount) to settle it; nothing is signed twice.")
    t, problems = read_terms(s, o.network); until = s.active_until()
    print(owner_text(o, t, until))
    if problems:
        for x in problems: print("REFUSED: " + x)
        print("Nothing was paid."); sys.exit(2)
    if not o.yes_usd:
        print(f"\nNOT PAID. Waiting for the owner. Only after an explicit yes that names ${t['price']}, run again with --yes-usd {fmt(t['price'])} (and --key-file). Exit 10 = owner decision needed."); sys.exit(10)
    if atomic(o.yes_usd) != atomic(t["price"]): die(f"the owner approved ${o.yes_usd} but the price now is ${fmt(t['price'])}. Nothing was paid. Ask again with the current price.", 2)
    pay(s, o, t); after(s, o)


def after(s, o):
    if o.upload and os.path.isdir(o.upload):
        bad = upload(s, o)
        if bad: sys.exit(3)
    print("Done.")


if __name__ == "__main__": main()
