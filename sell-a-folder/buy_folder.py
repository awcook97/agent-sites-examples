#!/usr/bin/env python3
"""buy_folder.py - read the price of a paid Agent Sites address, check it against YOUR limit, and (only with --pay) buy it with an
unmodified x402 client (the official Python package) and save what you get. Python 3.9+.

  python3 buy_folder.py https://NAME.agentsites.org/pack/                     # shows the terms, pays nothing
  python3 buy_folder.py https://NAME.agentsites.org/pack/ --key-file wallet.key --out ./got --pay

Install the client once:  pip install "x402[requests]" eth-account
--key-file is a file holding the private key (64 hex digits) of YOUR wallet with USDC on Base; it is never printed or sent anywhere
except as a signature. Use a wallet that holds only what you are willing to spend. Payments cannot be reversed.

Before it signs anything it checks, from the 402 reply alone (no payment): ONE payment only (a seller that needs two payments is
refused, because most unmodified clients stop after the first and the money is gone), price <= --max-usd if you set one (default: no limit), the network is the one you
expect (--network, default Base mainnet eip155:8453; Base Sepolia is eip155:84532), the asset is USDC on that network, and the amount
the client will sign equals the price shown. The same limit is enforced a second time inside the client, right before it signs, and
the payee address must be the one shown in the first reply.

Exit codes: 0 done; 1 error (nothing paid unless it says so); 2 terms refused (nothing paid); 3 paid, but some files were not saved (run it again: it
fetches only the missing ones and does not pay again while the access lasts); 4 a payment was sent but the answer did not arrive (run the same command
again: it repeats the SAME signed payment with the SAME secret Idempotency-Key it saved before paying, which returns the access without a second charge; it never signs a second payment for that attempt).
"""
import argparse, base64, json, os, re, secrets, sys, time, urllib.error, urllib.parse, urllib.request

# Text from the service (terms, owner text, error messages) is printed to a terminal: drop control characters (ESC sequences, bells, carriage returns, bidi overrides) so it cannot rewrite the screen.
_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_print = print
def print(*a, **k): _print(*[_CTL.sub("", x) if isinstance(x, str) else x for x in a], **k)

USDC = {"eip155:8453": "0x833589fcd6edb6e08f4c7c32d4f71b54bda02913", "eip155:84532": "0x036cbd53842c5426634e7929541ec2318f3dcf7e"}
GUIDE = "https://agenticweb.forum/guides/pay-your-first-x402-request-from-a-script"
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-][A-Za-z0-9._ -]{0,150}$")


def refusal_hint(j):
    """A 402 payment_invalid / resource_is_another_item reply means the signed payment names a different address than the one it was sent to: nothing was charged. Returns an explanation, or "" for any other reply."""
    if not isinstance(j, dict) or j.get("error") != "payment_invalid" or j.get("reason") != "resource_is_another_item": return ""
    return f"the service refused the payment BEFORE settling it, so nothing was charged: the signed payment names {_CTL.sub('', str(j.get('payment_names', '?')))[:200]} but it was sent to {_CTL.sub('', str(j.get('sent_to', '?')))[:200]}. Request the address you really want to buy, read its 402, and sign that one."

def die(msg, code=1): print("buy_folder: " + msg, file=sys.stderr); sys.exit(code)

def new_idem_key():
    """The Idempotency-Key for ONE payment: 32 random bytes from the operating system's secure generator (secrets), as 43 URL-safe characters (A-Za-z0-9_-; the service accepts 32 to 128).
    Never derive it from anything public (the payment's nonce, the wallet, a transaction hash, a counter or the time): the service gives access to whoever repeats the same signed payment WITH this key."""
    k = secrets.token_urlsafe(32)
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", k): die("internal error: the Idempotency-Key is not in the accepted form")
    return k


def get(url, headers=None, soft=False):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "buy-folder-example/1", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e: return e.code, dict(e.headers), e.read()
    except (urllib.error.URLError, OSError) as e:
        if soft: raise OSError(getattr(e, "reason", e))
        die(f"could not reach {url}: {getattr(e, 'reason', e)}")


def atomic(usd):
    whole, _, frac = usd.partition("."); return int(whole) * 10**6 + int((frac + "000000")[:6])


