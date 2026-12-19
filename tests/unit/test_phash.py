from pathlib import Path

import respx
from httpx import Response

from apps.shared.enrichment.images import compute_phash, phash_photos

SAMPLE = Path("tests/fixtures/sample.jpg").read_bytes()


def test_compute_phash_matches_imagehash_library():
    # Value produced by imagehash.phash(), which earlier rows were hashed with.
    assert compute_phash(SAMPLE) == "859cc3bee336091e"


@respx.mock
def test_phash_photos_hashes_small_copies_and_skips_failures():
    ok = respx.get("https://cdn.test/a/image;s=200x200").mock(
        return_value=Response(200, content=SAMPLE)
    )
    respx.get("https://cdn.test/b/image;s=200x200").mock(return_value=Response(404))
    respx.get("https://cdn.test/c/image;s=200x200").mock(
        return_value=Response(200, content=b"not an image")
    )
    urls = [f"https://cdn.test/{x}/image;s=1000x1000" for x in "abc"]
    assert phash_photos(urls) == [compute_phash(SAMPLE)]
    assert ok.called
