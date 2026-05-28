import os

import pytest

from apps.shared.scraping.playwright_detail import DetailFetcher


@pytest.mark.skipif(
    not os.getenv("RUN_PLAYWRIGHT_LIVE"),
    reason="set RUN_PLAYWRIGHT_LIVE=1 and PHONE_REVEAL_URL=<olx-listing> to run",
)
@pytest.mark.asyncio
async def test_fetch_detail_live():
    url = os.environ["PHONE_REVEAL_URL"]
    result = await DetailFetcher().fetch(url)
    # We always get the rendered page back unless CloudFront hard-blocked us.
    assert result.html
    # Reveal succeeded: a plausible UZ number was scraped from the button.
    digits = "".join(c for c in (result.revealed_phone or "") if c.isdigit())
    assert len(digits) >= 9
