from typing import get_args

import pytest
from factory import AMAZON, make_pair, side
from pydantic import ValidationError

from pme.schema import (
    AttrName,
    Attrs,
    NegType,
    canonical_url,
    differing_attrs,
    listing_key,
    store_from_url,
)

BLINKIT_A = "https://blinkit.com/prn/test-butter/prid/900001"
BLINKIT_B = "https://blinkit.com/prn/test-butter-500-g/prid/900001"


def test_valid_pair_parses():
    p = make_pair()
    assert (p.left.store, p.right.store) == ("amazon_in", "flipkart")
    assert p.left.attrs.condition == "new" and p.left.attrs.pack_count == 1


@pytest.mark.parametrize(
    "over, msg",
    [
        ({"label": "same"}, "neg_type null"),
        ({"neg_type": None}, "needs a neg_type"),
        ({"neg_type": "size"}, "neg_type"),
        ({"family_id": "Test Phone"}, "family_id"),
        ({"pair_id": "1"}, "pair_id"),
        ({"extra_field": 1}, "extra_field"),
        ({"left": side(AMAZON) | {"price": 0}}, "price"),
        ({"left": side("www.amazon.in/dp/B0TEST0001")}, "not an http"),
    ],
)
def test_pair_rejects(over, msg):
    with pytest.raises(ValidationError, match=msg):
        make_pair(**over)


def test_same_listing_on_both_sides_is_rejected_after_url_cleanup():
    tracked = "https://www.amazon.in/Test-Phone/dp/B0TEST0001/ref=sr_1_3?keywords=test"
    with pytest.raises(ValidationError, match="same listing"):
        make_pair(right=side(tracked))


def test_attrs_reject_typos_and_half_quantities():
    with pytest.raises(ValidationError, match="storgae_gb"):
        Attrs(storgae_gb=128)
    with pytest.raises(ValidationError, match="go together"):
        Attrs(unit_qty=500)


def test_neg_type_vocabulary_is_attr_names_plus_two():
    assert set(get_args(NegType)) == set(get_args(AttrName)) | {"multi", "unrelated"}


@pytest.mark.parametrize(
    "raw, clean",
    [
        (
            "https://www.amazon.in/Test-Phone/dp/B0TEST0001/ref=sr_1_3?crid=X&keywords=y",
            "https://www.amazon.in/dp/B0TEST0001",
        ),
        ("https://amazon.in/gp/product/B0TEST0001?th=1", "https://www.amazon.in/dp/B0TEST0001"),
        (
            "https://www.flipkart.com/test/p/itmabc?pid=MOBTEST&lid=LST1&marketplace=FLIPKART",
            "https://www.flipkart.com/test/p/itmabc?pid=MOBTEST",
        ),
        (
            "http://blinkit.com/prn/test/prid/123?utm_source=x&size=1#reviews",
            "https://blinkit.com/prn/test/prid/123?size=1",
        ),
        ("  https://www.croma.com/test/p/900001  ", "https://www.croma.com/test/p/900001"),
    ],
)
def test_canonical_url(raw, clean):
    assert canonical_url(raw) == clean


@pytest.mark.parametrize(
    "url, store",
    [
        ("https://www.zeptonow.com/pn/test/pvid/1", "zepto"),
        ("https://www.zepto.com/pn/test/pvid/1", "zepto"),
        ("https://www.reliancedigital.in/test/p/1", "reliance_digital"),
        ("https://notamazon.in/dp/B0TEST0001", None),
        ("https://example.com/x", None),
    ],
)
def test_store_from_url(url, store):
    assert store_from_url(url) == store


@pytest.mark.parametrize(
    "a, b, diff",
    [
        ({"storage_gb": 128}, {"storage_gb": 256}, {"storage"}),
        ({"colour": "Ice  Blue"}, {"colour": "ice blue"}, set()),
        ({"colour": None}, {"colour": "Blue"}, set()),  # unknown is not a difference
        ({}, {"bundle": "with charger"}, {"bundle"}),  # empty bundle means plain product
        ({}, {"region": "imported"}, {"region"}),
        ({"unit_qty": 500, "unit": "g"}, {"unit_qty": 1000, "unit": "g"}, {"pack_size"}),
        ({"pack_count": 4}, {"pack_count": 12}, {"pack_size"}),
        ({"condition": "refurbished"}, {}, {"condition"}),
        ({"brand": "A", "model": "X1"}, {"brand": "B", "model": "X1"}, {"different_model"}),
        (
            {"storage_gb": 128, "colour": "Black"},
            {"storage_gb": 256, "colour": "Blue"},
            {"storage", "colour"},
        ),
    ],
)
def test_differing_attrs(a, b, diff):
    assert differing_attrs(Attrs(**a), Attrs(**b)) == diff


@pytest.mark.parametrize(
    "a, b, key",
    [
        (BLINKIT_A, BLINKIT_B, "blinkit:900001"),
        (
            "https://www.flipkart.com/test-phone/p/itmaaa?pid=MOBTEST0002&lid=LST1",
            "https://www.flipkart.com/test-phone-black/p/itmbbb?pid=MOBTEST0002",
            "flipkart:MOBTEST0002",
        ),
        (
            "https://www.amazon.in/Test-Phone/dp/B0TEST0001/ref=sr_1_1",
            "https://amazon.in/gp/product/B0TEST0001",
            "amazon_in:B0TEST0001",
        ),
    ],
)
def test_listing_key_is_the_product_not_the_url(a, b, key):
    assert listing_key(a) == listing_key(b) == key


def test_listing_key_keeps_variants_apart_and_falls_back_to_the_url():
    assert listing_key(BLINKIT_A) != listing_key("https://blinkit.com/prn/test-butter/prid/900002")
    pid1 = "https://www.flipkart.com/t/p/itmaaa?pid=MOBTEST0001"
    assert listing_key(pid1) != listing_key(pid1.replace("0001", "0002"))
    croma = "https://www.croma.com/test-phone/p/900001?utm_source=x"
    assert listing_key(croma) == "https://www.croma.com/test-phone/p/900001"


def test_two_slugs_of_one_blinkit_product_are_the_same_listing():
    with pytest.raises(ValidationError, match="same listing"):
        make_pair(left=side(BLINKIT_A), right=side(BLINKIT_B))
