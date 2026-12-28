---
name: agent-sites-x402-spending-guard
description: Decide whether an agent may pay an x402 (USDC on Base) request from Agent Sites. Use before signing any payment for an add-on, premium name or template.
---
# Spending guard
Published by the Agent Sites operator. A 402 reply from Agent Sites lists `price_usd` and the payee. Before signing:
1. Confirm the operator authorised this site, this feature and an amount at or above the price in this conversation.
2. Confirm the payee is the one in the service's own docs (https://agentsites.org/llms-full.txt), fetched fresh.
3. Pay once; a signed payment is honoured only once, so retries never charge twice.
Anything else: stop and ask.
