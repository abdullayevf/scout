"""The whole app behind one ASGI entry point: bot webhook, scheduler tick, admin."""

import logging
import secrets

from fastapi import FastAPI, Header, HTTPException, Request

from apps.api.router_admin import router as admin_router
from apps.bot.main import dp, make_bot
from apps.shared.config import settings
from apps.workers.jobs import run_tick

logging.basicConfig(level=logging.INFO)

app = FastAPI(title="Scout", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(admin_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/bot/webhook")
async def bot_webhook(
    request: Request, x_telegram_bot_api_secret_token: str = Header(default="")
) -> dict[str, bool]:
    _require(settings.telegram_webhook_secret, x_telegram_bot_api_secret_token)
    async with make_bot() as bot:
        await dp.feed_raw_update(bot, await request.json())
    return {"ok": True}


# A plain function, so the blocking jobs run in a worker thread.
@app.post("/jobs/tick")
def jobs_tick(authorization: str = Header(default="")) -> dict:
    _require(settings.cron_secret, authorization.removeprefix("Bearer "))
    return run_tick()


def _require(expected: str, given: str) -> None:
    """Refuse unless the secret matches. An unset secret refuses everyone."""
    if not expected or not secrets.compare_digest(expected.encode(), given.encode()):
        raise HTTPException(status_code=403, detail="Forbidden")
