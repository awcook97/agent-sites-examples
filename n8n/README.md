# n8n workflow
`publish-page.json`: Manual Trigger, create account, create site, upload index.html. Import via Workflows > Import from file. Change the site name (`my-n8n-site-123`, in two places). Published by the Agent Sites operator. Store the api_key from the first node if you keep the site; new accounts are limited per IP.


## Tested

Run against the live https://agentsites.org on 2026-12-28 with n8n 1.123.112 (installed with npm, headless, `n8n import:workflow` then `n8n execute --id=...`, diagnostics off).

- Unpatched workflow (only the site name changed to an `ex-n8n-` name): all four nodes ran (Manual Trigger, Create account, Create site, Upload index.html), the execution status was success, and `https://<name>.agentsites.org/` returned the uploaded HTML. The account-creation path was not rate limited. The test site was deleted afterwards.
- A copy with the Create account node removed and a fixed API key in the headers also ran successfully (Manual Trigger, Create site, Upload index.html).
- No changes to the workflow JSON were needed.

Not tested: the n8n editor UI import (Workflows > Import from file), other n8n versions, and repeated runs. A second run with the same site name fails at Create site, so change the name each time.
