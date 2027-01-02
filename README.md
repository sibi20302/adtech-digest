# Programmatic Ad Tech Daily Digest Agent

Emails an in-depth programmatic ad tech digest. Built to run every day at 10:00 PM IST.

## How it works

1. **Collect:** reads 12 trade-press RSS feeds (AdExchanger, Digiday, ExchangeWire and others).
2. **Filter:** drops anything already sent, using `history/sent_articles.json`.
3. **Choose:** an LLM picks 5 to 7 stories.
4. **Research:** for each one, reads the full article, up to 2 documents it links to (such as a press release) and other outlets' coverage, up to 4 sources in all.
5. **Write:** an LLM writes each story from those sources only.
6. **Check:** code, not the model, enforces the rules below. A failed draft goes back once, then the story is dropped.
7. **Send:** emails the digest, then records what was sent.
8. **Alert:** if a run fails, the owner gets an email with the reason. Subscribers never do.

### Rules enforced in code

- Aims for 5 to 7 stories and sends with as few as 3. No topic twice, except product launches ("Market Research"). It looks for 2 launches, but a day without any still sends
- Links, outlets and dates come from the feed, so the model cannot invent a source
- Any number of two or more digits must appear in a source
- Highlighted figures and chart bars need an exact quote that contains the figure. Without one they are dropped
- No story is sent twice within 90 days

These checks catch invented numbers. They do not prove that the analysis, or the way a correct number is described, is right.

## Setup

Quickest: download this repo as a ZIP (not a clone), unzip it and run `bash setup.sh`. It makes a private repo of your own and asks for the keys.

By hand: add these under **Settings > Secrets and variables > Actions**.

| Secret | Value |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | Runs on a Claude subscription. Make it with `claude setup-token`. Lasts a year |
| `EMAIL_ADDRESS` | Gmail address that sends the digest |
| `EMAIL_APP_PASSWORD` | Gmail App Password (https://myaccount.google.com/apppasswords) |
| `RECIPIENT_EMAIL` | One or more recipients, comma-separated |
| `ALERT_EMAIL` | Optional. Where failure alerts go. Default: `EMAIL_ADDRESS` |

**Claude subscription:** a token counts against the plan's usage limits, not API billing. While it is set, no other key is used. If usage credits are turned on for the plan, runs past its limits can cost extra.

**FastRouter instead:** set `FAST_ROUTER_API_KEY`. It must not be limited to fixed IP addresses, because GitHub's change.

**Using another provider:** any OpenAI-compatible endpoint works. Set all three: secret `LLM_API_KEY`, and variables `LLM_API_URL` (full chat completions URL) and `LLM_MODELS` (comma-separated, best first).

## Run it

The daily schedule is off in this copy. After `check` passes, uncomment the two `schedule` lines in `.github/workflows/daily-digest.yml`.

Use a private repo for a live digest. Each full run commits its history and log.

**Actions > Daily Ad Tech Digest > Run workflow**, then pick a mode:

| Mode | What it does |
|---|---|
| `check` | Tests the LLM key and Gmail login. Sends nothing |
| `dry-run` | Builds a digest and attaches a preview. Sends nothing |
| `test` | Full run, emails only `EMAIL_ADDRESS` |
| `send` | Full run, emails every recipient |

Locally: `python digest_agent.py --check` or `--dry-run`.

Tests need no keys or network: `pip install -r requirements.txt pytest && python -m pytest`
