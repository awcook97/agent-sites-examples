import base64, contextlib, http.server, io, json, os, sys, threading, unittest
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import read_payment_options as r

b64u = lambda b: base64.urlsafe_b64encode(b).decode().rstrip("=")
X402 = {"x402Version": 2, "accepts": [{"scheme": "exact", "network": "eip155:8453", "amount": "5000000", "asset": "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913",
        "payTo": "0x8684ab10dea69c7c6e01be808265d6db53de8c7e", "maxTimeoutSeconds": 60}], "price_usd": "5.00"}
CARD = 'Payment id="abc", realm="agentsites.org", method="stripe", intent="charge", request="%s", description="Publish", expires="2026-12-30T00:36:29Z", header="Payment-Authorization", opaque="xyz"' % b64u(json.dumps({"amount": "500", "currency": "usd"}).encode())
SEEN = []


def make(mode):
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0)); SEEN.append((dict(self.headers), json.loads(self.rfile.read(n))))
            if mode == "ok200": self.send_response(201); self.end_headers(); self.wfile.write(b"{}"); return
            self.send_response(402)
            if mode in ("both", "x402"): self.send_header("PAYMENT-REQUIRED", base64.b64encode(json.dumps(X402).encode()).decode())
            if mode in ("both", "card"): self.send_header("WWW-Authenticate", CARD)
            self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(json.dumps({"price_usd": "5.00\x1b[31m"}).encode())
    s = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); return s


def run(mode):
    SEEN.clear(); s = make(mode); out = io.StringIO()
    with contextlib.redirect_stdout(out): rc = r.main(["--url", f"http://127.0.0.1:{s.server_port}/api/v1/publish"])
    s.shutdown(); return rc, out.getvalue()


class T(unittest.TestCase):
    def test_both_options_are_read_and_nothing_is_paid(self):
        rc, out = run("both"); self.assertEqual(rc, 0)
        self.assertIn("5 USDC on eip155:8453", out); self.assertIn("0x8684ab10dea69c7c6e01be808265d6db53de8c7e", out)
        self.assertIn("method stripe", out); self.assertIn("5.00 USD", out); self.assertIn("Payment-Authorization", out)
        self.assertEqual(len(SEEN), 1)   # exactly one request
        h = {k.lower() for k in SEEN[0][0]}; self.assertFalse(h & {"payment-signature", "payment-authorization", "x-payment", "authorization"})
    def test_the_page_sent_holds_a_script_so_nothing_can_be_created(self):
        run("both"); files = SEEN[0][1]["files"]; self.assertEqual(list(files), ["index.html"]); self.assertIn("<script", files["index.html"])
    def test_only_one_way(self):
        rc, out = run("x402"); self.assertEqual(rc, 0); self.assertIn("Option A1", out); self.assertNotIn("Option B1", out)
        rc, out = run("card"); self.assertEqual(rc, 0); self.assertIn("Option B1", out); self.assertNotIn("Option A1", out)
    def test_not_a_402_is_reported_not_hidden(self):
        rc, out = run("ok200"); self.assertEqual(rc, 3); self.assertIn("Not a 402", out)
    def test_control_characters_from_the_service_are_not_printed(self):
        rc, out = run("both"); self.assertNotIn("\x1b", out)
    def test_amounts(self):
        self.assertEqual(r.usd_from_atomic("5000000"), "5"); self.assertEqual(r.usd_from_atomic("50000"), "0.05"); self.assertEqual(r.usd_from_atomic("1250000"), "1.25")


if __name__ == "__main__": unittest.main()
