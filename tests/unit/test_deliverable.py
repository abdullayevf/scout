"""Listing completeness gate — the invariant that owns the PENDING_ENRICH→ACTIVE flip.

A listing may only become ACTIVE (enter matching/delivery) when it carries a
price and an area. A phone is NOT required: OLX's anti-bot blocks server-side
phone reveal, so most listings have no extractable number. The contact path is
guaranteed by `source_url` (always present, NOT NULL) — the bot routes the user
straight to the OLX listing when no phone is known. Requiring a phone here would
mark most listings DEAD and starve matching.
"""

from dataclasses import dataclass, field

from apps.workers.tasks.enrich import is_deliverable


@dataclass
class _Listing:
    contact_phones: list = field(default_factory=lambda: ["998901234567"])
    price_uzs: int | None = 5_000_000
    area: str | None = "Yunusabad"


def test_price_and_area_is_deliverable():
    assert is_deliverable(_Listing()) is True


def test_empty_phones_still_deliverable():
    # phone optional — deep-link to source_url is the fallback contact path
    assert is_deliverable(_Listing(contact_phones=[])) is True


def test_none_phones_still_deliverable():
    assert is_deliverable(_Listing(contact_phones=None)) is True


def test_missing_price_not_deliverable():
    assert is_deliverable(_Listing(price_uzs=None)) is False


def test_missing_area_not_deliverable():
    assert is_deliverable(_Listing(area=None)) is False
