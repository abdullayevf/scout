from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import text

from apps.shared.db import session_scope
from apps.shared.models import JobRun
from apps.workers import jobs
from apps.workers.jobs import At, Job, run_tick

SUNDAY = datetime(2026, 12, 20, tzinfo=UTC)


def _at(hour, minute=0, day=SUNDAY):
    return day.replace(hour=hour, minute=minute)


def test_daily_job_is_due_once_per_slot():
    daily = At(4)
    yesterday = _at(4) - timedelta(days=1)
    assert not daily.is_due(yesterday, _at(3, 59))
    assert daily.is_due(yesterday, _at(4, 10))
    assert not daily.is_due(_at(4, 10), _at(4, 40))


def test_job_missed_by_hours_waits_for_the_next_slot():
    assert not At(4).is_due(_at(4) - timedelta(days=1), _at(12))


def test_weekly_job_runs_on_its_weekday_only():
    weekly = At(13, weekday=6)
    last_week = _at(13) - timedelta(days=7)
    assert weekly.is_due(last_week, _at(13, 5))
    assert not weekly.is_due(_at(13, 5), _at(13, 5) + timedelta(days=1))
    assert not weekly.is_due(last_week, _at(12))


def test_schedule_times_in_tashkent():
    slots = {j.name: j.at for j in jobs.JOBS if j.at}
    assert slots["digest.daily"] == At(4)  # 09:00
    assert slots["kpi.weekly_checkin"] == At(13, weekday=6)  # Sunday 18:00


@pytest.fixture
def two_jobs(engine):
    every, daily = MagicMock(return_value={"n": 1}), MagicMock(return_value={})
    with patch.object(jobs, "JOBS", (Job("daily", daily, At(4)), Job("every", every))):
        yield every, daily


def test_first_tick_after_deploy_does_not_fire_daily_jobs(two_jobs):
    every, daily = two_jobs
    assert run_tick(_at(4, 30)) == {"every": {"n": 1}}
    daily.assert_not_called()
    run_tick(_at(4) + timedelta(days=1))
    run_tick(_at(4, 30) + timedelta(days=1))
    daily.assert_called_once()
    assert every.call_count == 3


def test_failing_job_is_recorded_and_does_not_stop_the_rest(engine):
    bad, good = MagicMock(side_effect=RuntimeError("boom")), MagicMock(return_value={})
    with patch.object(jobs, "JOBS", (Job("bad", bad), Job("good", good))):
        assert run_tick()["bad"] == {"error": "RuntimeError: boom"}
    good.assert_called_once()
    with session_scope() as s:
        assert s.get(JobRun, "bad").ok is False
        assert s.get(JobRun, "good").ok is True


def test_overlapping_tick_is_skipped(two_jobs):
    every, _ = two_jobs
    with session_scope() as other:
        other.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": jobs._LOCK_KEY})
        assert "skipped" in run_tick()
    every.assert_not_called()
