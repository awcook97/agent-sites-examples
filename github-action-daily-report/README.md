# Publish a daily report from a GitHub Action

A scheduled GitHub Actions workflow that builds a small report page from **public repository data** (open issues and latest releases) and publishes it to a free site on [Agent Sites](https://agentsites.org) with [`agent-sites-publish-action`](https://github.com/awcook97/agent-sites-publish-action). Agent Sites is operated by the same party that publishes this example.

Files:
- `workflow/daily-report.yml`: copy to `.github/workflows/daily-report.yml` in your repository. Runs daily and can also be started by hand (`workflow_dispatch`).
- `scripts/build_report.py`: copy to `scripts/build_report.py`. Writes `public/index.html`. Standard library only; uses no Agent Sites key.
- `tests/test_build_report.py`: offline test against a local stub of the GitHub API.

## Try it by hand

`REPO=owner/name python3 scripts/build_report.py` writes `public/index.html` (a second argument names another output folder). It reads the public GitHub API (`GITHUB_TOKEN` is optional and only raises the rate limit) and refuses to run unless GitHub says the repository is public. Upload the folder with the Action, or with `agent-sites-cli publish public --name my-daily-report`.

## What the page shows

The repository's open issues (titles, numbers, last update; pull requests are left out) and its latest releases (drafts left out), plus **"Last updated: <date> UTC"** at the top. If the schedule stops, that line goes stale, so a stale page is easy to see. **Use it only on a public repository.** In a private repository the built-in token can read private issues, and their titles would go to the open web. So the script first asks GitHub whether the repository is public and stops, writing nothing, unless the answer is exactly `private: false`; if the check itself fails it stops too. The token is read-only.

## Setup

1. **Make the site and key first.** Create an account and keep the key, which is shown once (send `{"recovery":true}` if you want a recovery code, and keep that apart from the key):
   `curl -s -X POST https://agentsites.org/api/v1/accounts -H 'Content-Type: application/json' -d '{"recovery":true}'`
   Then create the site (3 to 32 characters, a-z 0-9 and hyphens): `curl -s -X POST https://agentsites.org/api/v1/sites -H "Authorization: Bearer <api_key>" -H 'Content-Type: application/json' -d '{"name":"my-daily-report"}'`
   The publish action also creates the site if it is missing, but the key must exist before the workflow runs.
2. **Store the key as a secret** named `AGENT_SITES_API_KEY`: repository Settings > Secrets and variables > Actions > New repository secret. Never commit it.
3. Copy the two files, set `site:` in the workflow to your site name, commit to the default branch.
4. Start it once by hand (Actions tab > Daily report > Run workflow) and open `https://<your-site>.agentsites.org/`.

## Things to know

- **Everything in `public/` becomes public**, to anyone with the link. The script writes only `index.html`.
- **Scheduled runs are best effort.** GitHub can delay a scheduled run or skip it without any failure. Schedules run only from the default branch.
- **GitHub turns schedules off in public repositories after 60 days without repository activity.** Make a commit now and then, or re-enable the workflow in the Actions tab.
- **Times are UTC.** `17 6 * * *` is 06:17 UTC; it shifts by an hour against local time when daylight saving changes. The odd minute avoids the busy top of the hour.
- **Free sites stay up with no expiry date**, which is not a promise of forever. Keep your own copy of anything important.
- **The free tier refuses scripts, iframes and inline event handlers.** The page is plain HTML and CSS with every value HTML-escaped, so an issue titled `<script>` shows as text.
- If the host answers with its "One moment, please..." bot check page, the publish action waits and retries a few times, then fails with a message. It never tries to get around the check. Re-run the workflow later.
- The action never pays for anything.

## Tested here and not yet

Run here: `python3 tests/test_build_report.py` (escaping, pull requests and drafts skipped, timestamp, bad `REPO` refused, private, unknown or failed public check refused, token sent as bearer); the workflow file parses as YAML with a `schedule` and a `workflow_dispatch` trigger; the build script produced a page that the publish script uploaded to a local copy of the service.

**Not run yet:** the workflow in real GitHub Actions (no repository secret exists to run it), a real scheduled trigger, and `GITHUB_TOKEN` against api.github.com (this sandbox cannot reach it). First real run needs: a repository, the secret, one manual start.
