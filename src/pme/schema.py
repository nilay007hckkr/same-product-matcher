"""Data model for hand-labelled listing pairs: one Pair per line of data/pairs.jsonl."""

import re
from datetime import date
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Store = Literal[
    "amazon_in", "flipkart", "croma", "reliance_digital", "blinkit", "zepto", "bigbasket"
]
Category = Literal["electronics", "grocery", "other"]
Condition = Literal["new", "refurbished", "open_box", "pre_activated", "used"]
Unit = Literal["g", "ml", "count"]
# Reasons two listings are different products. Also the vocabulary for a matcher's
# mismatched_attributes, so a predicted reason can be scored against the gold neg_type.
AttrName = Literal[
    "storage",
    "ram",
    "colour",
    "model_year",
    "condition",
    "pack_size",
    "bundle",
    "region",
    "different_model",
]
NegType = Literal[AttrName, "multi", "unrelated"]

STORE_DOMAINS: dict[str, Store] = {
    "amazon.in": "amazon_in",
    "flipkart.com": "flipkart",
    "croma.com": "croma",
    "reliancedigital.in": "reliance_digital",
    "blinkit.com": "blinkit",
    "zeptonow.com": "zepto",
    "zepto.com": "zepto",  # zeptonow.com now redirects here
    "bigbasket.com": "bigbasket",
}


def store_from_url(url: str) -> Store | None:
    host = urlsplit(url).hostname or ""
    for domain, store in STORE_DOMAINS.items():
        if host == domain or host.endswith("." + domain):
            return store
    return None


def canonical_url(url: str) -> str:
    """One listing must always get the same URL: the URL is its identity in validation."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"not an http(s) URL: {url!r}")
    host = parts.hostname.removeprefix("www.")
    # shortcut: store-specific rules only for Amazon and Flipkart; add one if another store's
    # URLs carry per-visit tracking params that are not stripped below.
    if host == "amazon.in" and (m := re.search(r"/(?:dp|gp/product)/([A-Z0-9]{10})", parts.path)):
        return f"https://www.amazon.in/dp/{m.group(1)}"  # the ASIN identifies the variant
    query = parse_qsl(parts.query, keep_blank_values=True)
    if host == "flipkart.com":
        query = [(k, v) for k, v in query if k == "pid"]  # pid is the variant; the rest is tracking
    else:
        query = [(k, v) for k, v in query if not k.startswith("utm_")]
    return urlunsplit(("https", parts.netloc.lower(), parts.path, urlencode(query), ""))


def listing_key(url: str) -> str:
    """Product identity of a listing: every URL of one product variant gets the same key.

    The stored url is kept as entered; checks compare keys, so two slugs of one Blinkit
    product, or two Flipkart pages with the same pid, count as one listing.
    """
    url = canonical_url(url)
    parts = urlsplit(url)
    host = (parts.hostname or "").removeprefix("www.")
    if host == "amazon.in" and (m := re.fullmatch(r"/dp/([A-Z0-9]{10})", parts.path)):
        return f"amazon_in:{m.group(1)}"
    if host == "flipkart.com" and (pid := dict(parse_qsl(parts.query)).get("pid")):
        return f"flipkart:{pid}"  # pid is the variant; itm and slug only name the page
    if host == "blinkit.com" and (m := re.search(r"/prid/(\d+)", parts.path)):
        return f"blinkit:{m.group(1)}"
    return url


class Attrs(BaseModel):
    """Attributes read off the product page by the labeller. Gold data: matchers never see it."""

    model_config = ConfigDict(extra="forbid", protected_namespaces=())

    brand: str | None = None
    model: str | None = None
    storage_gb: int | None = Field(None, gt=0)  # 1 TB is stored as 1024
    ram_gb: int | None = Field(None, gt=0)
    colour: str | None = None  # page wording; normalising aliases is the matcher's job
    model_year: str | None = None
    condition: Condition = "new"
    unit_qty: float | None = Field(None, gt=0)  # per item, normalised: 1 kg -> 1000 g
    unit: Unit | None = None
    pack_count: int = Field(1, ge=1)
    bundle: str | None = None  # empty means the plain product
    region: str | None = None  # empty means the standard Indian listing

    @model_validator(mode="after")
    def _qty_with_unit(self) -> "Attrs":
        if (self.unit_qty is None) != (self.unit is None):
            raise ValueError("unit_qty and unit go together")
        return self


class Listing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    store: Store
    title: str = Field(min_length=1)
    url: str
    price: float = Field(gt=0)  # INR, selling price shown (not MRP)
    seen_on: date
    attrs: Attrs = Attrs()

    @field_validator("url")
    @classmethod
    def _canonical(cls, v: str) -> str:
        return canonical_url(v)


class Pair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pair_id: str = Field(pattern=r"^p\d{4,}$")
    family_id: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")
    category: Category
    left: Listing
    right: Listing
    label: Literal["same", "different"]
    neg_type: NegType | None = None
    notes: str = ""

    @model_validator(mode="after")
    def _consistent(self) -> "Pair":
        if self.label == "same" and self.neg_type is not None:
            raise ValueError("label 'same' must have neg_type null")
        if self.label == "different" and self.neg_type is None:
            raise ValueError("label 'different' needs a neg_type")
        if listing_key(self.left.url) == listing_key(self.right.url):
            raise ValueError("left and right are the same listing")
        return self


def _text(s: str | None) -> str | None:
    return " ".join(s.lower().split()) if s else None


def differing_attrs(a: Attrs, b: Attrs) -> set[str]:
    """Attribute names (AttrName vocabulary) whose values are known on both sides and differ."""
    values = {
        "storage": (a.storage_gb, b.storage_gb),
        "ram": (a.ram_gb, b.ram_gb),
        "colour": (_text(a.colour), _text(b.colour)),
        "model_year": (_text(a.model_year), _text(b.model_year)),
        "condition": (a.condition, b.condition),
        "pack_size": (a.pack_count, b.pack_count),
        # bundle/region: empty means "plain/standard", so empty vs set is a real difference
        "bundle": (_text(a.bundle) or "", _text(b.bundle) or ""),
        "region": (_text(a.region) or "", _text(b.region) or ""),
        "different_model": (_text(a.model), _text(b.model)),
    }
    diff = {k for k, (x, y) in values.items() if x is not None and y is not None and x != y}
    qty_a, qty_b = (a.unit_qty, a.unit), (b.unit_qty, b.unit)
    if a.unit_qty is not None and b.unit_qty is not None and qty_a != qty_b:
        diff.add("pack_size")
    if a.brand and b.brand and _text(a.brand) != _text(b.brand):
        diff.add("different_model")
    return diff


class ListingView(BaseModel):
    """All a matcher may see of a listing. attrs, price, labels and notes hold the answer, and
    store is a shortcut: every same-store pair in v0 is "different" (DECISIONS.md, 2026-12-25)."""

    model_config = ConfigDict(extra="forbid")

    title: str

    @classmethod
    def of(cls, listing: Listing) -> "ListingView":
        return cls(title=listing.title)


class MatchResult(BaseModel):
    """What every matcher returns."""

    model_config = ConfigDict(extra="forbid")

    same_product: bool
    mismatched_attributes: list[AttrName]
    # The matcher's score that the pair is the same product, 0..1; one direction for all
    # matchers so they can be ranked the same way. Not a calibrated probability for M0/M1.
    confidence: float = Field(ge=0, le=1)
