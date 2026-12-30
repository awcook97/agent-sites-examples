#!/usr/bin/env python3
"""Seller tools for Agent Sites receipts. Python 3.9+, standard library only. Never pays, never changes anything on the service.

  export  Download all your sales (GET /api/v1/account/sales, newest first, paged) into a CSV file.
  check   Compare a file or a folder you hold with the SHA-256 the receipt recorded when it was sold.

  python3 export_sales.py export --key-file site.key --out sales.csv
  python3 export_sales.py check --csv sales.csv --sale 12 --file notes.txt
  python3 export_sales.py check --csv sales.csv --sale 13 --folder ./downloaded_pack
  python3 export_sales.py check --sha 4c17...e390 --file notes.txt          (a buyer: the value of the X-Sale-Sha256 header)
  python3 export_sales.py check --sha 9e2b...9899 --folder ./pack --prefix /pack/   (a folder: --prefix is its path on the site)

The key file holds your api_key (mode 600, outside any published folder). The key is sent only to the service and never printed.
Receipts exist only for sales made after the service switched them on; older sales show sha256 "not recorded" and cannot be checked.
Exit codes: 0 ok / match, 1 hash differs, 2 usage or input problem, 3 the service refused or could not be reached, 4 nothing to check (not recorded).
"""
import argparse, csv, hashlib, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request

DEFAULT_URL = "https://agentsites.org"
COLUMNS = ["sale", "time", "kind", "site", "path", "amount_usdc", "seller_net_usdc", "platform_fee_usdc", "transaction", "paying_wallet", "sha256", "files", "bytes", "own_wallet"]
MAX_PAGES = 2000


def clean(s, n=300):
    """Text that came from the service is data: print it without control characters."""
    return "".join(c for c in str(s) if c >= " " and c != "\x7f")[:n]


def cell(v):
    """One CSV cell. A text that a spreadsheet would read as a formula (starts with = + - @ tab or CR) is made harmless with a leading apostrophe."""
    if v is None: return ""
    if isinstance(v, bool): return "true" if v else "false"
    s = clean(v, 500)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def read_key(path):
    try:
        k = open(path).read().strip()
    except OSError as e:
        sys.exit("Cannot read the key file: " + clean(e))
    if not re.fullmatch(r"[A-Za-z0-9_\-.]{16,200}", k): sys.exit("The key file does not hold a plain api_key.")
    return k


def fetch_page(base, key, before, limit):
    q = {"limit": limit}
    if before: q["before"] = before
    req = urllib.request.Request(base + "/api/v1/account/sales?" + urllib.parse.urlencode(q), headers={"Authorization": "Bearer " + key, "User-Agent": "sales-export-example/1"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r: return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 429 and attempt == 1:
                time.sleep(min(int(e.headers.get("Retry-After", "5") or 5), 60)); continue
            try: msg = json.loads(body).get("message") or body
            except Exception: msg = body
            print(f"The service answered HTTP {e.code}: {clean(msg)}"); sys.exit(3)
        except (urllib.error.URLError, OSError, ValueError) as e:
            print("Could not read the service's answer: " + clean(e)); sys.exit(3)


def cmd_export(a):
    key = read_key(a.key_file); sales = []; before = None
    for _ in range(MAX_PAGES):
        d = fetch_page(a.url.rstrip("/"), key, before, 100)
        if "sales" not in d or not isinstance(d["sales"], list):
            print("The reply has no sales list (receipts may not be switched on yet): " + clean(json.dumps(d)[:300])); return 3
        sales += d["sales"]; before = d.get("next_before")
        if not before: break
    else:
        print(f"Stopped after {MAX_PAGES} pages; run again with a later start if you really have more."); return 3
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)   # the file holds paying wallets: private to you
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(COLUMNS)
        for s in sales: w.writerow([cell(s.get(c)) for c in COLUMNS])
    recorded = sum(1 for s in sales if str(s.get("sha256", "")) not in ("", "not recorded"))
    print(f"Wrote {len(sales)} sale(s) to {a.out} (mode 600; it holds the paying wallets). {recorded} have a recorded SHA-256, {len(sales) - recorded} show 'not recorded'.")
    return 0


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def folder_hash(root, prefix):
    """The folder rule from the service: one line '<sha256-hex>  <path>' per file, sorted by path (bytewise), the path as on the site, then the SHA-256 of that text."""
    prefix = "/" + prefix.strip("/") + "/" if prefix.strip("/") else "/"
    lines = {}
    for d, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [x for x in dirs if not os.path.islink(os.path.join(d, x))]
        for n in files:
            p = os.path.join(d, n)
            if os.path.islink(p) or n.startswith(".") or "/." in os.path.relpath(p, root): continue   # hidden files (such as the buy script's receipt) are not part of a sale
            lines[prefix + os.path.relpath(p, root).replace(os.sep, "/")] = sha_file(p)
    text = "".join(f"{h}  {p}\n" for p, h in sorted(lines.items(), key=lambda kv: kv[0].encode()))
    return hashlib.sha256(text.encode()).hexdigest(), len(lines)


def cmd_check(a):
    want, path = a.sha, a.prefix or ""
    if a.csv:
        if a.sale is None: print("--csv needs --sale NUMBER."); return 2
        try: rows = list(csv.DictReader(open(a.csv, newline="", encoding="utf-8")))
        except OSError as e: print("Cannot read the CSV: " + clean(e)); return 2
        row = next((r for r in rows if r.get("sale") == str(a.sale)), None)
        if not row: print(f"No sale {a.sale} in {a.csv}."); return 2
        want = row.get("sha256", ""); path = path or row.get("path", "")
    if not want or want == "not recorded": print("This sale has no recorded SHA-256 (made before receipts, or the content could not be read). Nothing to check."); return 4
    if not re.fullmatch(r"[0-9a-f]{64}", want): print("That is not a SHA-256 in lower-case hex."); return 2
    if bool(a.file) == bool(a.folder): print("Give exactly one of --file or --folder."); return 2
    if a.file and path.endswith("/"):
        print(f"This sale's path {clean(path)} ends in '/': it was a folder sale, so a single file can never match its hash. Use --folder DIR --prefix {clean(path)} instead."); return 2
    if a.file:
        if not os.path.isfile(a.file): print("Not a file: " + clean(a.file)); return 2
        got, what = sha_file(a.file), "file"
    else:
        if not os.path.isdir(a.folder): print("Not a folder: " + clean(a.folder)); return 2
        got, n = folder_hash(a.folder, path or "/"); what = f"folder of {n} file(s) as {path or '/'}"
    if got == want: print(f"MATCH: your {what} has the SHA-256 recorded at the sale ({want})."); return 0
    print(f"DIFFERENT: your {what} hashes to {got}, the receipt recorded {want}. For a folder, check that the files and their names are exactly those sold, and the prefix: it must be the path on the site (for example /pack/)."); return 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export"); e.add_argument("--key-file", required=True); e.add_argument("--out", default="sales.csv"); e.add_argument("--url", default=os.environ.get("AGENT_SITES_URL", DEFAULT_URL))
    c = sub.add_parser("check"); c.add_argument("--csv"); c.add_argument("--sale", type=int); c.add_argument("--sha"); c.add_argument("--file"); c.add_argument("--folder"); c.add_argument("--prefix")
    a = ap.parse_args(argv)
    return cmd_export(a) if a.cmd == "export" else cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
