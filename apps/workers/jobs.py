"""Scheduler: one entry point that runs whatever is due.

QStash calls /jobs/tick every 15 minutes (see apps/release.py). Each tick runs the
jobs below in order and records them in `job_runs`, so a late or missed tick
delays work instead of losing it.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from apps.shared.db import session_scope
from apps.shared.models import JobRun
from apps.workers.tasks import digest, enrich, kpi, match, purge, recheck, scrape

log = logging.getLogger(__name__)

# Vercel kills a request after 300 s, so no new batch of slow work starts later
# than this into a tick.
TICK_BUDGET_SECONDS = 120
# A job this late waits for its next slot: a "good morning" digest at 17:00 is
# worse than none.
GRACE = timedelta(hours=3)
_LOCK_KEY = 7_268_701


@dataclass(frozen=True)
class At:
    """Once a day, or once a week if `weekday` is set (Monday is 0). Times are UTC."""

    hour: int
    minute: int = 0
    weekday: int | None = None

    def latest_slot(self, now: datetime) -> datetime:
        slot = now.replace(hour=self.hour, minute=self.minute, second=0, microsecond=0)
        if self.weekday is not None:
            slot -= timedelta(days=(slot.weekday() - self.weekday) % 7)
        if slot > now:
            slot -= timedelta(days=1 if self.weekday is None else 7)
        return slot

    def is_due(self, last_run: datetime, now: datetime) -> bool:
        slot = self.latest_slot(now)
        return last_run < slot and now - slot <= GRACE


@dataclass(frozen=True)
class Job:
    name: str
    run: Callable[[float], dict]  # receives the tick's deadline
    at: At | None = None  # None: every tick


# Time-sensitive messages go first, slow network work after.
JOBS = (
    Job("digest.daily", lambda _: digest.digest_send_daily(), At(4)),  # 09:00 Tashkent
    Job("kpi.chase_48h", lambda _: kpi.kpi_chase_48h_run()),
    Job("kpi.chase_5d", lambda _: kpi.kpi_chase_5d_run()),
    Job("kpi.weekly_checkin", lambda _: kpi.kpi_weekly_checkin_send(), At(13, weekday=6)),
    Job("scrape.olx", lambda _: scrape.scrape_olx()),
    Job("enrich.pending", enrich.enrich_pending_listings),
    Job("recheck.active", lambda _: recheck.recheck_active()),
    Job("kpi.purge_inactive", lambda _: kpi.kpi_maintenance_purge_inactive(), At(2)),
    Job("purge.dead_bodies", lambda _: purge.purge_dead_listing_bodies(), At(4, 30)),
    Job("match.cleanup_dead", lambda _: match.match_cleanup_dead(), At(4, 45)),
    Job("match.threshold", lambda _: match.match_threshold_recompute(), At(5)),
)


def run_tick(now: datetime | None = None) -> dict:
    """Run every due job. One failing job never stops the others."""
    now = now or datetime.now(UTC)
    deadline = time.monotonic() + TICK_BUDGET_SECONDS
    with session_scope() as lock:
        # Held until this session ends, so overlapping ticks cannot double-send.
        # Transaction-scoped because a transaction-mode pooler breaks session locks.
        if not lock.execute(
            text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": _LOCK_KEY}
        ).scalar_one():
            return {"skipped": "another tick is running"}
        return {job.name: _run(job, deadline) for job in JOBS if _claim(job, now)}


def _claim(job: Job, now: datetime) -> bool:
    """Record the start before running, so a crash cannot repeat a broadcast."""
    with session_scope() as s:
        row = s.get(JobRun, job.name)
        if row is None:
            s.add(JobRun(name=job.name, started_at=now))
            # A brand-new daily job waits for its next slot.
            return job.at is None
        if job.at is not None and not job.at.is_due(row.started_at, now):
            return False
        row.started_at, row.finished_at, row.ok, row.detail = now, None, None, None
        return True


def _run(job: Job, deadline: float) -> dict:
    try:
        result = job.run(deadline)
        ok = True
    except Exception as e:
        log.exception("job %s failed", job.name)
        result = {"error": f"{type(e).__name__}: {e}"[:500]}
        ok = False
    with session_scope() as s:
        row = s.get(JobRun, job.name)
        row.finished_at, row.ok, row.detail = datetime.now(UTC), ok, str(result)
    return result
