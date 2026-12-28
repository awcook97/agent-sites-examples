#!/usr/bin/env python3
"""sell_folder.py - put a folder of files behind a price on a free Agent Sites site. Python 3.9+, standard library
plus agent_sites.py (the shared client, next to this file).

  AGENT_SITES_KEY=... python3 sell_folder.py --site my-photo-pack --folder ./pack --preview ./preview \\
      --price 5.00 --hours 24 --payout 0xYOURBASEADDRESS

What it does, in this order (nothing is sent before the checks pass; add --dry-run to stop after them):
  1. checks the folders: no hidden files, no secrets-looking names, no symlinks, free-tier sizes and counts
  2. creates the site (or uses it if it is already yours)
  3. uploads the preview folder to the site root (public) and the paid folder to /pack/ (behind the price)
  4. sets your payout address (the address you pass, nothing else)
  5. sets the price on the folder: PUT /api/v1/sites/NAME/paywall (this REPLACES any earlier price rules of the site)
  6. prints the address to share, and says whether a buyer can open that address today

It never pays and never spends anything. Sales are paid by the buyer in ONE payment of the full price straight to your
payout address (when the service reports operator_fee_percent 0, which this script checks and prints; if it reports a fee,
the buyer pays two payments and most unmodified x402 clients stop after the first: the script says so). Payments cannot be
reversed: check the address it prints back.
No key yet? Pass --new-account KEYFILE: an account is created and the key is saved in that file (mode 600, never printed).
Everything in the preview folder is public. Everything in the paid folder is readable by anyone who pays.
"""
import argparse, hashlib, json, os, re, sys, urllib.error, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import agent_sites as a

NAME_RE = re.compile(r"^[a-z0-9-]{3,32}$")
ADDR_RE = re.compile(r"^0x[0-9a-fA-F]{40}$")
PRICE_RE = re.compile(r"^\d{1,6}(\.\d{1,6})?$")
SECRET_NAMES = re.compile(r"(^|/)(\.env.*|id_rsa|id_ed25519|.*\.pem|.*\.key|.*\.p12|.*\.pfx|credentials(\.json)?|secrets?\.(json|ya?ml|txt))$", re.I)
KEYLIKE = re.compile(rb"\bas_[0-9a-f]{40,}\b|-----BEGIN [A-Z ]*PRIVATE KEY-----|\bsk-[A-Za-z0-9_-]{20,}|\bAKIA[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}")
TYPES = {".html": "text/html", ".htm": "text/html", ".css": "text/css", ".txt": "text/plain", ".md": "text/markdown", ".json": "application/json",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".xml": "application/xml", ".ico": "image/x-icon", ".woff": "font/woff", ".woff2": "font/woff2"}   # exactly the types a free site accepts (a .csv or .pdf is refused with 415)
MAX_FILES, MAX_ONE, MAX_TOTAL = 200, 2 * 1024 * 1024, 20 * 1024 * 1024
GUIDE = "https://agenticweb.forum/guides/pay-your-first-x402-request-from-a-script"


def die(msg, code=1): print("sell_folder: " + msg, file=sys.stderr); sys.exit(code)


def collect(folder, label):
    """Files under folder as {relative path: bytes}. Refuses anything that must not be published; no override."""
    root = os.path.abspath(folder)
    if not os.path.isdir(root): die(f"{label} folder not found: {folder}")
    out, bad = {}, []
    for dp, dn, fn in os.walk(root):
        for d in list(dn):
            if d.startswith(".") or os.path.islink(os.path.join(dp, d)): bad.append(os.path.relpath(os.path.join(dp, d), root) + "/: hidden folder or symlink"); dn.remove(d)
        for f in sorted(fn):
            p = os.path.join(dp, f); rel = os.path.relpath(p, root).replace(os.sep, "/")
            if f.startswith("."): bad.append(f"{rel}: hidden file"); continue
            if os.path.islink(p): bad.append(f"{rel}: symlink"); continue
            if SECRET_NAMES.search(rel): bad.append(f"{rel}: looks like a secrets file"); continue
            if os.path.splitext(f)[1].lower() not in TYPES: bad.append(f"{rel}: the free tier takes HTML, CSS, text, JSON and images (png, jpg, gif, webp) only"); continue
            b = open(p, "rb").read()
            if len(b) > MAX_ONE: bad.append(f"{rel}: larger than 2 MB"); continue
            if KEYLIKE.search(b): bad.append(f"{rel}: contains a key-shaped string"); continue
            if not re.fullmatch(r"[A-Za-z0-9._/ -]+", rel): bad.append(f"{rel}: use letters, digits, dot, dash, underscore and space in file names"); continue
            out[rel] = b
    if bad: die(f"refusing, nothing was sent. The {label} folder has files that cannot be published:\n  " + "\n  ".join(bad), 2)
    return out


def site_base(): return a.BASE


def site_url(name, path=""):
    u = urllib.parse.urlsplit(a.BASE)
    return f"{u.scheme}://{name}.{u.netloc}{path}"


