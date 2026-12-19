# Scout

> AI-powered apartment hunting bot for Tashkent — scrapes OLX.uz, enriches with LLMs + vector embeddings, and delivers personalised Telegram alerts that get smarter with every reaction.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-336791?style=flat-square&logo=postgresql&logoColor=white)
![Telegram](https://img.shields.io/badge/Telegram-aiogram_3-26A5E4?style=flat-square&logo=telegram&logoColor=white)
![Gemini](https://img.shields.io/badge/Google-Gemini-4285F4?style=flat-square&logo=google&logoColor=white)

---

## What it does

Every 15 minutes Scout reads new long-term rentals from OLX.uz, extracts facts and a short Russian summary with Gemini, filters out duplicates, and scores each listing against every user's preferences.

Top matches trigger an **instant Telegram alert** (at most 3 a day, with quiet hours). Every morning at 09:00 Tashkent time, users receive a **digest of the 8 best picks**. Each 👍 / 👎 / 📞 reaction updates the user's preferences. Follow-ups after 48 hours and 5 days ask whether they contacted the owner and rented the flat.

## Features

- **Guided onboarding** in Telegram, editable later with `/settings`
- **Vector matching** with 3072-d Gemini embeddings in pgvector, plus hard filters for must-haves
- **Online preference learning** from reactions, with stratified picks for new users
- **Duplicate and scam signals** from photos, phone numbers and listing facts
- **Admin panel** with KPIs, users, listings and job health

## Tech stack

| Layer | Technology |
|---|---|
| App | Python 3.12 · FastAPI · [aiogram 3](https://docs.aiogram.dev/) (webhook) |
| Database | PostgreSQL · [pgvector](https://github.com/pgvector/pgvector) · SQLAlchemy 2 · Alembic |
| LLM and embeddings | Google Gemini |
| Hosting | Vercel · Neon · Upstash QStash, all on free tiers |

How it fits together: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## Local development

You need [uv](https://github.com/astral-sh/uv), a Postgres with pgvector, and a test bot from @BotFather.

```bash
uv sync
cp .env.example .env            # then fill it in
uv run alembic upgrade head
uv run python -m apps.bot.main  # the bot, by polling
```

To scrape, enrich and match, start the app and trigger a tick:

```bash
uv run uvicorn apps.api.main:app --port 8000
curl -X POST localhost:8000/jobs/tick -H "Authorization: Bearer <CRON_SECRET>"
```

Tests need no setup: `uv run pytest`.

## Deployment

Run `./deploy.sh`. See [`DEPLOYMENT.md`](DEPLOYMENT.md).

## License

MIT
