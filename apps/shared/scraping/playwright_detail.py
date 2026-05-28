import asyncio
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path

from playwright.async_api import Page, async_playwright

from apps.shared.phone import extract_phones
from apps.shared.scraping.ua_pool import UAPool

log = logging.getLogger(__name__)

# OLX sits behind CloudFront and intermittently serves
# "ERROR: The request could not be satisfied" to headless Chromium.
# Stealth patches hide the most obvious automation tells; storage_state
# persistence keeps the bot-detection cookie from the first successful
# pass so subsequent fetches reuse the warm session.
_STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'plugins', { get: () => [1,2,3,4,5] });
Object.defineProperty(navigator, 'languages', { get: () => ['ru-RU','ru','en-US','en'] });
Object.defineProperty(navigator, 'hardwareConcurrency', { get: () => 8 });
Object.defineProperty(navigator, 'deviceMemory', { get: () => 8 });
window.chrome = { runtime: {}, app: {}, csi: () => {}, loadTimes: () => {} };
const origQuery = window.navigator.permissions && window.navigator.permissions.query;
if (origQuery) {
    window.navigator.permissions.query = (p) => (
        p.name === 'notifications'
            ? Promise.resolve({state: Notification.permission})
            : origQuery(p)
    );
}
const getParameter = WebGLRenderingContext.prototype.getParameter;
WebGLRenderingContext.prototype.getParameter = function(parameter) {
    if (parameter === 37445) return 'Intel Inc.';
    if (parameter === 37446) return 'Intel Iris OpenGL Engine';
    return getParameter.apply(this, [parameter]);
};
"""

_LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-sandbox",
    "--disable-dev-shm-usage",
]

# The reveal button. OLX renders TWO of these (a desktop and a mobile copy);
# exactly one is visible per layout, so we must target the visible one — the
# old code's ``.first`` reliably grabbed the hidden copy and timed out.
_PHONE_BTN = 'button[data-cy="ad-contact-phone"]'
# JS that scrapes every place a revealed number can surface: the reveal
# button's own text (where OLX actually renders it, with odd letter-spacing),
# any ``tel:`` link, and as a last resort the page body. Python-side
# extract_phones() decides which candidates are real UZ numbers.
_COLLECT_PHONE_CANDIDATES_JS = """
() => {
    const out = [];
    document.querySelectorAll('button[data-cy="ad-contact-phone"]').forEach(b => out.push(b.innerText || ''));
    document.querySelectorAll('a[href^="tel:"]').forEach(a => out.push(a.getAttribute('href') || ''));
    out.push(document.body ? document.body.innerText : '');
    return out;
}
"""

_CLOUDFRONT_403_TITLE = "ERROR: The request could not be satisfied"
_MAX_ATTEMPTS = 4
_STORAGE_PATH = Path(os.environ.get("OLX_STORAGE_PATH", "/data/images/.olx_state.json"))


@dataclass(frozen=True)
class DetailResult:
    """Outcome of one detail-page fetch.

    ``html`` is the fully rendered page (after the phone reveal) for
    ``parse_detail_page`` to read description/images/rooms/etc. from — None
    when CloudFront blocked us or the page never loaded. ``revealed_phone`` is
    the raw number string scraped from the reveal button (None if the reveal
    button was absent or never produced a number).
    """

    html: str | None
    revealed_phone: str | None


class DetailFetcher:
    """Single owner of OLX detail-page retrieval.

    Loads a listing in a real (headed-under-xvfb) browser to defeat
    CloudFront, clicks the "show phone" button, and returns the rendered HTML
    plus the revealed phone. It fetches; it does not parse — description,
    images and parameters are extracted from ``html`` by ``parse_detail_page``
    so there is one parser, not two.
    """

    def __init__(self) -> None:
        self._uas = UAPool()

    async def fetch(self, listing_url: str, timeout_ms: int = 25000) -> DetailResult:
        for attempt in range(1, _MAX_ATTEMPTS + 1):
            result = await self._try_once(listing_url, timeout_ms)
            if result == "BLOCKED":
                if attempt < _MAX_ATTEMPTS:
                    log.warning(
                        "CloudFront blocked detail fetch for %s (attempt %d/%d), retrying",
                        listing_url, attempt, _MAX_ATTEMPTS,
                    )
                    await asyncio.sleep(2 * attempt)
                    continue
                log.warning(
                    "CloudFront blocked detail fetch for %s after %d attempts",
                    listing_url, _MAX_ATTEMPTS,
                )
                return DetailResult(html=None, revealed_phone=None)
            return result
        return DetailResult(html=None, revealed_phone=None)

    def _load_storage_state(self) -> dict | None:
        if not _STORAGE_PATH.exists():
            return None
        try:
            return json.loads(_STORAGE_PATH.read_text())
        except Exception as e:
            log.warning("failed to load storage state: %s", e)
            return None

    def _save_storage_state(self, state: dict) -> None:
        try:
            _STORAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
            _STORAGE_PATH.write_text(json.dumps(state))
        except Exception as e:
            log.warning("failed to save storage state: %s", e)

    async def _try_once(self, listing_url: str, timeout_ms: int) -> DetailResult | str:
        # headless=False under xvfb-run gives us a real X11 display, which
        # defeats most headless-Chromium fingerprints CloudFront looks for.
        # If no DISPLAY is set (e.g. running locally without xvfb) we fall
        # back to headless so tests still work.
        use_headed = bool(os.environ.get("DISPLAY"))
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=not use_headed, args=_LAUNCH_ARGS)
            ctx_kwargs = dict(
                user_agent=self._uas.next(),
                locale="ru-RU",
                viewport={"width": 1366, "height": 768},
            )
            storage = self._load_storage_state()
            if storage:
                ctx_kwargs["storage_state"] = storage
            ctx = await browser.new_context(**ctx_kwargs)
            await ctx.add_init_script(_STEALTH_JS)
            page = await ctx.new_page()
            try:
                # Warm-up: hit the OLX home first so CloudFront issues us session
                # cookies before we touch the listing. Without this the first
                # request to a deep URL is reliably served the 403 page.
                # "domcontentloaded", not "load": OLX's ad/tracker long-polls
                # mean the full load event often never fires, hanging the goto.
                # The JSON-LD and reveal button are server-rendered, so DOM
                # ready is enough; the button gets its own explicit wait below.
                await page.goto("https://www.olx.uz/", wait_until="domcontentloaded", timeout=timeout_ms)
                if _CLOUDFRONT_403_TITLE in (await page.title()):
                    return "BLOCKED"
                await asyncio.sleep(1.5)
                await page.goto(listing_url, wait_until="domcontentloaded", timeout=timeout_ms)
                if _CLOUDFRONT_403_TITLE in (await page.title()):
                    return "BLOCKED"

                revealed = await self._reveal_phone(page, listing_url, timeout_ms)
                html = await page.content()

                if revealed:
                    # Persist cookies only after a confirmed end-to-end success
                    # so a half-passed session can never poison the cache.
                    self._save_storage_state(await ctx.storage_state())

                return DetailResult(html=html, revealed_phone=revealed)
            finally:
                await ctx.close()
                await browser.close()

    async def _reveal_phone(self, page: Page, listing_url: str, timeout_ms: int) -> str | None:
        """Click the visible reveal button and return the raw revealed number.

        Returns None (not an error) when the listing simply has no reveal
        button or the click never surfaces a number — the caller still keeps
        the HTML for description-embedded phones.
        """
        # ``:visible`` skips the hidden desktop/mobile duplicate that ``.first``
        # used to grab.
        button = page.locator(f"{_PHONE_BTN}:visible").first
        try:
            await button.wait_for(state="visible", timeout=timeout_ms)
        except Exception:
            log.warning("phone reveal button not found on %s", listing_url)
            return None
        try:
            await button.scroll_into_view_if_needed(timeout=5000)
        except Exception:
            pass
        try:
            await button.click(timeout=timeout_ms)
        except Exception:
            # Some listings render the button under a sticky banner; force-click
            # bypasses the actionability check.
            await button.click(timeout=timeout_ms, force=True)

        # OLX swaps the number into the button text after an async call. Poll
        # the candidate sources until extract_phones() accepts one.
        deadline = timeout_ms / 1000.0
        waited = 0.0
        step = 0.5
        while waited < deadline:
            candidates = await page.evaluate(_COLLECT_PHONE_CANDIDATES_JS)
            found = extract_phones(*candidates)
            if found:
                return found[0]
            await asyncio.sleep(step)
            waited += step
        log.warning("phone number did not appear after click on %s", listing_url)
        return None
