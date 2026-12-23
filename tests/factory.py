"""Synthetic fixtures. Test ids (B0TEST..., MOBTEST...) are made up and never real listings."""

from pme.schema import Pair, store_from_url

AMAZON = "https://www.amazon.in/dp/B0TEST0001"
FLIPKART = "https://www.flipkart.com/test-phone/p/itmtest?pid=MOBTEST0002"
CROMA = "https://www.croma.com/test-phone/p/900001"


def side(url: str, title: str = "Test Phone 5G", **attrs) -> dict:
    return {
        "store": store_from_url(url),
        "title": title,
        "url": url,
        "price": 10000,
        "seen_on": "2026-12-23",
        "attrs": attrs,
    }


def make_pair(**over) -> Pair:
    d = {
        "pair_id": "p0001",
        "family_id": "test-phone",
        "category": "electronics",
        "left": side(AMAZON, storage_gb=128),
        "right": side(FLIPKART, storage_gb=256),
        "label": "different",
        "neg_type": "storage",
    }
    return Pair.model_validate(d | over)
