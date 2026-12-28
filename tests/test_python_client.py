"""Offline test: runs the Python client against a local stub server (no network, no keys)."""
import json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "python"))

seen = []

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n)
        seen.append((self.command, self.path, self.headers.get("Authorization"), body))
        if self.path.endswith("/upgrade"): return self._send(402, {"error": "payment_required"})
        if self.path == "/api/v1/accounts": return self._send(201, {"api_key": "as_test"})
        self._send(200, {"ok": True})
    do_GET = do_POST = do_PUT = do_DELETE = _do

class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        os.environ["AGENT_SITES_URL"] = f"http://127.0.0.1:{cls.srv.server_port}"
        global a
        import agent_sites as a
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def test_flow(self):
        self.assertEqual(a.create_account(), "as_test")
        a.put_file("as_test", "mysite", "index.html", "<h1>x</h1>")
        m = [s for s in seen if s[0] == "PUT"][-1]
        self.assertEqual(m[1], "/api/v1/sites/mysite/files/index.html")
        self.assertEqual(m[2], "Bearer as_test"); self.assertEqual(m[3], b"<h1>x</h1>")
    def test_402_never_pays(self):
        with self.assertRaises(a.PaymentRequired): a._call("POST", "/api/v1/sites/s/upgrade", "k")
    def test_mail_paths(self):
        a.list_mail("k", "s"); a.delete_mail("k", "s", 3)
        self.assertEqual(seen[-2][1], "/api/v1/sites/s/mail?after=0"); self.assertEqual(seen[-1][1], "/api/v1/sites/s/mail/3")

if __name__ == "__main__": unittest.main()