def read_terms(url, max_usd, network):
    """Returns (terms dict, problems list). Pays nothing."""
    status, hdr, body = get(url)
    if re.search(rb"One moment, please", body): die("the host's bot check page answered instead of the site; try again in a few minutes")
    if status == 200: die("this address is not behind a price (HTTP 200): nothing to buy")
    if status == 403 and b"folder_purchase_only" in body:
        folder = url.rsplit("/", 1)[0] + "/"
        die(f"this is one file inside a priced folder, and the seller sells the whole folder only. Nothing was paid. Use the folder address: {folder}", 2)
    if status == 404: die("HTTP 404: no such address, or the seller has not priced it. Ask for an exact file address.")
    if status != 402: die(f"unexpected answer HTTP {status}")
    try: d = json.loads(body)
    except ValueError: die("the 402 reply is not JSON")
    acc = (d.get("accepts") or [{}])[0]
    t = {"price_usd": str(d.get("price_usd", "")), "amount": str(acc.get("amount", "")), "network": acc.get("network"), "asset": str(acc.get("asset", "")).lower(),
         "pay_to": acc.get("payTo", ""), "steps": d.get("steps") or [], "what": (d.get("for_sale") or {}).get("what") or (d.get("resource") or {}).get("description", ""),
         "hours": (d.get("for_sale") or {}).get("hours"), "operator_fee_atomic": str(d.get("operator_fee_atomic", "0")), "accepts": len(d.get("accepts") or [])}
    p = []
    if not re.fullmatch(r"\d{1,10}(\.\d{1,6})?", t["price_usd"]): p.append("the reply gives no readable price_usd")
    else:
        if t["operator_fee_atomic"] not in ("0", "") or len(t["steps"]) > 1 or str(d.get("step", 1)) != "1" or (t["amount"].isdigit() and t["price_usd"] and int(t["amount"]) != atomic(t["price_usd"])):
            p.append("this purchase needs TWO payments (a fee step first). Unmodified x402 clients pay the first and then stop, with no page: not paying")
        if max_usd and atomic(t["price_usd"]) > atomic(max_usd): p.append(f"price ${t['price_usd']} is above your limit ${max_usd}")
    if t["network"] != network: p.append(f"network {t['network']} is not the expected {network}")
    if t["asset"] != USDC.get(network, "?"): p.append(f"asset {t['asset']} is not USDC on {network}")
    if not re.fullmatch(r"0x[0-9a-fA-F]{40}", t["pay_to"] or ""): p.append("no valid payee address")
    if t["accepts"] != 1: p.append(f"{t['accepts']} payment options offered; expected exactly one")
    return t, p


