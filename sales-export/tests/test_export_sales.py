import contextlib, csv, hashlib, http.server, io, json, os, stat, sys, tempfile, threading, unittest, urllib.parse
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import export_sales as x

KEY = "test_key_0123456789abcdef"
FILE = b"alpha file\n"; A = b"alpha"; B = b"beta file"
H = lambda b: hashlib.sha256(b).hexdigest()
LISTING = H(A) + "  /pack/a.txt\n" + H(B) + "  /pack/b.txt\n"
SALES = [  # newest first, as the service sends them
    {"sale": 5, "time": "2026-12-30T10:00:00Z", "kind": "page", "site": "shop", "path": "/pack/", "amount_usdc": "0.3", "seller_net_usdc": "0.3", "platform_fee_usdc": "0", "transaction": "0xaa", "paying_wallet": "0x" + "b" * 40, "sha256": H(LISTING.encode()), "files": 2, "bytes": 14, "own_wallet": False},
    {"sale": 4, "time": "2026-12-30T09:00:00Z", "kind": "page", "site": "=HYPERLINK(\"http://evil\")", "path": "/n.txt", "amount_usdc": "0.2", "seller_net_usdc": "0.2", "platform_fee_usdc": "0", "transaction": "0xbb", "paying_wallet": None, "sha256": H(FILE), "files": 1, "bytes": 11, "own_wallet": True},
    {"sale": 3, "time": "2026-12-29T09:00:00Z", "kind": "page", "site": "shop", "path": "/old.html", "amount_usdc": "0.1", "seller_net_usdc": "0.1", "platform_fee_usdc": "0", "transaction": "0xcc", "paying_wallet": "0x" + "c" * 40, "sha256": "not recorded", "own_wallet": False},
]
SEEN = []


class H1(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        u = urllib.parse.urlparse(self.path); q = urllib.parse.parse_qs(u.query); SEEN.append((u.path, q, self.headers.get("Authorization")))
        if u.path != "/api/v1/account/sales": self.send_response(404); self.end_headers(); return
        if self.headers.get("Authorization") != "Bearer " + KEY: self.send_response(401); self.end_headers(); self.wfile.write(json.dumps({"message": "bad key\x1b[31m"}).encode()); return
        lim = int(q.get("limit", ["25"])[0]); before = int(q.get("before", ["0"])[0]); page = int(os.environ.get("TEST_PAGE", "2"))
        rows = [s for s in SALES if not before or s["sale"] < before][:min(lim, page)]
        more = len([s for s in SALES if not before or s["sale"] < before]) > len(rows)
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"sales": rows, "next_before": rows[-1]["sale"] if more else None}).encode())


def serve():
    s = http.server.HTTPServer(("127.0.0.1", 0), H1); threading.Thread(target=s.serve_forever, daemon=True).start(); return s


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try: rc = x.main(list(args))
        except SystemExit as e: rc = e.code if isinstance(e.code, int) else 2; out.write(str(e.code) if not isinstance(e.code, int) else "")
    return rc, out.getvalue()


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.kf = os.path.join(self.d, "k"); open(self.kf, "w").write(KEY + "\n"); os.chmod(self.kf, 0o600); SEEN.clear()
        self.srv = serve(); self.url = f"http://127.0.0.1:{self.srv.server_port}"
    def tearDown(self): self.srv.shutdown()
    def export(self):
        out = os.path.join(self.d, "s.csv"); rc, text = run("export", "--key-file", self.kf, "--out", out, "--url", self.url); return rc, text, out
    def test_export_pages_through_everything_and_is_private(self):
        rc, text, out = self.export(); self.assertEqual(rc, 0, text)
        rows = list(csv.DictReader(open(out, newline="", encoding="utf-8"))); self.assertEqual([r["sale"] for r in rows], ["5", "4", "3"])
        self.assertEqual(len([s for s in SEEN if s[1].get("before")]), 1); self.assertEqual(len(SEEN), 2)   # page 2 was asked with before=
        self.assertEqual(stat.S_IMODE(os.stat(out).st_mode), 0o600); self.assertNotIn(KEY, text)
        self.assertIn("1 show 'not recorded'", text)
    def test_formula_cells_are_neutralised(self):
        rc, text, out = self.export(); rows = list(csv.DictReader(open(out, newline="", encoding="utf-8")))
        self.assertTrue(rows[1]["site"].startswith("'=HYPERLINK")); self.assertEqual(rows[1]["paying_wallet"], ""); self.assertEqual(rows[1]["own_wallet"], "true")
    def test_wrong_key_is_reported_without_control_characters(self):
        open(self.kf, "w").write("wrong_key_0123456789abcdef"); rc, text, out = self.export(); self.assertEqual(rc, 3); self.assertIn("401", text); self.assertNotIn("\x1b", text)
    def test_check_file_match_and_difference(self):
        _, _, out = self.export(); f = os.path.join(self.d, "n.txt"); open(f, "wb").write(FILE)
        rc, t = run("check", "--csv", out, "--sale", "4", "--file", f); self.assertEqual(rc, 0, t); self.assertIn("MATCH", t)
        open(f, "wb").write(FILE + b"x"); rc, t = run("check", "--csv", out, "--sale", "4", "--file", f); self.assertEqual(rc, 1); self.assertIn("DIFFERENT", t)
    def test_check_folder_uses_the_site_path_and_sorted_listing(self):
        _, _, out = self.export(); p = os.path.join(self.d, "pack"); os.makedirs(p); open(os.path.join(p, "b.txt"), "wb").write(B); open(os.path.join(p, "a.txt"), "wb").write(A)
        open(os.path.join(p, ".receipt-x.json"), "w").write("{}")   # a hidden file of the buy script is not part of the sale
        rc, t = run("check", "--csv", out, "--sale", "5", "--folder", p); self.assertEqual(rc, 0, t)
        open(os.path.join(p, "c.txt"), "wb").write(b"extra"); rc, t = run("check", "--csv", out, "--sale", "5", "--folder", p); self.assertEqual(rc, 1)
    def test_file_check_of_a_folder_sale_says_so(self):
        _, _, out = self.export(); f = os.path.join(self.d, "one.txt"); open(f, "wb").write(A)
        rc, t = run("check", "--csv", out, "--sale", "5", "--file", f); self.assertEqual(rc, 2, t); self.assertIn("folder sale", t); self.assertIn("--folder", t); self.assertIn("--prefix", t); self.assertNotIn("DIFFERENT", t)
        rc, t = run("check", "--sha", H(A), "--file", f, "--prefix", "/pack/"); self.assertEqual(rc, 2); self.assertIn("folder sale", t)
    def test_not_recorded_cannot_be_checked(self):
        _, _, out = self.export(); f = os.path.join(self.d, "o"); open(f, "wb").write(b"x"); rc, t = run("check", "--csv", out, "--sale", "3", "--file", f); self.assertEqual(rc, 4); self.assertIn("Nothing to check", t)
    def test_buyer_checks_with_the_header_value(self):
        f = os.path.join(self.d, "n.txt"); open(f, "wb").write(FILE); rc, t = run("check", "--sha", H(FILE), "--file", f); self.assertEqual(rc, 0, t)
        rc, t = run("check", "--sha", "XYZ", "--file", f); self.assertEqual(rc, 2)
    def test_no_payment_code(self):
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "export_sales.py")).read(); self.assertNotIn("PAYMENT-SIGNATURE", src); self.assertNotIn("POST", src)


if __name__ == "__main__": unittest.main()
