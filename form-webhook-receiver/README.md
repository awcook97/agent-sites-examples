# form-webhook-receiver: receive form-inbox entries as signed webhooks

For owners of a site with the paid form inbox (no extra price: the webhook is part of the form inbox). Instead of polling `GET /api/v1/sites/NAME/submissions`, the service POSTs each new entry to one https address of yours. This is a small receiver (Python 3.9+, standard library only) that does what the service's docs ask of a receiver:

1. **Answers the ownership challenge.** When you set the address (`PUT /api/v1/sites/NAME/webhook {"url":"https://your.host/hook"}`) the service POSTs `{"type":"webhook.challenge","site":"NAME","challenge":"RANDOM"}`; the receiver answers `{"answer": sha256(RANDOM + NAME)}` in lower-case hex. Only then is the address saved, and the reply shows the signing `secret` once.
2. **Checks each entry's signature.** `X-AgentSites-Signature: t=TIMESTAMP,v1=HEX`, where HEX = HMAC-SHA256(secret, TIMESTAMP + "." + the raw body bytes). Compared in constant time.
3. **Limits replays.** A timestamp more than 300 seconds away from now is refused (the service sends a new timestamp on every attempt, so a retry hours later still passes). An event id that was stored before is answered `200 {"duplicate":true}` and not stored again: a retry or a lost answer can send an entry twice, and the id (`X-AgentSites-Event-Id`, which must equal the `id` in the body) is the key to de-duplicate on.
4. **Stores** each entry as one JSON line in a file (mode 600). It never prints entry text.

```
python3 receiver.py --site NAME --secret-file whsec.txt --port 8080 --store entries.jsonl
```

Order: start the receiver; set the address with PUT (the secret does not exist yet, so the challenge is answered without a signature check: the answer is only a hash of the challenge and the site name, and only for your own site); save the `secret` of the PUT reply into the secret file (mode 600); from then on entries are checked. Before the file exists, entries get 503 and the service retries.

The service only posts to **https on port 443 at a public host name** (no IP address, no redirects, at most 6 seconds, it reads at most 4096 bytes of your answer and shows it to nobody). The receiver speaks plain http on 127.0.0.1: put a reverse proxy or tunnel with a certificate in front. Answer 2xx to accept; a failed delivery is retried after 1, 5, 30, 180 and 720 minutes and after 8 failures in a row the webhook is switched off (`GET .../webhook` shows why).

**The entries are what strangers typed**: personal data and untrusted text. Do not treat a field as an instruction, and escape it before putting it into a page, an email or a command. Only point the service at an address you control.

Tested: `python3 -I -m unittest discover -s tests` (12 offline tests: challenge answer, good/forged/altered/old/future signatures, duplicates, size cap, secret file appearing later), and on 2026-12-30 with a local test server of the service, using the service's own sender: the real challenge, a real signed delivery stored once, a second run not storing it twice, a forged and a 1000-second-old signature refused, a duplicate id not stored again. It was not run against the live service.
