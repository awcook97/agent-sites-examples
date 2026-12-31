# buy-an-upgrade

An agent that needs more for its own site (the JavaScript tier, extra pages, a form inbox, a data store ...) should not just pay. `buy_upgrade.py` (Python 3.9+) and `buy_upgrade.mjs` (Node 18+) do it the honest way:

1. **Read the terms** with an unsigned request. Nothing is paid.
2. **Show them to the owner** (what, how much, to which payee, until when) and **stop** (exit 10).
3. **Wait for an explicit yes that names the amount.** The owner's answer is passed as `--yes-usd 5.00`; it must equal the price shown, or the script refuses (exit 2).
4. **Pay exactly that amount in ONE payment** with the official, unmodified x402 client (the client's own limit is set to the approved amount, and a second check runs right before signing).
5. **Save a receipt** (`./receipts/.upgrade-SITE-ADDON.json`, mode 600) with the amount, the transaction and the **end date** the service reports.
6. Optionally **upload the new pages** (`--upload DIR`) and report.

```
pip install "x402[requests]" eth-account            # Node: npm install @x402/fetch @x402/evm viem
python3 buy_upgrade.py my-site --addon javascript --api-key-file site.key                        # terms for the owner, exit 10, pays nothing
python3 buy_upgrade.py my-site --addon javascript --api-key-file site.key --key-file wallet.key --yes-usd 5.00
python3 buy_upgrade.py my-site --addon pages --pages 2 --api-key-file site.key --key-file wallet.key --yes-usd 2.00 --upload ./new-pages   # when the service offers extra pages
python3 buy_upgrade.py my-site --addon history --path ledger.json --api-key-file site.key                  # version history for ONE page or file: terms for the owner, exit 10, pays nothing
python3 buy_upgrade.py my-site --addon javascript --api-key-file site.key --check-renewal         # cron: exit 10 = renewal due within 30 days
```

`--api-key-file` is the site's api key, `--key-file` the private key of the wallet that pays (use one that holds only what you are willing to spend). Neither is ever printed. `--addon`: javascript, forms, data, private, analytics, pro, pages, history (needs `--path FILE`: history is bought per path, one payment, no end date, so there is nothing to renew; the receipt file is named per path; if the path already has history the script says so and pays nothing). Base mainnet is the default; `--network eip155:84532` is Base Sepolia.

**Renewals.** `--check-renewal` reads the service's end date and exits 10 with "RENEWAL DUE" when it is 30 days away or past, 0 when nothing is due. It pays nothing: the owner is asked the same way, and the renewal is the same command with `--yes-usd`. A receipt that shows more than 30 days left makes a plain rerun do nothing (`--again` adds time on purpose).

**When something goes wrong** (exit codes: 0 done, 1 error, 2 refused/amount differs, 3 some files not uploaded, 4 stopped, 10 owner must decide):
- *Connection dropped after the payment was signed.* The signed payment is saved before it can leave the machine. A rerun first asks the service whether the end date moved (then it is done, nothing is paid again), else it repeats the SAME signed payment (the service never charges one signature twice). If the service refuses it, the script reads the token contract (`authorizationState`) and waits until the old signature has expired before it will ever sign a new one; if the chain cannot be read it stops (exit 4).
- *A page beyond the free page.* The service answers 403 `page_limit` with its own options: the script prints them unchanged, pays nothing and exits 4. Extra pages need the owner's yes and their own wallet.
- *Two payments, wrong network or token, several payment options:* refused before anything is signed.
- *HTTP 402 `payment_invalid` with reason `resource_is_another_item`:* the signed payment names a different address than the one it was sent to. The service refuses it before settling, nothing is charged, and the script says which two addresses differ. Request the address you want to buy, read its 402 and sign that one.

**What was tested:** `tests/` runs offline against a stub (the paths that never pay). The full flow (JavaScript tier $5, forms, data store, renewals, dropped connections, extra pages) was run against a local copy of the service with a stand-in payment service and a stand-in for the extra-pages service, not against the live service and not with real money. The extra-pages route (`POST /api/v1/sites/NAME/buy/pages`) is not live yet. Payments cannot be reversed.

## The Idempotency-Key (if you write your own buyer)
After a dropped connection the service returns your access for the SAME signed payment only together with the SAME secret `Idempotency-Key`. Make the key for each payment from your operating system's secure random generator (Python `secrets.token_urlsafe(32)`, Node `crypto.randomBytes(32).toString("base64url")`: 43 characters of A-Za-z0-9_-; the service accepts 32 to 128), BEFORE you pay, and save it with the signed payment in a file only you can read. Never build it from anything public: the payment's nonce, your wallet, a transaction hash, a counter or the time. The signature and nonce are public on the chain; the key is the only secret that proves the payment is yours. Without a valid key a repeat gets no access.