def probe(url):
    """Ask the folder address for its terms without paying. Returns (status, note)."""
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "agent-sites-examples/sell-a-folder"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read(2000).decode("utf-8", "replace")
    except urllib.error.HTTPError as e: return e.code, e.read(2000).decode("utf-8", "replace")
    except (OSError, ValueError) as e: return 0, str(e)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--site", required=True, help="site name, 3-32 characters a-z 0-9 and hyphens")
    p.add_argument("--folder", required=True, help="the folder to sell (uploaded to --paid-path)")
    p.add_argument("--preview", help="optional folder of free, public files (home page, sample images)")
    p.add_argument("--price", required=True, help='price in USD for the whole folder, as text, e.g. "5.00" (minimum 0.05)')
    p.add_argument("--hours", type=int, default=24, help="how long one payment gives access (1-720, default 24)")
    p.add_argument("--payout", required=True, help="YOUR Base wallet address (0x...) that receives the money; check it twice")
    p.add_argument("--paid-path", default="/pack/", help="address of the paid folder on the site, default /pack/")
    p.add_argument("--new-account", metavar="KEYFILE", help="no key yet: create an account and save the key to this file (mode 600)")
    p.add_argument("--dry-run", action="store_true", help="run the checks and print the plan; send nothing")
    o = p.parse_args()
    if not NAME_RE.match(o.site): die("--site must be 3-32 characters: a-z, 0-9 and hyphens")
    if not PRICE_RE.match(o.price) or float(o.price) < 0.05: die('--price must be text like "5.00" and at least 0.05')
    if not ADDR_RE.match(o.payout): die("--payout must be a 0x address of 42 characters. Use the wallet you control; never a guessed or example address.")
    if not 1 <= o.hours <= 720: die("--hours must be between 1 and 720")
    pp = o.paid_path if o.paid_path.startswith("/") else "/" + o.paid_path
    if not pp.endswith("/") or pp == "/" or not re.fullmatch(r"/[A-Za-z0-9._/-]*/", pp) or ".." in pp: die("--paid-path must be a folder address such as /pack/")
    paid = collect(o.folder, "paid"); free = collect(o.preview, "preview") if o.preview else {}
    files = {**{k: v for k, v in free.items()}, **{pp.lstrip("/") + k: v for k, v in paid.items()}}
    if not paid: die("the paid folder is empty")
    if len(files) > MAX_FILES or sum(map(len, files.values())) > MAX_TOTAL: die("too many files or more than 20 MB in total (free tier: 200 files, 20 MB)")
    if free and any(k.startswith(pp.lstrip("/")) for k in free): die("the preview folder must not contain files that land inside the paid folder address")
    print(f"Plan: site {o.site}; {len(free)} free file(s) at the root; {len(paid)} paid file(s) under {pp}; price ${o.price} for {o.hours} h; payout {o.payout}")
    if o.dry_run: print("Dry run: nothing was sent."); return
    key = os.environ.get("AGENT_SITES_KEY", "")
    if not key and o.new_account:
        key = a.create_account(); fd = os.open(o.new_account, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f: f.write(key + "\n")
        print(f"Created an account. The key is saved in {o.new_account} (only you can read it; it is not printed). Keep a copy somewhere safe.")
    if not key: die("set AGENT_SITES_KEY, or pass --new-account KEYFILE to create an account")
    try: a.create_site(key, o.site); print(f"Site {o.site}: created.")
    except a.ApiError as e:
        if e.status != 409: raise
        try: a.list_files(key, o.site); print(f"Site {o.site}: already yours, updating it.")
        except a.ApiError: die(f"the name {o.site} is taken by someone else. Pick another name.")
    have = a.list_files(key, o.site).get("etags", {}); sent = same = 0
    for rel, data in sorted(files.items()):
        et = have.get(rel)
        if et and et.strip('"') in (hashlib.sha256(data).hexdigest()[:32], hashlib.md5(data).hexdigest()): same += 1; continue   # the service tags a file with the first 32 hex characters of its SHA-256
        ct = TYPES[os.path.splitext(rel)[1].lower()]
        a.put_file(key, o.site, urllib.parse.quote(rel), data, ct, **({"if_match": et} if et else {"if_none_match": "*"})); sent += 1
    print(f"Files: {sent} uploaded, {same} unchanged.")
    r = a._call("PUT", "/api/v1/account", key, body={"payout_address": o.payout})
    print(f"Payout address set to {r.get('payout_address')}. Payments cannot be reversed: compare it with your wallet now.")
    r = a._call("PUT", f"/api/v1/sites/{o.site}/paywall", key, body={"pages": {pp: o.price}, "hours": o.hours})
    pw = r.get("paywall", {}); got = pw.get("hours", o.hours)
    fee_pct = r.get("operator_fee_percent")
    print(f"Price set: ${o.price} for {pp} ({got} h of access per payment" + (f"; you asked for {o.hours}, the service allows at most {got}" if got != o.hours else "") + "). This replaced any earlier price rules of the site.")
    share = site_url(o.site, pp)
    status, body = probe(share)
    print(f"\nAddress to share with buyers: {share}")
    if status == 402: print("Checked just now: that address answers 402 with the payment terms, so a buyer can start there.")
    elif status == 404:
        first = sorted(paid)[0]
        print("Checked just now: that folder address answers 404 today, so a buyer cannot start there yet. Until the service answers 402 at the folder address,\n"
              f"share an exact file address, which does answer 402: {site_url(o.site, pp + first)}")
    elif re.search(r"One moment, please", body): print("Could not check the address: the host's bot check page answered. Try buy_folder.py on it in a few minutes.")
    else: print(f"Could not check the address (HTTP {status}). Try: python3 buy_folder.py {share}")
    if fee_pct == 0: print("Payment shape: ONE payment of the full price to your payout address (the service reports no platform fee). Standard x402 clients can complete it.")
    else: print(f"WARNING: the service reports a platform fee of {fee_pct}%, so a sale is TWO payments (fee first). Most unmodified x402 clients stop after the first payment and the buyer gets nothing: do not sell to unmodified clients until the service reports a fee of 0.")
    print(f"Buyers pay in USDC on Base with an x402 client; guide for them: {GUIDE}\nTo see what a buyer sees, without paying: python3 buy_folder.py {share}")


if __name__ == "__main__":
    main()
