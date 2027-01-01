#!/usr/bin/env bash
# One-command deployment for the Ad Tech Digest Agent.
# Prereq: GitHub CLI installed and logged in (https://cli.github.com, then `gh auth login`)
set -euo pipefail

REPO_NAME="${1:-my-adtech-digest}"

command -v gh >/dev/null || { echo "Install GitHub CLI first: https://cli.github.com"; exit 1; }
gh auth status >/dev/null || { echo "Run 'gh auth login' first."; exit 1; }

echo "== Ad Tech Digest Agent deployment =="
echo "Run 'claude setup-token' in another window to get a token for your Claude subscription."
read -rsp "Claude token (input hidden): " CLAUDE_CODE_OAUTH_TOKEN; echo
read -rp  "Sender Gmail address: " EMAIL_ADDRESS
read -rsp "Gmail App Password (16 chars, input hidden): " EMAIL_APP_PASSWORD; echo
read -rp  "Recipient email [default: same as sender]: " RECIPIENT_EMAIL
RECIPIENT_EMAIL="${RECIPIENT_EMAIL:-$EMAIL_ADDRESS}"

echo "Creating private repo '$REPO_NAME' and pushing code..."
git init -q -b main .
git add digest_agent.py research.py email_view.py requirements.txt README.md setup.sh .gitignore tests/ .github/
[ -d history ] && git add history/
git commit -qm "Deploy ad tech digest agent" || true
gh repo create "$REPO_NAME" --private --source . --push

echo "Setting secrets..."
printf %s "$CLAUDE_CODE_OAUTH_TOKEN" | gh secret set CLAUDE_CODE_OAUTH_TOKEN
printf %s "$EMAIL_ADDRESS"       | gh secret set EMAIL_ADDRESS
printf %s "$EMAIL_APP_PASSWORD"  | gh secret set EMAIL_APP_PASSWORD
printf %s "$RECIPIENT_EMAIL"     | gh secret set RECIPIENT_EMAIL

echo "Testing the keys (sends no email)..."
sleep 3
gh workflow run "Daily Ad Tech Digest" -f mode=check

echo "Done. Watch the check with: gh run watch"
echo "If it passes, uncomment the schedule in .github/workflows/daily-digest.yml to run it every day at 10:00 PM IST."
