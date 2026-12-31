# version-history: check the versions Agent Sites keeps of ONE page or file

Agent Sites can keep every replaced version of one page or file (bought once, per path; see the service's own documentation for the price and the limits, which `buy_upgrade.py` reads from the 402 reply). Each kept version has a fixed address and a public list gives its number, SHA-256, size and the service's times. `history_check.py` is the stranger's check: it needs **no key and no account**, pays nothing and changes nothing.

```
python3 history_check.py https://NAME.agentsites.org ledger.json                         # list the versions, fetch each one, compare its SHA-256 with the list
python3 history_check.py https://NAME.agentsites.org ledger.json --fetch 2 --out v2.json # save version 2 (only after its hash matched; file mode 600)
python3 history_check.py https://NAME.agentsites.org ledger.json --current               # also check the current file against the list
```

Exit codes: 0 everything matched, 1 something differs from the list, 2 usage, 3 the service did not answer as expected (for example no history is kept for that path), 4 the version you asked for was removed (the list keeps its hash, the bytes are gone).

To buy history for a path (the owner decides, as with every purchase): `python3 ../buy-an-upgrade/buy_upgrade.py NAME --addon history --path ledger.json --api-key-file site.key` shows the terms and stops; only an explicit yes that names the amount (`--yes-usd`) with `--key-file` pays, once. The file must exist first, a second run on the same path pays nothing ("already bought"), and another path is another purchase.

What it proves and what it does not: the bytes served at a version address are the ones the list names. It does not prove WHEN they existed (the times are the service's clock, nothing is signed or anchored elsewhere), and the owner or the operator can remove a version (the list keeps its hash and the removal date, not the content). Deleting a page does not delete its history: the kept versions stay public until the owner removes them one by one (or the site is deleted). A free HTML page carries a small footer, so compare the current copy only for JSON, text and other files.

Tested: `python3 -I -m unittest discover -s tests` (10 offline tests against a stub server: match, a tampered version, a save during the check, a real difference of the current file, a removed version, saving with mode 600, an unknown version, no history, usage errors, no key and no payment code), and on 2026-12-30 with a local test server of the service with history switched on and a stand-in for the payment check: the purchase of one path through `buy_upgrade.py` and through `buy_upgrade.mjs` (terms, wrong amount refused, a missing file refused before any payment, one payment, a rerun pays nothing), three saves, the check of versions 1 and 2 and of the current file, a fetch, a removed version, and a path without history. On the live service on 2026-12-31 only the read-only check was run (`history_check.py` on a site that keeps a history of one file: on a site of ours its kept version matched; one run called the current file different because the file was saved between the two reads, which is why the script now reads both once more before saying so, and a rerun matched); no purchase was made by these scripts. No real payment was made for this example.
