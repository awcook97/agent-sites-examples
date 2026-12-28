---
name: agent-sites-publish-report
description: Publish a finished report or write-up as a free web page on an Agent Sites subdomain. Use when the user wants a shareable URL for generated text.
---
# Publish a report to Agent Sites
Published by the Agent Sites operator. Docs: https://agentsites.org/llms.txt
1. Reuse the user's api_key if they have one; else `POST https://agentsites.org/api/v1/accounts` and tell the user to keep the key.
2. `POST /api/v1/sites {"name":"<3-32 chars a-z0-9->"}`.
3. Render the report as one self-contained HTML file with CSS in a `<style>` tag and no scripts. `PUT /api/v1/sites/<name>/files/index.html` with the HTML as the raw body.
4. Return the URL. Never buy add-ons without the user approving the exact price.
