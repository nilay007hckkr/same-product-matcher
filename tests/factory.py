"""Synthetic fixtures. Test ids (B0TEST..., MOBTEST...) are made up and never real listings."""

import random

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


def many_pairs(n_families=30, seed=0):
    """1-5 pairs per family, every listing URL unique (synthetic)."""
    rng, pairs = random.Random(seed), []
    for f in range(n_families):
        for _ in range(rng.randint(1, 5)):
            k = len(pairs) + 1
            same = k % 2 == 0
            pairs.append(
                make_pair(
                    pair_id=f"p{k:04d}",
                    family_id=f"fam-{f}",
                    left=side(f"https://www.croma.com/t/p/{k}1", storage_gb=128),
                    right=side(f"https://www.croma.com/t/p/{k}2", storage_gb=128 if same else 256),
                    label="same" if same else "different",
                    neg_type=None if same else "storage",
                )
            )
    return pairs
