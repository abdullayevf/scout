from unittest.mock import AsyncMock, patch

import pytest
import respx
from httpx import Response

from apps import release
from apps.shared.config import settings

SCHEDULE_URL = "https://qstash.upstash.io/v2/schedules/https://scout.test/jobs/tick"


@respx.mock
def test_production_release_migrates_then_wires_telegram_and_the_scheduler(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "production")
    monkeypatch.setenv("VERCEL_PROJECT_PRODUCTION_URL", "scout.test")
    monkeypatch.setattr(settings, "qstash_token", "q-token")
    route = respx.post(SCHEDULE_URL).mock(return_value=Response(201, json={}))
    with (
        patch("apps.release.command.upgrade") as upgrade,
        patch("aiogram.client.bot.Bot.__call__", new_callable=AsyncMock) as call,
    ):
        release.main()

    assert upgrade.call_args.args[1] == "head"
    webhook = call.call_args.args[0]
    assert webhook.url == "https://scout.test/bot/webhook"
    assert webhook.secret_token == "test-webhook"
    assert set(webhook.allowed_updates) == {"message", "callback_query"}
    headers = route.calls.last.request.headers
    assert headers["Authorization"] == "Bearer q-token"
    assert headers["Upstash-Forward-Authorization"] == "Bearer test-cron"
    assert headers["Upstash-Cron"] == "*/15 * * * *"


def test_preview_builds_touch_nothing(monkeypatch):
    monkeypatch.setenv("VERCEL_ENV", "preview")
    with patch("apps.release.command.upgrade") as upgrade:
        release.main()
    upgrade.assert_not_called()


def test_missing_secret_fails_the_build(monkeypatch):
    monkeypatch.setattr(settings, "qstash_token", "")
    with pytest.raises(SystemExit, match="QSTASH_TOKEN"):
        release.schedule_ticks("https://scout.test/jobs/tick")


def test_hidden_system_variables_fail_the_build_instead_of_skipping(monkeypatch):
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    with pytest.raises(SystemExit, match="System Environment Variables"):
        release.main()
