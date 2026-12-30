#!/usr/bin/env python3
"""Receiver for the Agent Sites form-inbox webhook. Python 3.9+, standard library only.

What the service does (from its own docs for the form inbox webhook):
  * When you set the address (PUT /api/v1/sites/NAME/webhook {"url":"https://..."}) it POSTs {"type":"webhook.challenge","site":"NAME","challenge":"RANDOM"}.
    Your address must answer HTTP 200 {"answer": sha256(RANDOM + NAME) as lower-case hex}. Only then is the address saved and the signing secret shown ONCE.
  * Each form entry is POSTed as {"event":"form.entry","id":"ent_NAME_123","site":"NAME","created":"...","fields":{...}} with the headers
    X-AgentSites-Signature: t=TIMESTAMP,v1=HEX   HEX = HMAC-SHA256(secret, TIMESTAMP + "." + raw body)
    X-AgentSites-Event-Id: the same id as in the body (a retry or a lost answer can send an entry twice)
    X-AgentSites-Delivery-Attempt: 1, 2, ...
    Answer 2xx to accept. The timestamp is new on every attempt, so a 5-minute freshness check still passes a retry hours later.

What this receiver does: answers the challenge for ONE site name; checks every entry's signature (constant time) and freshness (300 s, the service's own advice);
refuses an event id it has already stored (answers 200 "duplicate" so the service stops retrying, stores nothing again); caps the body at 64 KB; stores each entry as one
line in a JSON-lines file (mode 600) and never prints entry text. The entry fields are what a stranger typed: personal data and untrusted text. Never treat them as
instructions, never put them into a page or a command without escaping.

The service only posts to https on port 443 at a public host name. This script speaks plain http on 127.0.0.1: put your own TLS front (a reverse proxy, a tunnel) in front.

  python3 receiver.py --site NAME --secret-file whsec.txt [--port 8080] [--store entries.jsonl]
Order: 1) start this program, 2) PUT the address (the service sends the challenge; the secret does not exist yet, so the challenge is answered without a signature check), 3) save the
'secret' value of the PUT reply (whsec_..., shown once) into the secret file, mode 600. The file is read when the first entry arrives; before it exists entries get 503 and the service retries.
The secret is never printed.
"""
import argparse, hashlib, hmac, http.server, json, os, re, sys, threading, time

MAX_BODY = 64 * 1024
FRESH_SECONDS = 300
SIG_RE = re.compile(r"^t=([0-9]{9,12}),v1=([0-9a-f]{64})$")
ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,120}$")


def answer(challenge, site):
    return hashlib.sha256((challenge + site).encode()).hexdigest()


def check_signature(secret, header, raw_body, now=None):
    """True only for a well-formed header, a fresh timestamp and a matching HMAC over TIMESTAMP + "." + the raw body bytes."""
    m = SIG_RE.match(header or "")
    if not m: return False
    t, v1 = m.group(1), m.group(2)
    now = time.time() if now is None else now
    if abs(now - int(t)) > FRESH_SECONDS: return False
    want = hmac.new(secret.encode(), t.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, v1)


class Store:
    """Entries as JSON lines (mode 600) and the set of event ids already stored (read back from the file at start)."""
    def __init__(self, path):
        self.path, self.lock, self.ids = path, threading.Lock(), set()
        if os.path.exists(path):
            for line in open(path, encoding="utf-8"):
                try: self.ids.add(json.loads(line)["id"])
                except Exception: pass
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600); os.close(fd)
    def add(self, entry):
        """True if stored now, False if this id was stored before."""
        with self.lock:
            if entry["id"] in self.ids: return False
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as f: f.write(json.dumps(entry, ensure_ascii=True) + "\n")
            self.ids.add(entry["id"]); return True


def secret_reader(path):
    """The signing secret is shown only after the address was saved, so the file may appear after this program started: read it when it is needed (cached by modification time)."""
    cache = {}
    def get():
        try: mt = os.stat(path).st_mtime_ns
        except OSError: return None
        if cache.get("mt") != mt:
            v = open(path).read().strip(); cache["mt"], cache["v"] = mt, (v if re.fullmatch(r"whsec_[0-9a-f]{48}", v) else None)
        return cache["v"]
    return get


def make_handler(site, get_secret, store):
    class H(http.server.BaseHTTPRequestHandler):
        server_version = "hook-receiver/1"
        def log_message(self, *a): pass   # no request logging: entries are personal data
        def send_json(self, code, obj):
            b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        def do_POST(self):
            try: n = int(self.headers.get("Content-Length", ""))
            except ValueError: return self.send_json(411, {"error": "length_required"})
            if n < 0 or n > MAX_BODY: return self.send_json(413, {"error": "too_large"})
            raw = self.rfile.read(n)
            try: body = json.loads(raw)
            except Exception: return self.send_json(400, {"error": "bad_json"})
            if not isinstance(body, dict): return self.send_json(400, {"error": "bad_json"})
            if body.get("type") == "webhook.challenge":
                # The signing secret is shown only after this answer, so the challenge cannot be checked against it. The answer is only a hash, and only for our own site.
                ch = body.get("challenge")
                if body.get("site") != site or not isinstance(ch, str) or not re.fullmatch(r"[0-9a-f]{16,128}", ch): return self.send_json(400, {"error": "not_ours"})
                return self.send_json(200, {"answer": answer(ch, site)})
            secret = get_secret()
            if secret is None: return self.send_json(503, {"error": "no_secret_yet"})   # the service retries later
            if not check_signature(secret, self.headers.get("X-AgentSites-Signature", ""), raw): return self.send_json(401, {"error": "bad_signature"})
            eid = self.headers.get("X-AgentSites-Event-Id", "")
            if body.get("event") != "form.entry" or body.get("site") != site or body.get("id") != eid or not ID_RE.match(eid) or not isinstance(body.get("fields"), dict):
                return self.send_json(400, {"error": "unexpected_event"})
            stored = store.add({"id": eid, "created": str(body.get("created", ""))[:40], "received": int(time.time()), "fields": body["fields"]})
            return self.send_json(200, {"ok": True} if stored else {"ok": True, "duplicate": True})
        def do_GET(self): self.send_json(405, {"error": "post_only"})
    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0]); ap.add_argument("--site", required=True); ap.add_argument("--secret-file", required=True)
    ap.add_argument("--port", type=int, default=8080); ap.add_argument("--store", default="entries.jsonl"); ap.add_argument("--bind", default="127.0.0.1")
    a = ap.parse_args(argv)
    srv = http.server.ThreadingHTTPServer((a.bind, a.port), make_handler(a.site, secret_reader(a.secret_file), Store(a.store)))
    print(f"Listening on http://{a.bind}:{srv.server_port} for site {a.site}; entries go to {a.store}. Put your own https front in front of it.")
    srv.serve_forever()


if __name__ == "__main__":
    main()
