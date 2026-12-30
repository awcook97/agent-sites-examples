"""Offline tests for buy_folder.py against a local stub that answers like the service (no network, no wallet, nothing is paid) and for the
checks of sell_folder.py (--dry-run). Run: python3 -I tests/test_sell_a_folder.py   (from the sell-a-folder folder)
The full purchase (an unmodified official x402 client paying once and receiving the files) was run separately against a local copy of the
service; see README.md "What was tested"."""
import base64, http.server, json, os, subprocess, sys, tempfile, threading, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN, SEP = "eip155:8453", "eip155:84532"
USDC = {MAIN: "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913", SEP: "0x036CbD53842c5426634e7929541eC2318f3dCF7e"}
SELLER = "0x2222222222222222222222222222222222222222"
MODE = {"kind": "single"}


def terms(kind):
    one = kind != "two"
    price, amount = ("0.25", "250000") if one else ("0.25", "12500")
    body = {"x402Version": 2, "error": "payment_required", "resource": {"url": "https://x.agentsites.org/pack/", "description": "Access"},
            "accepts": [{"scheme": "exact", "network": SEP if kind != "mainnet-asset" else MAIN, "amount": amount, "asset": USDC[SEP], "payTo": SELLER, "maxTimeoutSeconds": 60, "extra": {"name": "USDC", "version": "2"}}],
            "price_usd": price, "operator_fee_atomic": "0" if one else "12500", "seller_atomic": "250000" if one else "237500",
            "steps": ["1: seller"] if one else ["1: fee to operator", "2: remainder to seller"], "step": 1, "for_sale": {"what": "Access to every file in the folder /pack/ of this site", "hours": 24}}
    if kind == "over": body["price_usd"] = "9.00"; body["accepts"][0]["amount"] = "9000000"
    return body


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        k = MODE["kind"]
        if k == "free": self.send_response(200); self.end_headers(); self.wfile.write(b"hi"); return
        if k == "404": self.send_response(404); self.end_headers(); return
        if k == "bot": self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(b"<title>One moment, please...</title>"); return
        self.send_response(402); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(json.dumps(terms(k)).encode())


def run(url, *args):
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "buy_folder.py"), url, *args], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d/pack/" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()

    def test_terms_only_inside_limit_pays_nothing(self):
        MODE["kind"] = "single"; c, out = run(self.url, "--network", SEP, "--max-usd", "1")
        self.assertEqual(c, 0, out); self.assertIn("one payment", out); self.assertIn("Nothing has been paid", out); self.assertNotIn("REFUSED", out)

    def test_over_limit_refused(self):
        MODE["kind"] = "single"; c, out = run(self.url, "--network", SEP, "--max-usd", "0.10")
        self.assertEqual(c, 2, out); self.assertIn("above your limit", out)

    def test_no_limit_by_default_big_price_accepted(self):
        MODE["kind"] = "over"; c, out = run(self.url, "--network", SEP)
        self.assertEqual(c, 0, out); self.assertIn("your limit: none", out); self.assertNotIn("REFUSED", out)

    def test_optional_limit_refuses_big_price(self):
        MODE["kind"] = "over"; c, out = run(self.url, "--network", SEP, "--max-usd", "5")
        self.assertEqual(c, 2, out); self.assertIn("above your limit", out)

    def test_wrong_network_refused(self):
        MODE["kind"] = "single"; c, out = run(self.url, "--max-usd", "1")   # default is Base mainnet
        self.assertEqual(c, 2, out); self.assertIn("not the expected eip155:8453", out)

    def test_two_payment_seller_refused(self):
        MODE["kind"] = "two"; c, out = run(self.url, "--network", SEP, "--max-usd", "1")
        self.assertEqual(c, 2, out); self.assertIn("TWO payments", out)

    def test_not_for_sale_cases(self):
        for k, word in (("free", "not behind a price"), ("404", "404"), ("bot", "bot check")):
            MODE["kind"] = k; c, out = run(self.url, "--network", SEP); self.assertNotEqual(c, 0, k); self.assertIn(word, out, k)

    def test_pay_without_key_file_is_refused_before_anything_is_signed(self):
        MODE["kind"] = "single"; c, out = run(self.url, "--network", SEP, "--max-usd", "1", "--pay", "--out", tempfile.mkdtemp())
        self.assertNotEqual(c, 0); self.assertIn("--key-file", out)


class Sell(unittest.TestCase):
    def sell(self, *args, folder=None):
        env = dict(os.environ, AGENT_SITES_URL="http://127.0.0.1:9")   # nothing listens: a dry run must not call the service
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "sell_folder.py"), "--site", "zz-test-dry", "--folder", folder or os.path.join(HERE, "example/pack"),
                            "--preview", os.path.join(HERE, "example/preview"), "--price", "0.25", "--payout", SELLER, "--dry-run", *args], capture_output=True, text=True, env=env, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def test_dry_run_plan_sends_nothing(self):
        c, out = self.sell(); self.assertEqual(c, 0, out); self.assertIn("Dry run: nothing was sent", out); self.assertIn("3 paid file(s)", out)

    def test_refuses_secret_and_disallowed_files(self):
        d = tempfile.mkdtemp(); open(os.path.join(d, "a.txt"), "w").write("ok"); open(os.path.join(d, ".env"), "w").write("X=1")
        c, out = self.sell(folder=d); self.assertNotEqual(c, 0); self.assertIn(".env", out)
        d2 = tempfile.mkdtemp(); open(os.path.join(d2, "data.csv"), "w").write("a,b")
        c, out = self.sell(folder=d2); self.assertNotEqual(c, 0, out)


class T3(unittest.TestCase):
    def test_idempotency_key_is_random_and_accepted(self):
        import importlib.util, re as _re
        spec = importlib.util.spec_from_file_location("buy_folder_mod", os.path.join(HERE, "buy_folder.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        keys = {m.new_idem_key() for _ in range(200)}
        self.assertEqual(len(keys), 200); self.assertTrue(all(_re.fullmatch(r"[A-Za-z0-9_-]{32,128}", k) for k in keys))
    def test_refusal_hint_explains_resource_is_another_item(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("buy_folder", os.path.join(HERE, "buy_folder.py")); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        h = m.refusal_hint({"error": "payment_invalid", "reason": "resource_is_another_item", "payment_names": "https://a.agentsites.org/x/\x1b[31m", "sent_to": "https://b.agentsites.org/y/"})
        self.assertIn("nothing was charged", h); self.assertIn("https://a.agentsites.org/x/", h); self.assertIn("https://b.agentsites.org/y/", h); self.assertNotIn("\x1b", h)
        self.assertEqual(m.refusal_hint({"error": "payment_invalid", "reason": "amount"}), ""); self.assertEqual(m.refusal_hint("x"), "")
        self.assertIn("refusalHint", open(os.path.join(HERE, "buy_folder.mjs")).read())
    def test_js_twin_uses_secure_random(self):
        src = open(os.path.join(HERE, "buy_folder.mjs")).read()
        self.assertIn('crypto.randomBytes(32).toString("base64url")', src); self.assertIn("newIdemKey()", src); self.assertNotIn("Math.random", src)


if __name__ == "__main__": unittest.main()
