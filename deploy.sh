#!/usr/bin/env bash
# Deploy Scout to Vercel, with Neon Postgres and QStash from its Marketplace.
# The first run sets everything up. Later runs only redeploy. See DEPLOYMENT.md.
set -euo pipefail
cd "$(dirname "$0")"

vercel() { npx -y vercel@latest "$@"; }

vercel whoami >/dev/null 2>&1 || vercel login
[ -f .vercel/project.json ] || vercel link --yes --project scout

existing=$(vercel env ls production 2>/dev/null || true)
has() { grep -qw "$1" <<<"$existing"; }
store() { printf %s "$2" | vercel env add "$1" production --sensitive --yes --force >/dev/null; }

if ! has DATABASE_URL; then
  echo "Database: choose the Free plan and the Frankfurt region. Auth and Realtime are not needed."
  vercel integration add neon --environment production --no-env-pull
fi
if ! has QSTASH_TOKEN; then
  echo "Scheduler: choose QStash, then the Free plan."
  vercel integration add upstash --environment production --no-env-pull
fi

ask() {
  has "$1" && return
  local value=""
  while [ -z "$value" ]; do
    read -rsp "$2 (hidden while you paste): " value
    echo
  done
  store "$1" "$value"
}
ask TELEGRAM_BOT_TOKEN "Bot token from @BotFather"
ask GOOGLE_API_KEY "Gemini API key from https://aistudio.google.com/apikey"

for name in CRON_SECRET TELEGRAM_WEBHOOK_SECRET; do
  has "$name" || store "$name" "$(openssl rand -hex 32)"
done
if ! has ADMIN_TOKEN; then
  admin_token=$(openssl rand -hex 16)
  store ADMIN_TOKEN "$admin_token"
  echo "Admin page password, shown only once: $admin_token"
fi

vercel deploy --prod --yes
echo "Deployed. Within 15 minutes /admin/scrape should show scrape.olx as ok."
