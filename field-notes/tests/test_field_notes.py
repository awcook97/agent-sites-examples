#!/usr/bin/env python3
"""Tests add_note.py and add_note.mjs against each other. Offline: a stub of the files API (ETag, If-Match,
If-None-Match, 412) runs on 127.0.0.1. Run: python3 -I tests/test_field_notes.py   (needs node 18+)
This does not touch agentsites.org."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = [sys.executable, "-I", os.path.join(HERE, "add_note.py")]
JS = ["node", os.path.join(HERE, "add_note.mjs")]
TEMPLATE = os.path.join(HERE, "template")
LOCK = threading.Lock()
FILES, HOOK = {}, {"before_put": None}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def _name(self): return self.path.split("/files/", 1)[1]
    def do_GET(self):
        with LOCK:
            f = FILES.get(self._name())
            self._send(200, {"content": f[0], "etag": f[1]}) if f else self._send(404, {"error": "not_found"})
    def do_PUT(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        with LOCK:
            n = self._name(); cur = FILES.get(n)
            if HOOK["before_put"] and n == "notes.json":
                hook, HOOK["before_put"] = HOOK["before_put"], None; hook()   # another writer gets in first, once
                cur = FILES.get(n)
            im, inm = self.headers.get("If-Match"), self.headers.get("If-None-Match")
            if (im and (not cur or cur[1] != im)) or (inm == "*" and cur) or (not im and not inm):
                return self._send(412, {"error": "precondition_failed"})
            FILES[n] = (body, '"' + hashlib.sha256(body.encode()).hexdigest()[:16] + '"')
            self._send(200 if cur else 201, {"ok": True})


def seed(site):
    FILES.clear()
    for n in ("notes.json", "index.html"):
        t = open(os.path.join(TEMPLATE, n)).read().replace("YOUR-SITE", site)
        FILES[n] = (t, '"' + hashlib.sha256(t.encode()).hexdigest()[:16] + '"')


def run(cmd, args, env=None, check=True):
    e = dict(os.environ, AGENT_SITES_KEY="k", **(env or {}))
    p = subprocess.run(cmd + args, capture_output=True, text=True, env=e, timeout=60)
    if check and p.returncode: raise SystemExit(f"FAILED {cmd[-1]} {args}\n{p.stdout}\n{p.stderr}")
    return p


def entries():
    return [e["id"] for e in json.loads(FILES["notes.json"][0])["entries"]]


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    api = {"AGENT_SITES_API": f"http://127.0.0.1:{srv.server_address[1]}"}
    page = ["--page-title", "Field notes", "--page-description", "What I measured.", "--page-method", "I ran it daily.", "--page-method", "Not checked: mobile."]
    mk = lambda i, t="Note": ["--site", "demo", "--id", i, "--date", "2027-01-0" + i[-1], "--title", f"{t} {i}", "--body", "Para one & <b>two</b>.", "--body", "See https://agentsites.org/docs."]
    tmp = tempfile.mkdtemp()
    try:
        # 1. both languages produce byte-identical files from the same steps, in either order (local mode, no network)
        out = {}
        for name, order in (("pj", (PY, JS)), ("jp", (JS, PY)), ("pp", (PY, PY))):
            d = os.path.join(tmp, name); shutil.copytree(TEMPLATE, d)
            for f in ("notes.json", "index.html"):
                p = os.path.join(d, f); t = open(p).read().replace("YOUR-SITE", "demo"); open(p, "w").write(t)
            run(order[0], ["--local", d, *page, *mk("note1")]); run(order[1], ["--local", d, *mk("note2", "Other")])
            out[name] = {f: open(os.path.join(d, f)).read() for f in ("notes.json", "index.html")}
        assert out["pj"] == out["jp"] == out["pp"], "python and node outputs differ"
        assert "Sample entry" not in out["pj"]["notes.json"] and "&lt;b&gt;two&lt;/b&gt;" in out["pj"]["index.html"], "sample removed, text escaped"
        print("ok  same output from python and node, in any order, text escaped, sample removed")

        # 2. repeat run writes nothing; same id with different text is refused
        for cmd in (PY, JS):
            seed("demo"); run(cmd, [*page, *mk("note1")], api)
            before = dict(FILES); p = run(cmd, mk("note1"), api); assert "already present" in p.stdout and dict(FILES) == before
            bad = mk("note1"); bad[bad.index("--body") + 1] = "Different."; assert run(cmd, bad, api, check=False).returncode == 1 and dict(FILES) == before
        print("ok  repeat writes nothing; same id with new text refused (both)")

        # 3. someone else changes notes.json between our read and our write: we get 412, re-read and keep their entry
        for cmd in (PY, JS):
            seed("demo"); run(cmd, [*page, *mk("note1")], api)
            def theirs():
                d = json.loads(FILES["notes.json"][0]); d["entries"].insert(0, {"id": "theirs9", "date": "2027-01-09", "title": "Theirs", "body": ["Not mine."]})
                t = json.dumps(d, indent=2) + "\n"; FILES["notes.json"] = (t, '"theirs"')
            HOOK["before_put"] = theirs
            p = run(cmd, mk("note2"), api, {}); 
            assert "re-reading" in p.stderr, p.stderr
            assert set(entries()) == {"theirs9", "note1", "note2"}, entries()
            assert "Not mine." in FILES["notes.json"][0]
        print("ok  412 retried; the other writer's entry is kept (both)")

        # 4. python and node run at the same time, five entries each: nothing is lost
        seed("demo"); run(PY, ["--site", "demo", *page], api)
        procs = [subprocess.Popen((PY if i % 2 else JS) + ["--site", "demo", "--id", f"x{i}", "--date", "2027-02-01", "--title", f"T{i}", "--body", f"b{i}"],
                                  env=dict(os.environ, AGENT_SITES_KEY="k", **api), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for i in range(10)]
        res = [(p.wait(timeout=120), p.stderr.read()) for p in procs]
        gave_up = {f"x{i}" for i, (c, _) in enumerate(res) if c == 1}      # exit 1: nothing was written
        saved = {f"x{i}" for i, (c, _) in enumerate(res) if c in (0, 2)}   # exit 0: saved and page current; exit 2: saved, page rebuild failed after 10 tries
        other = [r for r in res if r[0] not in (0, 1, 2)]
        ids = set(entries()); got = {f"x{i}" for i in range(10)} & ids
        print(f"    {len(got)} of 10 entries present; {len(gave_up)} runs gave up (exit code 1 after 5 conflicts, nothing written); {len(saved) - len([r for r in res if r[0] == 0])} saved but page not rebuilt (exit 2)")
        assert not other, other
        assert got == saved, f"saved but missing: {sorted(saved - got)}; gave up but present: {sorted(gave_up & got)}"   # no entry may be lost, and a run that gave up must not have written
        assert not [r for r in res if r[0] == 2], "the page could not be rebuilt by a run"
        for i in got: assert f'id="{i}"' in FILES["index.html"][0], "page lost an entry"
        print("ok  every entry that reported success is in notes.json and on the page")
    finally:
        srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    print("all field-notes tests passed")


if __name__ == "__main__": main()