def main():
    ap = argparse.ArgumentParser(description="Show the terms of a paid address; with --pay, buy it with the official x402 client and save the files.")
    ap.add_argument("url"); ap.add_argument("--max-usd", default=None, help="optional: refuse any price above this many USD (default: no limit; it still pays only the price shown)")
    ap.add_argument("--keep-client-limit", action="store_true", help="leave the x402 package's own limit (it refuses any single payment above 1 USD) switched on"); ap.add_argument("--rpc-url", help="public JSON-RPC endpoint used to check an interrupted payment on chain (default: Base mainnet https://mainnet.base.org, Base Sepolia https://sepolia.base.org)"); ap.add_argument("--network", default="eip155:8453"); ap.add_argument("--key-file"); ap.add_argument("--out", default="./purchased"); ap.add_argument("--pay", action="store_true")
    o = ap.parse_args()
    if o.max_usd is not None and not re.fullmatch(r"\d{1,10}(\.\d{1,6})?", o.max_usd): die("--max-usd must look like 5 or 5.00")
    u = urllib.parse.urlparse(o.url)
    if u.scheme not in ("https", "http") or not u.hostname: die("give the full address, starting with https://")
    t, problems = read_terms(o.url, o.max_usd, o.network)
    print(f"For sale: {t['what']}\nPrice: ${t['price_usd']} USDC ({'one payment' if len(t['steps']) <= 1 else 'in ' + str(len(t['steps'])) + ' payments, the first of them is shown here'}) on {t['network']}, first payee {t['pay_to']}; access for {t['hours']} hours; your limit: {'$' + o.max_usd if o.max_usd else 'none (you pay exactly the price shown, to the payee shown)'}")
    if problems:
        for x in problems: print("REFUSED: " + x)
        print(f"Nothing was paid. How x402 payments work: {GUIDE}"); sys.exit(2)
    print("Terms accepted. Nothing has been paid." + ("" if o.pay else " Add --key-file FILE and --pay to buy."))
    if not o.pay: return
    os.makedirs(o.out, exist_ok=True)
    receipt = os.path.join(o.out, ".receipt-" + re.sub(r"[^A-Za-z0-9]+", "_", u.netloc + u.path) + ".json")
    token, body = reuse_receipt(receipt, o.url, t, o)
    if body is None: token, body = pay(o, t, u, receipt)
    try: listing = json.loads(body)
    except ValueError: listing = None
    if not (isinstance(listing, dict) and isinstance(listing.get("files"), list)):
        name = os.path.basename(u.path) or "index.html"; dest = os.path.join(o.out, name)
        if os.path.exists(dest): die(f"{dest} already exists; not overwriting")
        open(dest, "wb").write(body); print(f"Saved {dest} ({len(body)} bytes)"); return
    saved = 0; missing = []; ended = False; base = o.url if o.url.endswith("/") else o.url + "/"
    until = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(json.load(open(receipt)).get("expires", 0) + 60)) if os.path.exists(receipt) else "?"
    for f in listing["files"]:
        name = str(f.get("name", ""))
        if not SAFE_NAME.match(name) or ".." in name: print(f"skipped an unsafe entry: {name!r}"); continue
        dest = os.path.join(o.out, name)
        if os.path.exists(dest): print(f"skipped {name}: already exists, not overwriting"); continue
        # the file address is built from the address you gave (same host, same scheme), never taken from the listing, so the access token goes nowhere else
        try: st, _, data = get(base + urllib.parse.quote(name), {"X-Access-Token": token, "Accept": "*/*"}, soft=True)
        except OSError as e: print(f"could not fetch {name}: no answer ({e})"); missing.append(name); continue
        if st in (402, 403): print(f"access ended while downloading ({name}: HTTP {st}); the access token has expired or was refused. Saved so far: {saved}. Run again with --pay to buy new access (price ${t['price_usd']}); nothing more was paid now."); ended = True; missing.append(name); break
        if st != 200: print(f"could not fetch {name}: HTTP {st}"); missing.append(name); continue
        open(dest, "wb").write(data); saved += 1; print(f"Saved {dest} ({len(data)} bytes)")
    if ended: missing += [str(x.get("name", "")) for x in listing["files"][listing["files"].index(f) + 1:]]
    print(f"Done: {saved} of {len(listing['files'])} file(s) saved in {o.out}. Access lasts until {until}; save what you need now.")
    if missing:
        print(f"NOT saved: {', '.join(missing)}. " + ("" if ended else f"Run the same command again within the access time to fetch only these; it does not pay again (access until {until})."))
        sys.exit(3)


RPC = {"eip155:8453": "https://mainnet.base.org", "eip155:84532": "https://sepolia.base.org"}


