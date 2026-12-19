from unittest.mock import AsyncMock, patch

import pytest
from fastapi.testclient import TestClient

from apps.api.main import app
from apps.shared.config import settings

client = TestClient(app)
UPDATE = {
    "update_id": 1,
    "message": {
        "message_id": 1,
        "date": 1,
        "chat": {"id": 5, "type": "private"},
        "from": {"id": 5, "is_bot": False, "first_name": "T"},
        "text": "/start",
        "entities": [{"type": "bot_command", "offset": 0, "length": 6}],
    },
}


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_webhook_runs_the_bot_for_a_signed_update(engine):
    with patch("aiogram.client.bot.Bot.__call__", new_callable=AsyncMock) as call:
        r = client.post(
            "/bot/webhook", json=UPDATE, headers={"X-Telegram-Bot-Api-Secret-Token": "test-webhook"}
        )
    assert r.status_code == 200
    (method,) = [c.args[0] for c in call.call_args_list]
    assert method.chat_id == 5
    assert "Scout" in method.text


def test_tick_runs_with_the_cron_secret():
    with patch("apps.api.main.run_tick", return_value={"scrape.olx": {}}) as tick:
        r = client.post("/jobs/tick", headers={"Authorization": "Bearer test-cron"})
    assert r.json() == {"scrape.olx": {}}
    tick.assert_called_once_with()


@pytest.mark.parametrize("path", ["/bot/webhook", "/jobs/tick"])
def test_unsigned_calls_are_refused(path):
    assert client.post(path, json=UPDATE).status_code == 403


@pytest.mark.parametrize(
    ("path", "setting"),
    [("/bot/webhook", "telegram_webhook_secret"), ("/jobs/tick", "cron_secret")],
)
def test_an_unset_secret_refuses_everyone(path, setting, monkeypatch):
    monkeypatch.setattr(settings, setting, "")
    headers = {"Authorization": "Bearer ", "X-Telegram-Bot-Api-Secret-Token": ""}
    assert client.post(path, json=UPDATE, headers=headers).status_code == 403


def test_admin_job_table_renders(engine):
    client.cookies.set("admin_session", "test-admin")
    assert "Jobs" in client.get("/admin/scrape").text
