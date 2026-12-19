"""Production release step, run by every Vercel production build.

Migrates the database, points Telegram at this deployment, and registers the
scheduler that calls /jobs/tick. Every step is idempotent.
"""

import asyncio
import os

import httpx
from alembic.config import Config

from alembic import command
from apps.bot.main import dp, make_bot
from apps.shared.config import settings

TICK_CRON = "*/15 * * * *"


def main() -> None:
    env = os.getenv("VERCEL_ENV")
    if env is None:
        raise SystemExit(
            "VERCEL_ENV is missing. In the Vercel project, open Environment Variables and "
            "enable access to System Environment Variables, then deploy again."
        )
    if env != "production":
        print("Not a production build: skipping the release step.")
        return
    base_url = f"https://{os.environ['VERCEL_PROJECT_PRODUCTION_URL']}"
    command.upgrade(Config("alembic.ini"), "head")
    asyncio.run(set_webhook(f"{base_url}/bot/webhook"))
    schedule_ticks(f"{base_url}/jobs/tick")
    print(f"Released to {base_url}")


async def set_webhook(url: str) -> None:
    async with make_bot() as bot:
        await bot.set_webhook(
            url=url,
            secret_token=_required("telegram_webhook_secret"),
            allowed_updates=dp.resolve_used_update_types(),
        )


def schedule_ticks(url: str) -> None:
    """Create or update the one QStash schedule; the fixed id prevents duplicates."""
    r = httpx.post(
        f"{settings.qstash_url}/v2/schedules/{url}",
        headers={
            "Authorization": f"Bearer {_required('qstash_token')}",
            "Upstash-Schedule-Id": "jobs-tick",
            "Upstash-Cron": TICK_CRON,
            # The next tick is the retry.
            "Upstash-Retries": "0",
            "Upstash-Forward-Authorization": f"Bearer {_required('cron_secret')}",
        },
        timeout=30.0,
    )
    r.raise_for_status()


def _required(name: str) -> str:
    value = getattr(settings, name)
    if not value:
        raise SystemExit(f"{name.upper()} is not set.")
    return value


if __name__ == "__main__":
    main()