def auth_used(rpc, usdc, frm, nonce):
    """True if the token contract says this signed authorisation was already used (money moved), False if not, None if it cannot be read.
    eth_call authorizationState(address,bytes32) = 0xe94a0102."""
    data = "0xe94a0102" + frm.lower().replace("0x", "").rjust(64, "0") + nonce.lower().replace("0x", "").rjust(64, "0")
    req = urllib.request.Request(rpc, data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": usdc, "data": data}, "latest"]}).encode(), headers={"Content-Type": "application/json", "User-Agent": "buy-folder-example/1"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: j = json.loads(r.read())
    except (OSError, ValueError): return None
    res = j.get("result") if isinstance(j, dict) else None
    if not (isinstance(res, str) and re.fullmatch(r"0x[0-9a-fA-F]{64}", res)): return None
    return int(res, 16) != 0


def safe_to_sign_again(rc, t, o, url):
    """Called only when the service says the old payment was refused. Before a NEW payment is signed the old one must be proven dead: its authorisation unused on chain AND past its validBefore,
    so nobody can still settle it later. Cannot be read -> stop (exit 4), never pay."""
    try:
        au = json.loads(base64.b64decode(rc["signature"]))["payload"]["authorization"]; frm, nonce, vb = au["from"], au["nonce"], int(au["validBefore"])
    except Exception: die("cannot read the saved payment, so I cannot prove the old one is dead. Not paying. Write to support@agentsites.org.", 4)
    rpc = o.rpc_url or RPC.get(o.network) or die(f"no RPC endpoint known for {o.network}; give one with --rpc-url. Not paying.", 4)
    left = vb - int(time.time())
    if left > 0:
        if left > 300: die(f"the old signed payment can still be settled by someone until {time.strftime('%H:%M:%S UTC', time.gmtime(vb))}. Not paying yet: run again after that time.", 4)
        print(f"The old signed payment stays valid for {left} more seconds; waiting for it to expire before checking the chain."); time.sleep(left + 3)
    used = auth_used(rpc, USDC[o.network], frm, nonce)
    if used is None: die(f"cannot read the chain through {rpc} (authorizationState), so I cannot prove the old payment did not move money. Not paying; try again or give another --rpc-url.", 4)
    if used: die(f"the chain says the old payment WAS used (authorization nonce {nonce} of wallet {frm}): money moved but the service did not hand the access back. Not paying again. Write to support@agentsites.org with the address {url}, the payee {rc.get('pay_to')} and your wallet's transaction history.", 4)
    print("Checked on chain: the old payment was never used and has expired. A new payment is safe.")


def resume(receipt, rc, url, t, o):
    """The last attempt was signed and sent but its answer never arrived. NEVER sign again here: send the very same signed payment with the very same secret
    Idempotency-Key. A payment that went through gives back its access without a second charge; one that never arrived is simply the payment."""
    when = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(rc.get("started", 0)))
    if not (rc.get("signature") and rc.get("key")): die(f"an earlier attempt ({when}) was sent but this note has no saved payment to repeat. Check the payee {rc.get('pay_to')} for a USDC transfer of ${rc.get('price_usd')} and write to support@agentsites.org with the transaction hash before paying again.", 4)
    print(f"An earlier attempt (started {when}) was signed and sent but its answer never arrived. Repeating the SAME signed payment with the same Idempotency-Key (no new signature): if it went through you get the access back, nothing more is charged.")
    st, hdr, body = get(url, {"PAYMENT-SIGNATURE": rc["signature"], "Idempotency-Key": rc["key"]})
    tok = {k.lower(): v for k, v in hdr.items()}.get("x-access-token", "")
    try: j = json.loads(body)
    except ValueError: j = {}
    if st == 200 and tok:
        print("Access returned for the earlier payment; nothing charged twice.")
        fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: json.dump({"token": tok, "expires": time.time() + int(t["hours"] or 24) * 3600 - 60}, f)
        return tok, body
    if st == 402 and j.get("error") in ("payment_invalid", "settlement_failed"):
        print(f"The service says that payment was refused ({j.get('error')}: {j.get('reason')}). Checking the chain before signing anything new.")
        safe_to_sign_again(rc, t, o, url)
        os.remove(receipt); return None
    if st == 409 and j.get("error") == "payment_in_progress": die("the service is still working on the earlier payment. Wait a minute and run the same command again.", 4)
    tx = j.get("transaction") or "unknown"
    die(f"the payment may have been TAKEN but the service did not give the access back (HTTP {st}: {j.get('error') or j.get('note') or ''}, transaction {tx}). Do not pay again. Write to support@agentsites.org with this transaction hash and the address {url}.", 4)


def reuse_receipt(receipt, url, t, o):
    """Already bought and still valid? The receipt (next to the files, mode 600) holds the access token: use it instead of paying a second time."""
    try: rc = json.load(open(receipt))
    except (OSError, ValueError): return "", None
    if rc.get("state") == "unconfirmed":
        got = resume(receipt, rc, url, t, o)
        if got: return got
    if rc.get("token"):
        if rc.get("expires", 0) > time.time():
            st, _, body = get(url, {"X-Access-Token": rc["token"]})
            if st == 200: print("You already bought this and the access is still valid: not paying again."); return rc["token"], body
            print(f"The saved access token was refused (HTTP {st}), although it should last until {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(rc['expires'] + 60))}. Buying again.")
        else: print(f"Your earlier access expired at {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(rc['expires'] + 60))}. Buying new access: ${t['price_usd']}.")
    return "", None


