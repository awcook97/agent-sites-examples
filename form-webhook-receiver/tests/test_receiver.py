import hashlib, hmac, json, os, stat, sys, tempfile, threading, time, unittest, urllib.error, urllib.request
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import receiver as r

SECRET = "whsec_" + "ab12" * 12
SITE = "my-site"


def sign(body, t=None, secret=SECRET):
    t = str(int(time.time()) if t is None else t)
    return "t=%s,v1=%s" % (t, hmac.new(secret.encode(), t.encode() + b"." + body, hashlib.sha256).hexdigest())


def entry(i=1, **kw):
    d = {"event": "form.entry", "id": "ent_%s_%d" % (SITE, i), "site": SITE, "created": "2026-12-30T10:00:00Z", "fields": {"name": "Ann", "message": "hello <b>there</b>"}}; d.update(kw); return d


class T(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(); self.store = os.path.join(self.d, "e.jsonl"); st = r.Store(self.store)
        self.srv = r.http.server.ThreadingHTTPServer(("127.0.0.1", 0), r.make_handler(SITE, lambda: SECRET, st)); threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d/hook" % self.srv.server_port
    def tearDown(self): self.srv.shutdown()
    def post(self, body, headers=None):
        raw = body if isinstance(body, bytes) else json.dumps(body).encode(); h = {"Content-Type": "application/json"}; h.update(headers or {})
        try: x = urllib.request.urlopen(urllib.request.Request(self.url, data=raw, headers=h, method="POST"), timeout=10)
        except urllib.error.HTTPError as e: x = e
        return x.status, json.loads(x.read() or b"{}")
    def entries(self): return [json.loads(l) for l in open(self.store)] if os.path.exists(self.store) else []
    def good(self, i=1, **kw):
        raw = json.dumps(entry(i, **kw)).encode(); return self.post(raw, {"X-AgentSites-Signature": sign(raw), "X-AgentSites-Event-Id": entry(i, **kw)["id"]})

    def test_challenge_answer_is_sha256_of_challenge_plus_site(self):
        ch = "0123456789abcdef0123456789abcdef"; s, j = self.post({"type": "webhook.challenge", "site": SITE, "challenge": ch})
        self.assertEqual((s, j["answer"]), (200, hashlib.sha256((ch + SITE).encode()).hexdigest()))
    def test_challenge_for_another_site_or_odd_challenge_is_refused(self):
        self.assertEqual(self.post({"type": "webhook.challenge", "site": "other", "challenge": "0123456789abcdef"})[0], 400)
        self.assertEqual(self.post({"type": "webhook.challenge", "site": SITE, "challenge": "../x"})[0], 400)
    def test_good_entry_is_stored_once_and_the_file_is_private(self):
        self.assertEqual(self.good()[0], 200); e = self.entries(); self.assertEqual(len(e), 1); self.assertEqual(e[0]["fields"]["name"], "Ann")
        self.assertEqual(stat.S_IMODE(os.stat(self.store).st_mode), 0o600)
    def test_retry_of_the_same_event_is_not_stored_twice(self):
        self.good(); s, j = self.good(); self.assertEqual((s, j.get("duplicate")), (200, True)); self.assertEqual(len(self.entries()), 1)
    def test_bad_signature_changed_body_and_wrong_secret(self):
        raw = json.dumps(entry()).encode(); h = {"X-AgentSites-Event-Id": entry()["id"]}
        self.assertEqual(self.post(raw, dict(h, **{"X-AgentSites-Signature": sign(raw, secret="whsec_" + "00" * 24)}))[0], 401)
        self.assertEqual(self.post(raw + b" ", dict(h, **{"X-AgentSites-Signature": sign(raw)}))[0], 401)   # one byte more than what was signed
        self.assertEqual(self.post(raw, h)[0], 401); self.assertEqual(self.post(raw, dict(h, **{"X-AgentSites-Signature": "garbage"}))[0], 401)
        self.assertEqual(self.entries(), [])
    def test_old_and_far_future_timestamps_are_refused_but_a_fresh_retry_passes(self):
        raw = json.dumps(entry()).encode(); h = {"X-AgentSites-Event-Id": entry()["id"]}
        for t in (time.time() - 400, time.time() + 400): self.assertEqual(self.post(raw, dict(h, **{"X-AgentSites-Signature": sign(raw, t=int(t))}))[0], 401)
        self.assertEqual(self.post(raw, dict(h, **{"X-AgentSites-Signature": sign(raw, t=int(time.time() - 200))}))[0], 200)
    def test_event_id_must_match_the_body_and_site_must_be_ours(self):
        raw = json.dumps(entry()).encode(); self.assertEqual(self.post(raw, {"X-AgentSites-Signature": sign(raw), "X-AgentSites-Event-Id": "ent_other_9"})[0], 400)
        self.assertEqual(self.good(2, site="other")[0], 400); self.assertEqual(self.entries(), [])
    def test_too_large_body(self):
        self.assertEqual(self.post(b"{" + b" " * (r.MAX_BODY + 10) + b"}")[0], 413)
    def test_stored_ids_survive_a_restart(self):
        self.good(); st = r.Store(self.store); self.assertFalse(st.add({"id": entry()["id"], "fields": {}}))
    def test_secret_file_may_appear_later(self):
        f = os.path.join(self.d, 'sec'); g = r.secret_reader(f); self.assertIsNone(g()); open(f, 'w').write(SECRET + '\n'); self.assertEqual(g(), SECRET)
        open(f, 'w').write('junk'); os.utime(f, (time.time() + 5, time.time() + 5)); self.assertIsNone(g())
    def test_entry_before_the_secret_exists_gets_503(self):
        srv = r.http.server.ThreadingHTTPServer(('127.0.0.1', 0), r.make_handler(SITE, lambda: None, r.Store(os.path.join(self.d, 'x.jsonl')))); threading.Thread(target=srv.serve_forever, daemon=True).start(); self.url = 'http://127.0.0.1:%d/hook' % srv.server_port
        self.assertEqual(self.good()[0], 503); srv.shutdown()
    def test_check_signature_unit(self):
        raw = b'{"a":1}'; self.assertTrue(r.check_signature(SECRET, sign(raw), raw)); self.assertFalse(r.check_signature(SECRET, sign(raw).replace("v1=", "v1=0"), raw)); self.assertFalse(r.check_signature(SECRET, None, raw))


if __name__ == "__main__": unittest.main()
