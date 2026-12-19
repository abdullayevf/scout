# Deployment

Scout runs on free tiers: Vercel Hobby (app), Neon (Postgres), Upstash QStash
(calls `/jobs/tick` every 15 minutes) and the Gemini free tier.

## First deploy

You need a Vercel account, a bot token from [@BotFather](https://t.me/BotFather) and a
Gemini key from [AI Studio](https://aistudio.google.com/apikey). Then run:

```bash
./deploy.sh
```

It logs you in to Vercel, creates the project, adds Neon and QStash from the Vercel
Marketplace, asks for the two keys, generates the other secrets, and deploys. If it stops
halfway, run it again: finished steps are skipped.

Every production build runs `python -m apps.release`, which migrates the database, sets the
Telegram webhook and registers the QStash schedule.

## Check that it works

1. Send `/start` to the bot.
2. Within 15 minutes, open `https://<your-project>.vercel.app/admin` and log in with the
   password `deploy.sh` printed. The **Scrape** page should show `scrape.olx` as ok.

If `scrape.olx` fails with `OlxUnavailable: ... HTTP 403`, OLX is refusing Vercel's servers.
The app is a plain ASGI app (`apps.api.main:app`), so it can move to another host unchanged.

## Later deploys

```bash
./deploy.sh
```

## Free-tier limits

| Limit | Scout's use |
|---|---|
| Vercel: 4 CPU-hours a month | About 2.2 hours for the ticks (measured locally) plus bot traffic |
| Vercel: Hobby is for non-commercial use | Move to a paid plan before charging users |
| QStash: 1,000 messages a day | 96 |
| Gemini: daily request quota, shown in AI Studio | Up to 480 text requests; tune with `ENRICH_PER_TICK` |
| Neon: 1 GB storage, 100 compute-hours a month | Dead listings are purged daily |
