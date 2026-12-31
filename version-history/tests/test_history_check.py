"""Offline tests for history_check.py against a local stub that serves a version list and versions (no network, no key, nothing paid).
Run: python3 -I -m unittest discover -s tests   (from the version-history folder)"""
import hashlib, http.server, json, os, subprocess, sys, tempfile, threading, unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1, V2, CUR = b'{"v":1}\n', b'{"v":2}\n', b'{"v":3}\n'
H = lambda b: hashlib.sha256(b).hexdigest()
STATE = {}


class S(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def reply(self, code, body, ct="application/octet-stream"):
        self.send_response(code); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        base = f"http://127.0.0.1:{self.server.server_address[1]}"
        if self.path == "/.history/ledger.json.json":
            if STATE.get("nohistory"): return self.reply(404, b'{"error":"no_history"}')
            vs = [{"n": 1, "sha256": H(V1), "bytes": len(V1), "removed": bool(STATE.get("removed1")), "url": base + "/.history/ledger.json/1"}, {"n": 2, "sha256": H(V2), "bytes": len(V2), "removed": False, "url": base + "/.history/ledger.json/2"}]
            STATE["lists"] = STATE.get("lists", 0) + 1
            cur = H(b"stale") if STATE.get("race") and STATE["lists"] == 1 else H(CUR)   # race: the first list names a current file that was just replaced
            if STATE.get("wrong"): cur = H(b"never")
            return self.reply(200, json.dumps({"site": "x", "path": "ledger.json", "versions_kept_since": "2026-12-30T00:00:00Z", "versions": vs, "current": {"sha256": cur, "url": base + "/ledger.json"}}).encode(), "application/json")
        if self.path == "/.history/ledger.json/1": return self.reply(410, b"removed") if STATE.get("removed1") else self.reply(200, V1)
        if self.path == "/.history/ledger.json/2": return self.reply(200, b'{"v":"tampered"}\n' if STATE.get("tamper") else V2)
        if self.path == "/ledger.json": return self.reply(200, CUR)
        self.reply(404, b"no")


def run(*args):
    p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "history_check.py"), *args], capture_output=True, text=True, timeout=60)
    return p.returncode, p.stdout + p.stderr


class T(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), S); threading.Thread(target=cls.srv.serve_forever, daemon=True).start(); cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown()
    def setUp(self): STATE.clear()

    def test_all_versions_and_current_match(self):
        rc, t = run(self.url, "ledger.json", "--current"); self.assertEqual(rc, 0, t); self.assertIn("version 1: match", t); self.assertIn("version 2: match", t); self.assertIn("current: match", t)
    def test_a_save_during_the_check_is_not_reported_as_a_difference(self):
        STATE["race"] = 1; rc, t = run(self.url, "ledger.json", "--current"); self.assertEqual(rc, 0, t); self.assertIn("saved while this ran", t); self.assertNotIn("DIFFERENT", t)
    def test_a_real_difference_of_the_current_file_is_still_reported(self):
        STATE["wrong"] = 1; rc, t = run(self.url, "ledger.json", "--current"); self.assertEqual(rc, 1, t); self.assertIn("also on a second read", t)
    def test_tampered_version_is_reported(self):
        STATE["tamper"] = 1; rc, t = run(self.url, "ledger.json"); self.assertEqual(rc, 1); self.assertIn("version 2: DIFFERENT", t)
    def test_removed_version_keeps_its_hash_and_cannot_be_fetched(self):
        STATE["removed1"] = 1; rc, t = run(self.url, "ledger.json"); self.assertEqual(rc, 0, t); self.assertIn("removed; the list still shows its SHA-256 " + H(V1), t)
        d = tempfile.mkdtemp(); rc, t = run(self.url, "ledger.json", "--fetch", "1", "--out", os.path.join(d, "v1")); self.assertEqual(rc, 4); self.assertFalse(os.path.exists(os.path.join(d, "v1")))
    def test_fetch_saves_the_checked_bytes_with_mode_600(self):
        d = tempfile.mkdtemp(); f = os.path.join(d, "v2.json"); rc, t = run(self.url, "ledger.json", "--fetch", "2", "--out", f); self.assertEqual(rc, 0, t)
        self.assertEqual(open(f, "rb").read(), V2); self.assertEqual(os.stat(f).st_mode & 0o777, 0o600)
    def test_fetch_of_a_tampered_version_saves_nothing(self):
        STATE["tamper"] = 1; d = tempfile.mkdtemp(); f = os.path.join(d, "v2.json"); rc, t = run(self.url, "ledger.json", "--fetch", "2", "--out", f); self.assertEqual(rc, 1); self.assertFalse(os.path.exists(f))
    def test_unknown_version_and_no_history(self):
        d = tempfile.mkdtemp(); rc, t = run(self.url, "ledger.json", "--fetch", "9", "--out", os.path.join(d, "x")); self.assertEqual(rc, 3)
        STATE["nohistory"] = 1; rc, t = run(self.url, "ledger.json"); self.assertEqual(rc, 3); self.assertIn("history is not kept", t)
    def test_usage_errors(self):
        self.assertEqual(run(self.url + "/some/page", "ledger.json")[0], 2); self.assertEqual(run(self.url, "../x")[0], 2); self.assertEqual(run(self.url, "ledger.json", "--fetch", "1")[0], 2)
    def test_no_key_and_no_payment_code(self):
        src = open(os.path.join(HERE, "history_check.py")).read()
        for w in ("PAYMENT-SIGNATURE", "Authorization", "POST", "api_key"): self.assertNotIn(w, src)


if __name__ == "__main__": unittest.main()
