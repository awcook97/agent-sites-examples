---
name: agent-sites-x402-spending-guard
description: Decide whether an agent may pay a 402 request from Agent Sites, in USDC on Base (x402) or by card (Stripe machine payments). Use before signing or authorising any payment for an add-on, premium name or template.
---
# Spending guard
Published by the Agent Sites operator. A 402 reply from Agent Sites lists `price_usd` and the payee, and it can offer two ways to pay: x402 (USDC on Base, `PAYMENT-REQUIRED` header, answer with `PAYMENT-SIGNATURE`) and a card (`WWW-Authenticate: Payment`, answer with `Payment-Authorization`). Pay with ONE method per request. Before signing or authorising either:
1. Confirm the operator authorised this site, this feature and an amount at or above the price in this conversation.
2. Confirm the payee is the one in the service's own docs (https://agentsites.org/llms-full.txt), fetched fresh.
3. Pay once; a signed payment (or the same card credential) is honoured only once, so retries never charge twice.
Anything else: stop and ask.
