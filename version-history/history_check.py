#!/usr/bin/env python3
"""history_check.py: read the public version list of ONE page or file on an Agent Sites site, fetch old versions and check each against its SHA-256.
No key, no account, nothing is paid and nothing is changed: it only reads public addresses.

  python3 history_check.py https://NAME.agentsites.org ledger.json                      # list the versions and check every kept one
  python3 history_check.py https://NAME.agentsites.org ledger.json --fetch 2 --out v2.json   # save version 2 (after checking its hash)
  python3 history_check.py https://NAME.agentsites.org ledger.json --current          # also check the current file against the list

Exit codes: 0 everything matched, 1 a version or the current file differs from the list, 2 usage, 3 the service did not answer as expected
(for example no history is kept for that path), 4 a version was removed (the list keeps its hash; the bytes are gone) and --fetch asked for it.
What it proves: the bytes served at a version address are the ones the list names. It does NOT prove WHEN they existed: the times are the service's clock.
A free HTML page carries a small footer, so check the current copy of a page with --current only for JSON, text and other files."""
import argparse, hashlib, json, os, re, sys, urllib.error, urllib.parse, urllib.request

_CTL = re.compile("[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
MAX_BYTES = 25 * 1024 * 1024
_print = print
def print(*a, **k): _print(*[_CTL.sub("", x) if isinstance(x, str) else x for x in a], **k)
def clean(x, n=200): return _CTL.sub("", str(x))[:n]
def die(msg, code=1): print("history_check: " + msg, file=sys.stderr); sys.exit(code)


def get(url, limit=MAX_BYTES):
    req = urllib.request.Request(url, headers={"User-Agent": "history-check-example/1", "Accept": "*/*"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            b = r.read(limit + 1)
            if len(b) > limit: die(f"{clean(url)} is larger than {limit // 1048576} MB: not read.", 3)
            return r.status, b
    except urllib.error.HTTPError as e: return e.code, e.read(4096)
    except (urllib.error.URLError, OSError) as e: die(f"could not reach {clean(url)}: {clean(e)}", 3)


def site_url(s):
    u = urllib.parse.urlparse(s)
    if u.scheme not in ("http", "https") or not u.hostname or u.path not in ("", "/") or u.query: die("the first argument is the site address, like https://NAME.agentsites.org", 2)
    return f"{u.scheme}://{u.netloc}"


def read_list(site, path):
    path = path.lstrip("/")
    if not path or ".." in path.split("/") or _CTL.search(path): die("give the path of the page or file, like ledger.json", 2)
    url = f"{site}/.history/{urllib.parse.quote(path)}.json"
    st, b = get(url)
    if st == 404: die(f"no version list at {clean(url)}: history is not kept for that path (it is bought per path and starts at the purchase), or the site or path does not exist.", 3)
    if st != 200: die(f"{clean(url)} answered HTTP {st}.", 3)
    try: d = json.loads(b)
    except ValueError: die("the list is not JSON.", 3)
    if not isinstance(d, dict) or not isinstance(d.get("versions"), list): die("the list has no 'versions'.", 3)
    return d


def sha(b): return hashlib.sha256(b).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("site"); ap.add_argument("path")
    ap.add_argument("--fetch", type=int, metavar="N", help="save version N to --out after checking its SHA-256"); ap.add_argument("--out"); ap.add_argument("--current", action="store_true", help="also check the current file against the list")
    a = ap.parse_args(argv); site = site_url(a.site)
    if a.fetch is not None and not a.out: die("--fetch needs --out FILE", 2)
    d = read_list(site, a.path); vs = d["versions"]; bad = 0
    print(f"{clean(d.get('site', '?'))}/{clean(d.get('path', a.path))}: {len(vs)} stored version(s), kept since {clean(d.get('versions_kept_since', '?'))} (times are the service's clock).")
    for v in vs:
        n = v.get("n"); want = str(v.get("sha256", ""))
        if not isinstance(n, int) or not re.fullmatch(r"[0-9a-f]{64}", want): print("  a list entry is malformed: skipped"); bad = 1; continue
        if v.get("removed"):
            print(f"  version {n}: removed; the list still shows its SHA-256 {want}")
            if a.fetch == n: print("history_check: that version was removed; its bytes are gone.", file=sys.stderr); return 4
            continue
        if a.fetch is not None and a.fetch != n: continue
        url = f"{site}/.history/{urllib.parse.quote(a.path.lstrip('/'))}/{n}"
        st, b = get(url)
        if st != 200: print(f"  version {n}: HTTP {st} from the version address"); bad = 1; continue
        got = sha(b)
        if got == want:
            print(f"  version {n}: match ({len(b)} bytes, {want[:16]}...)")
            if a.fetch == n:
                fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                with os.fdopen(fd, "wb") as f: f.write(b)
                print(f"  saved version {n} to {clean(a.out)}")
        else: print(f"  version {n}: DIFFERENT (served bytes hash to {got}, the list says {want})"); bad = 1
    if a.fetch is not None and not any(v.get("n") == a.fetch for v in vs): print(f"history_check: no version {a.fetch} in the list.", file=sys.stderr); return 3
    if a.current:
        url = f"{site}/{urllib.parse.quote(a.path.lstrip('/'))}"   # always the address you gave, never one the list names
        def same(lst):
            st, b = get(url); return st, st == 200 and sha(b) == str((lst.get("current") or {}).get("sha256", ""))
        st, ok = same(d); again = False
        if not ok:   # the owner may have saved the file between reading the list and reading the file: read both once more before calling it a difference
            st, ok = same(read_list(site, a.path)); again = True
        if ok: print("  current: match" + (" (the file was saved while this ran; the second read of the list and the file agree)" if again else ""))
        else: print(f"  current: DIFFERENT or unreadable (HTTP {st}), also on a second read. A free HTML page carries a footer, so only JSON, text and other files can match."); bad = 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
