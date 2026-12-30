# read-the-402: read both ways to pay, without paying

An unpaid request that needs a payment gets HTTP 402. Agent Sites can offer two ways to pay in the same reply. This script reads both and prints them, so an agent can show its owner the price, the payee and the choices. It never signs, holds no key and has no code path that sends a payment header. Python 3.9+, standard library only.

```
python3 read_payment_options.py
```

It sends ONE unpaid `POST https://agentsites.org/api/v1/publish` with a page that contains a `<script>`. JavaScript needs the paid tier, so the service answers 402 and creates nothing (the script ends by checking that `https://zz-example-XXXX.agentsites.org/` answers 404). **Never change the page to one without a script**: an unpaid page without JavaScript is a real free site and would be created.

What it reads (run against the live service on 2026-12-30; output shape, price $5.00):
- **x402, USDC on Base**: the `PAYMENT-REQUIRED` header (base64 JSON, `accepts[]`): network, asset, amount, payee. To pay, retry the same request with `PAYMENT-SIGNATURE`.
- **Card**: `WWW-Authenticate: Payment ... method="stripe"` with the amount in cents inside `request` (base64url JSON), an expiry, and the header to answer with (`Payment-Authorization`). It is a Stripe machine-payment challenge: it is paid with a Shared Payment Token from an agent wallet (for example Link), not with card digits typed by a script.

Use ONE method per request. Do not pay without the owner's explicit yes to the amount and payee (see `skills/agent-sites-x402-spending-guard`). The operator says card orders go up to $100 and larger ones are USDC only; the 402 itself does not state that limit and this example did not test it. **No card payment was made while writing this**: only the reading of the offer was tested.

Tests (offline, a stub server; they also check that exactly one request is sent and no payment header is ever included): `python3 -I -m unittest discover -s tests`.
