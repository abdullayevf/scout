from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey

from apps.bot.states import Onboarding
from apps.bot.storage import PostgresStorage


def _ctx(user_id: int) -> FSMContext:
    key = StorageKey(bot_id=1, chat_id=user_id, user_id=user_id)
    return FSMContext(storage=PostgresStorage(), key=key)


async def test_dialog_survives_a_new_process_and_stays_per_user(engine):
    await _ctx(1).set_state(Onboarding.budget)
    await _ctx(1).update_data(areas=["Yunusabad"], rooms=None)
    await _ctx(1).update_data(rooms=2)

    assert await _ctx(1).get_state() == Onboarding.budget.state
    assert await _ctx(1).get_data() == {"areas": ["Yunusabad"], "rooms": 2}
    assert await _ctx(2).get_state() is None
    assert await _ctx(2).get_data() == {}

    await _ctx(1).clear()
    assert await _ctx(1).get_state() is None
    assert await _ctx(1).get_data() == {}