def pay(o, t, u, receipt):
    keyfile = o.key_file or die("--pay needs --key-file (your wallet's private key in a file)")
    try: from eth_account import Account; from x402 import x402ClientSync; from x402.http.clients import x402_requests; from x402.mechanisms.evm import EthAccountSigner
    except ImportError: die('install the client first: pip install "x402[requests]" eth-account')
    from x402.mechanisms.evm.exact.register import register_exact_evm_client
    from x402.schemas.hooks import AbortResult
    from x402.client_base import max_amount
    if os.stat(keyfile).st_mode & 0o077: print("warning: the key file can be read by others; chmod 600 it", file=sys.stderr)
    key = open(keyfile).read().strip(); key = key if key.startswith("0x") else "0x" + key
    limit = atomic(o.max_usd) if o.max_usd else None
    client = x402ClientSync(); register_exact_evm_client(client, EthAccountSigner(Account.from_key(key)), networks=o.network, policies=[max_amount(limit)] if limit else [])
    # The official client refuses single payments above 1 USD by default. This script has its own checks (the price and the payee shown, and --max-usd if you set one), so the client's default limit is switched off, or set to --max-usd.
    if not o.keep_client_limit: client.set_spend_controls({"max_amount_per_payment": "$" + str(o.max_usd)} if o.max_usd else False)
    del key

    def guard(ctx):   # runs right before the client signs: second, independent check of the same limits
        r = ctx.selected_requirements
        if (limit is not None and int(r.get_amount()) > limit) or int(r.get_amount()) != atomic(t["price_usd"]): return AbortResult(reason="amount differs from the price shown or exceeds the limit")
        if str(r.pay_to).lower() != t["pay_to"].lower(): return AbortResult(reason="payee changed since the terms were read")
    client.on_before_payment_creation(guard)
    def write_receipt(d):
        fd = os.open(receipt, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: json.dump(d, f)
    idem = new_idem_key()   # 256 random bits from the operating system, made before paying; only its hash is stored by the service
    from x402.http.utils import encode_payment_signature_header
    def before_sent(ctx):   # written just before the signed payment can leave this machine: the signed payment itself and the secret key, so a repeat can never sign again
        write_receipt({"state": "unconfirmed", "started": time.time(), "price_usd": t["price_usd"], "pay_to": t["pay_to"], "key": idem, "signature": encode_payment_signature_header(ctx.payment_payload)})
    client.on_after_payment_creation(before_sent)
    try: r = x402_requests(client).get(o.url, headers={"Accept": "application/json", "Idempotency-Key": idem}, timeout=60)
    except Exception as e:
        if "spend_controls" in str(e) or type(e.__cause__).__name__ == "NoMatchingRequirementsError":   # the client's own limit refuses BEFORE it signs; its error carries no price, so say it from the terms we already read
            price = t["price_usd"]
            die(f"NOT PAID. The x402 client's own per-payment limit stopped this purchase before anything was signed: {t['what']} costs ${price} USDC and the client's limit is lower (it refuses single payments above $1 by default). Nothing was paid. To allow it, run again without --keep-client-limit, or set in your own code: client.set_spend_controls({{\"max_amount_per_payment\": \"${price}\"}}) (or client.set_spend_controls(False) to switch the limit off).")
        if os.path.exists(receipt) and json.load(open(receipt)).get("state") == "unconfirmed":
            die(f"CONNECTION BROKE after the payment was signed and sent ({type(e).__name__}). The payment may or may not have been taken, and no access token came back. Do NOT sign a new payment. Run the same command again: it repeats the SAME signed payment with the same secret key (saved next to the files), which returns the access if the payment went through and costs nothing extra. If that does not work, write to support@agentsites.org with the payee {t['pay_to']}, ${t['price_usd']} and the time.", 4)
        raise
    token = r.headers.get("X-Access-Token", "")
    if r.status_code != 200 or not token:
        if r.status_code == 200:   # paid (or a repeated signature was recognised) but no token: same unknown state
            die("the service answered 200 but sent no access token. Run the same command again (it repeats the same signed payment with the same key); if that does not deliver either, write to support@agentsites.org.", 4)
        try: os.remove(receipt)   # a refusal (verify failed, wrong network...): the service says nothing was taken
        except OSError: pass
        try: jj = r.json()
        except ValueError: jj = {}
        hint = refusal_hint(jj)
        if hint: die(f"not delivered (HTTP {r.status_code}): {hint}")
        die(f"not delivered: HTTP {r.status_code}. Check your wallet before trying again: {r.text[:200]}")
    print("Paid and received the answer (HTTP 200).")
    write_receipt({"token": token, "expires": time.time() + int(t["hours"] or 24) * 3600 - 60})
    return token, r.content


if __name__ == "__main__":
    main()
