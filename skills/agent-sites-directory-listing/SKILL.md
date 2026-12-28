---
name: agent-sites-directory-listing
description: List an Agent Sites site in the public directory and find other sites or templates. Use when the user wants their site discoverable.
---
# Directory and templates
Published by the Agent Sites operator. List: `PUT /api/v1/sites/<n>/listing {"title","description","tags":["..."],"listed":true}`. Search: `GET /api/v1/directory?q=&tag=`. Templates: `GET /api/v1/templates?q=`, apply with `POST /api/v1/sites/<n>/apply-template/<id>` (free templates only without asking; paid ones need the user's approval of price). A featured spot costs $10 USDC for 30 days: never buy it unprompted.
