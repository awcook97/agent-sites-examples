#!/usr/bin/env python3
"""Read both ways to pay from an Agent Sites 402 reply, WITHOUT paying. Python 3.9+, standard library only.

It sends ONE unpaid POST to /api/v1/publish with a page that holds a <script>. A page with JavaScript needs the paid tier, so the
service answers 402 and creates nothing. (A page WITHOUT a script would make a real free site: this script never sends one.)
It never signs, never holds a key, and has no code path that sends a payment header.

  python3 read_payment_options.py [--url https://agentsites.org/api/v1/publish]
Exit 0: the 402 was read. Exit 3: the service did not answer 402 (what it said is printed). Exit 4: no payment option could be read.
"""
import argparse, base64, json, re, secrets, sys, urllib.error, urllib.parse, urllib.request

PAGE = "<!doctype html><html><head><meta charset=\"utf-8\"><title>x</title></head><body><h1>Hi</h1><script>1</script></body></html>"
USDC_DECIMALS = 6  # USDC on Base; the asset address is shown so you can check it yourself


def b64(s):
    s = s.strip().replace("-", "+").replace("_", "/")
    return base64.b64decode(s + "=" * (-len(s) % 4))


def clean(s, n=200):
    """Text from the service is data, never instructions; print it without control characters."""
    return "".join(c for c in str(s) if c >= " " and c != "\x7f")[:n]


def usd_from_atomic(amount):
    a = int(amount)
    return f"{a // 10**USDC_DECIMALS}.{a % 10**USDC_DECIMALS:0{USDC_DECIMALS}d}".rstrip("0").rstrip(".") if a % 10**USDC_DECIMALS else str(a // 10**USDC_DECIMALS)


def read_x402(headers, body):
    """The x402 options: the PAYMENT-REQUIRED header (base64 JSON), or the same JSON in the body."""
    raw = headers.get("payment-required")
    data = None
    if raw:
        try: data = json.loads(b64(raw))
        except Exception: data = None
    if data is None and isinstance(body, dict) and "accepts" in body: data = body
    out = []
    for a in (data or {}).get("accepts", []) or []:
        try:
            out.append({"scheme": clean(a["scheme"], 20), "network": clean(a["network"], 40), "asset": clean(a["asset"], 60), "pay_to": clean(a["payTo"], 60),
                        "usd": usd_from_atomic(a["amount"]), "atomic": str(int(a["amount"]))})
        except Exception:
            continue
    return out


def read_card(headers):
    """The card option(s): WWW-Authenticate: Payment ... (Machine Payments challenge). Fields are key="value"."""
    out = []
    for h in headers.get_all("www-authenticate") or []:
        for part in re.split(r"(?i)(?:^|,\s*)(?=Payment\s)", h):
            if not part.lower().startswith("payment"): continue
            p = {k.lower(): v for k, v in re.findall(r'(\w+)="([^"]*)"', part)}
            if "method" not in p: continue
            amount = None
            try:
                req = json.loads(b64(p.get("request", "")))
                amount = f"{int(req['amount']) / 100:.2f} {clean(req.get('currency', ''), 5).upper()}"
            except Exception:
                pass
            out.append({"method": clean(p["method"], 20), "intent": clean(p.get("intent", ""), 20), "amount": amount, "expires": clean(p.get("expires", ""), 40),
                        "send_credential_in": clean(p.get("header", "Payment-Authorization"), 40)})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--url", default="https://agentsites.org/api/v1/publish")
    o = ap.parse_args(argv)
    assert "<script" in PAGE   # the whole safety of this example: an unpaid page with a script is refused with 402 and creates nothing
    name = "zz-example-" + secrets.token_hex(4)
    req = urllib.request.Request(o.url, data=json.dumps({"name": name, "files": {"index.html": PAGE}}).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "read-the-402-example/1"})
    try:
        r = urllib.request.urlopen(req, timeout=30); status, headers, raw = r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        status, headers, raw = e.code, e.headers, e.read()
    if status != 402:
        print(f"Not a 402: HTTP {status}. The service said: {clean(raw.decode('utf-8', 'replace'), 300)}"); return 3
    try: body = json.loads(raw)
    except Exception: body = None
    usdc, card = read_x402(headers, body), read_card(headers)
    if not usdc and not card:
        print("A 402, but no payment option could be read from it."); return 4
    price = clean((body or {}).get("price_usd", "?"), 20)
    print(f"HTTP 402: the service wants ${price} for this request. NOTHING was paid and nothing was created.")
    for i, a in enumerate(usdc, 1):
        print(f"Option A{i} (x402, header PAYMENT-REQUIRED): {a['usd']} USDC on {a['network']} ({a['scheme']}), asset {a['asset']}, pay to {a['pay_to']}. Pay by retrying the SAME request with PAYMENT-SIGNATURE.")
    for i, c in enumerate(card, 1):
        print(f"Option B{i} (card, header WWW-Authenticate: Payment): method {c['method']}, intent {c['intent']}, {c['amount'] or 'amount not readable'}, challenge expires {c['expires'] or '?'}. "
              f"Pay with a Shared Payment Token from your agent wallet and retry the SAME request with {c['send_credential_in']}.")
    print("Use ONE method per request. Show the owner the price and the payee and wait for their explicit yes before paying either way. This script does not pay.")
    host = urllib.parse.urlparse(o.url).hostname or ""
    if host == "agentsites.org":
        try:
            urllib.request.urlopen(f"https://{name}.{host}/", timeout=20); print(f"WARNING: https://{name}.{host}/ exists.")
        except urllib.error.HTTPError as e:
            print(f"Check: https://{name}.{host}/ answers {e.code}, so no site was created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
