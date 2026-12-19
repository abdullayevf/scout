"""Dispatcher wiring. Production feeds it from the webhook in apps/api/main.py.

Run `python -m apps.bot.main` for local development: it polls Telegram, so no
public URL is needed. Use a separate test bot, because polling removes the
bot's webhook.
"""

import asyncio
import logging
from contextlib import suppress

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.types import ErrorEvent

from apps.bot.handlers import commands, kpi_callbacks, match_callbacks, onboarding
from apps.bot.handlers import settings as settings_handler
from apps.bot.storage import PostgresStorage
from apps.shared.config import settings

log = logging.getLogger(__name__)

dp = Dispatcher(storage=PostgresStorage())

dp.include_router(onboarding.router)
dp.include_router(settings_handler.router)
dp.include_router(commands.router)
dp.include_router(match_callbacks.router)
dp.include_router(kpi_callbacks.router)


def make_bot() -> Bot:
    """A fresh Bot. Use it as `async with`: its HTTP session belongs to one event loop."""
    return Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )


@dp.error()
async def on_error(event: ErrorEvent, bot: Bot) -> None:
    """Last-resort handler so an unhandled exception never leaves the user
    in silence (the #1 reported cause of '/start does nothing')."""
    log.exception("Unhandled update error", exc_info=event.exception)
    upd = event.update
    chat_id = None
    if upd.message:
        chat_id = upd.message.chat.id
    elif upd.callback_query and upd.callback_query.message:
        chat_id = upd.callback_query.message.chat.id
    if chat_id is not None:
        with suppress(Exception):
            await bot.send_message(
                chat_id,
                "⚠️ Что-то пошло не так. Попробуй ещё раз или набери /start",
            )


async def _poll() -> None:
    async with make_bot() as bot:
        await bot.delete_webhook()
        await dp.start_polling(bot)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_poll())
