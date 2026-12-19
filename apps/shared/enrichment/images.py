import io
import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import numpy as np
from PIL import Image

from apps.shared.scraping.olx_api import photo_url

log = logging.getLogger(__name__)

_SIZE = 32
_LOW = 8
_i = np.arange(_SIZE)
# First 8 rows of the DCT-II matrix: the low frequencies a pHash is built from.
_DCT = 2 * np.cos(np.pi * np.outer(_i[:_LOW], 2 * _i + 1) / (2 * _SIZE))


def compute_phash(image_bytes: bytes) -> str:
    """64-bit perceptual hash as 16 hex chars, identical to imagehash.phash()."""
    img = Image.open(io.BytesIO(image_bytes)).convert("RGB").convert("L")
    pixels = np.asarray(img.resize((_SIZE, _SIZE), Image.Resampling.LANCZOS), dtype=np.float64)
    low = _DCT @ pixels @ _DCT.T
    bits = (low > np.median(low)).flatten()
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def phash_photos(urls: list[str]) -> list[str]:
    """Hash small copies of the photos. One that fails to load is skipped."""
    if not urls:
        return []
    with ThreadPoolExecutor(max_workers=8) as pool:
        hashes = pool.map(_phash_photo, urls)
        return [h for h in hashes if h is not None]


def _phash_photo(url: str) -> str | None:
    try:
        r = httpx.get(photo_url(url, 200), timeout=10.0)
        r.raise_for_status()
        return compute_phash(r.content)
    except (httpx.HTTPError, OSError) as e:
        log.warning("photo hash failed for %s: %s", url, e)
        return None
