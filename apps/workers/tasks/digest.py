"""Daily 09:00 Tashkent digest sender.

The scheduler (apps/workers/jobs.py) runs digest_send_daily once a day, which
sends to each active user in turn.
"""

import logging
from collections import namedtuple

from aiogram.exceptions import TelegramAPIError
from sqlalchemy import select

from apps.bot.keyboards import match_actions_kb
from apps.shared.db import session_scope
from apps.shared.enums import DeliveredVia, ListingState, MatchState, UserState
from apps.shared.matching.coldstart import is_cold_start, stratified_pick
from apps.shared.models import Event, Listing, Match, User
from apps.shared.telegram_send import send_digest_header, send_match_message

log = logging.getLogger(__name__)

_Pick = namedtuple("_Pick", ["id", "score", "price_uzs", "area", "is_furnished", "listing_id"])


def digest_send_daily() -> dict:
    with session_scope() as s:
        ids = [r[0] for r in s.execute(
            select(User.id).where(User.state == UserState.ACTIVE)
        )]
    failed = 0
    for uid in ids:
        try:
            digest_send_for_user(uid)
        except TelegramAPIError:
            # Most often the user blocked the bot. Everyone else still gets theirs.
            log.exception("digest failed for user %s", uid)
            failed += 1
    return {"users": len(ids), "failed": failed}


def digest_send_for_user(user_id: int) -> dict:
    with session_scope() as s:
        user = s.get(User, user_id)
        if not user or user.state != UserState.ACTIVE:
            return {"ok": False, "matches": 0}

        rows = s.execute(
            select(Match, Listing)
            .join(Listing, Listing.id == Match.listing_id)
            .where(
                Match.user_id == user_id,
                Match.state == MatchState.PENDING,
                Listing.state == ListingState.ACTIVE,
            )
            .order_by(Match.score.desc())
            .limit(200)
        ).all()

        if not rows:
            return {"ok": True, "matches": 0}

        picks_carriers = [
            _Pick(
                id=m.id, score=m.score,
                price_uzs=l.price_uzs or 0, area=l.area or "",
                is_furnished=l.is_furnished, listing_id=l.id,
            )
            for m, l in rows
        ]
        listing_by_id = {l.id: l for _, l in rows}
        match_by_id = {m.id: m for m, _ in rows}

        if is_cold_start(s, user):
            picks = stratified_pick(picks_carriers, user, k=8)
        else:
            picks = picks_carriers[:8]

        send_digest_header(user, count=len(picks))
        for p in picks:
            match = match_by_id[p.id]
            listing = listing_by_id[p.listing_id]
            send_match_message(
                user, listing, match,
                reply_markup=match_actions_kb(match.id, listing.source_url),
            )
            match.state = MatchState.SENT
            match.delivered_via = DeliveredVia.DIGEST
            s.add(Event(
                kind="match_sent_digest",
                user_id=user.id, listing_id=listing.id, match_id=match.id,
            ))
        return {"ok": True, "matches": len(picks)}
