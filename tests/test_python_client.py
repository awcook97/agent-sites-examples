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
        a.BASE = os.environ["AGENT_SITES_URL"]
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

BC_HTML = b'<html><head><title>One moment, please...</title></head><body>checking</body></html>'
S = {}

def reset(**kw):
    S.clear(); S.update(dict(bc_left=0, always=False, land_then_bc=False, sites=set(), files={}, log=[]), **kw)

class BH(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj=None, raw=None, ctype="application/json"):
        b = raw if raw is not None else json.dumps(obj).encode(); self.send_response(code)
        self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)
    def _do(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n)
        S["log"].append((self.command, self.path))
        page = lambda: self._send(200, raw=BC_HTML, ctype="text/html; charset=utf-8")
        if S["always"]: return page()
        landed = False
        if self.command in ("POST", "PUT", "DELETE") and S["land_then_bc"] and not any(x[0] == self.command for x in S["log"][:-1]):
            landed = True
        elif S["bc_left"] > 0:
            S["bc_left"] -= 1; return page()
        parts = self.path.split("/")
        if self.path == "/api/v1/sites" and self.command == "POST":
            S["sites"].add(json.loads(body)["name"]); out = (201, {"name": json.loads(body)["name"]})
        elif len(parts) == 5 and parts[3] == "sites":
            ok = parts[4] in S["sites"]
            if self.command == "DELETE" and ok: S["sites"].discard(parts[4])
            out = (200, {"name": parts[4]}) if ok or self.command == "DELETE" and landed else (404, {"error": "not_found"})
        elif "/files/" in self.path:
            if self.command == "PUT":
                if self.headers.get("If-None-Match") and self.path in S["files"]: out = (412, {"error": "precondition_failed"})
                else: S["files"][self.path] = body; out = (200, {"ok": True})
            else:
                out = (200, S["files"][self.path]) if self.path in S["files"] else (404, {"error": "not_found"})
        elif self.path == "/api/v1/missing": out = (404, {"error": "not_found"})
        elif self.path == "/api/v1/boom": out = (500, {"error": "boom"})
        else: out = (200, {"ok": True})
        if landed: return page()
        if isinstance(out[1], bytes): self._send(out[0], raw=out[1], ctype="text/plain")
        else: self._send(*out)
    do_GET = do_POST = do_PUT = do_DELETE = _do

class BotCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["AGENT_SITES_RETRY_BASE_MS"] = "0"
        os.environ.setdefault("AGENT_SITES_URL", "http://127.0.0.1:9")  # never the real host
        import agent_sites as m
        cls.m = m; cls.old = m.BASE
        cls.srv = HTTPServer(("127.0.0.1", 0), BH)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        m.BASE = f"http://127.0.0.1:{cls.srv.server_port}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.m.BASE = cls.old
    def setUp(self): reset()
    def test_get_succeeds_after_retries(self):
        reset(bc_left=3)
        self.assertEqual(self.m.list_files("k", "s"), {"ok": True}); self.assertEqual(len(S["log"]), 4)
    def test_gives_up_after_five_tries(self):
        reset(always=True)
        with self.assertRaises(self.m.BotCheck) as c: self.m.list_files("k", "s")
        self.assertIsInstance(c.exception, self.m.ApiError)
        self.assertIn("One moment, please", str(c.exception)); self.assertIn("does not try to solve or bypass", str(c.exception))
        self.assertEqual(len(S["log"]), 5)
    def test_post_site_not_repeated_blindly(self):
        reset(land_then_bc=True)
        r = self.m.create_site("k", "zz-test-x")
        self.assertEqual(r, {"name": "zz-test-x"})
        self.assertEqual([x[0] for x in S["log"]], ["POST", "GET"])
    def test_post_site_repeated_when_it_did_not_arrive(self):
        reset(bc_left=1)
        self.m.create_site("k", "zz-test-y")
        self.assertEqual([x[0] for x in S["log"]], ["POST", "GET", "POST"])
    def test_unconditional_write_not_repeated(self):
        reset(always=True)
        with self.assertRaises(self.m.BotCheck) as c: self.m.put_file("k", "s", "a.html", "x")
        self.assertEqual(len(S["log"]), 1); self.assertTrue(c.exception.write_unknown)
    def test_delete_site_get_first(self):
        reset(land_then_bc=True, sites={"zz-test-d"})
        self.m.delete_site("k", "zz-test-d")
        self.assertEqual([x[0] for x in S["log"]], ["DELETE", "GET"]); self.assertNotIn("zz-test-d", S["sites"])
    def test_json_errors_not_retried(self):
        for path, code in (("/api/v1/missing", 404), ("/api/v1/boom", 500)):
            reset()
            with self.assertRaises(self.m.ApiError) as c: self.m._call("GET", path, "k")
            self.assertNotIsInstance(c.exception, self.m.BotCheck); self.assertEqual(c.exception.status, code)
            self.assertEqual(len(S["log"]), 1)
    def test_conditional_put_412_same_content_is_success(self):
        reset(land_then_bc=True)
        r = self.m._call("PUT", "/api/v1/sites/s/files/a.html", "k", raw="<p>x</p>", headers={"If-None-Match": "*"})
        self.assertTrue(r["ok"]); self.assertEqual([x[0] for x in S["log"]], ["PUT", "PUT", "GET"])
    def test_conditional_put_412_other_content_is_conflict(self):
        reset(bc_left=1, files={"/api/v1/sites/s/files/a.html": b"someone else"})
        with self.assertRaises(self.m.ApiError) as c:
            self.m._call("PUT", "/api/v1/sites/s/files/a.html", "k", raw="<p>x</p>", headers={"If-None-Match": "*"})
        self.assertEqual(c.exception.status, 412); self.assertEqual(S["files"]["/api/v1/sites/s/files/a.html"], b"someone else")

if __name__ == "__main__": unittest.main()
