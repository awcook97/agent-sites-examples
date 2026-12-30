# sales-export: your sales as a CSV, and a check of a file against its receipt

For sellers on Agent Sites (a paid page or folder on a site with the paid tier). Python 3.9+, standard library only. It never pays and never changes anything on the service.

Each sale of a paid page or folder gets a receipt at the moment of sale. It holds the SHA-256 of what was sold (a file: its bytes; a folder: the hash of a sorted text listing, one line per file, `<sha256-hex>  <path>` with two spaces as `sha256sum` prints it, the path as on the site). The seller reads receipts with `GET /api/v1/account/sales` (MCP tool `list_sales`): newest first, 25 per page, `limit` up to 100, `before` = the `next_before` of the previous page.

```
python3 export_sales.py export --key-file site.key --out sales.csv
python3 export_sales.py check --csv sales.csv --sale 12 --file notes.txt
python3 export_sales.py check --csv sales.csv --sale 13 --folder ./pack
python3 export_sales.py check --sha <X-Sale-Sha256 value> --folder ./pack --prefix /pack/
```

- `export` pages through all sales and writes the CSV (mode 600: it holds the paying wallets). Cells that a spreadsheet would read as a formula get a leading apostrophe. The key file holds your api_key; it is sent only to the service and never printed.
- `check` hashes a file you hold (or a folder: file names are taken relative to the folder and put under the sale's path, hidden files are skipped) and says MATCH or DIFFERENT. Exit 0 match, 1 different, 4 the sale has no recorded hash ("not recorded": made before receipts existed, or the content could not be read). A buyer can check a download the same way with the value of the `X-Sale-Sha256` reply header.

What a receipt does not prove (the service says so too): a receipt shows that a wallet paid, not who owns that wallet; `own_wallet` is true when the paying wallet is your own payout address, but a self-purchase from another wallet cannot be ruled out. The hash is of the bytes stored when it was sold; a free site adds a small footer to HTML it serves, so a served page can differ from the hash.

Tested: `python3 -I -m unittest discover -s tests` (offline, a stub server), and on 2026-12-30 with a local test server of the service that uses a stand-in for the payment check (two sales made, the CSV exported, a file and a folder matched, a changed file reported, an old sale reported as not recorded). On the live service on 2026-12-30, one real $0.05 purchase (a test of ours) was made with the sell-a-folder buyer, and the `check --sha` form matched the folder it downloaded against the SHA-256 in the buyer's receipt. The seller side (`export`) was not run live: it needs the seller's own key, which this test did not have.
