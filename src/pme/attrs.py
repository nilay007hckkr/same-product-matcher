"""Read product attributes from a listing title. Pure functions: no network, no model.

Rules were written from the dev titles only. Each attribute is a set (or None) of what the title
states; two titles clash on an attribute only when both state it and the values do not overlap.
Saying nothing is never a clash: titles often leave the variant out.
"""

import re
from dataclasses import dataclass

COLOUR_FAMILY = {
    "black": "black",
    "obsidian": "black",
    "grey": "grey",
    "gray": "grey",
    "graphite": "grey",
    "charcoal": "grey",
    "silver": "silver",
    "white": "white",
    "ivory": "white",
    "blue": "blue",
    "navy": "blue",
    "indigo": "blue",
    "green": "green",
    "mint": "green",
    "emerald": "green",
    "red": "red",
    "maroon": "red",
    "pink": "pink",
    "purple": "purple",
    "violet": "purple",
    "lavender": "purple",
    "gold": "gold",
    "golden": "gold",
    "yellow": "yellow",
    "orange": "orange",
    "brown": "brown",
    "beige": "brown",
    "sand": "brown",
}
# Words that follow a model number and change the model: "S25 Plus", "Buds 3 Pro", "S24 FE".
VARIANT_WORDS = {"plus", "pro", "max", "ultra", "lite", "mini", "fe", "neo", "fusion", "prime"}
# A bare number followed by one of these is a measurement, not a model number.
UNIT_WORDS = {
    "gb", "tb", "mb", "mah", "w", "wh", "fps", "hz", "mp", "g", "gm", "gms", "kg", "ml", "l",
    "ltr", "mm", "cm", "inch", "inches", "k", "x", "pct", "hr", "hrs", "hours", "min", "mins",
    "ram", "storage", "pcs", "pieces", "v", "network", "h",
}  # fmt: skip
CONDITIONS = {
    "refurbished": r"\brefurbished\b|\brenewed\b",
    "open_box": r"\bopen[\s-]?box\b|\bunboxed\b",
    "pre_activated": r"\bpre[\s-]?activated\b",
    "used": r"\bpre[\s-]?owned\b|\bsecond[\s-]?hand\b",
}
_GB = r"(\d+(?:\.\d+)?)\s*(gb|tb)"
_QTY = r"(\d+(?:\.\d+)?)\s*(kgs?|g|gms?|grams?|l|ltr|litres?|liters?|ml)\b"


@dataclass(frozen=True)
class TitleAttrs:
    storage_gb: frozenset[float]
    ram_gb: frozenset[float]
    colours: frozenset[str]  # colour families
    years: frozenset[str]  # model years and "2nd gen"-style product generations
    condition: str
    quantity: tuple[float, str, int] | None  # (amount per item in g/ml/count, unit, pack count)
    models: frozenset[str]  # model numbers with their variant words: "s25 plus", "wh-ch720n"
    bundle: bool
    imported: bool  # an imported / international / other-region version


def _gb(n: str, unit: str) -> float:
    return float(n) * (1024 if unit == "tb" else 1)


def _memory(t: str) -> tuple[frozenset[float], frozenset[float]]:
    ram, storage = set(), set()
    pair = _GB + r"\s*\+\s*" + _GB  # "12GB+256GB" is RAM + storage
    for a, ua, b, ub in re.findall(pair, t):
        ram.add(_gb(a, ua))
        storage.add(_gb(b, ub))
    for n, unit, kind in re.findall(
        _GB + r"\s*(ram|ssd|hdd|rom|storage|emmc)?", re.sub(pair, " ", t)
    ):
        size = _gb(n, unit)
        # shortcut: an unlabelled size under 32 GB is taken as RAM; wrong for small memory
        # cards and pen drives, revisit if the data gets storage-only products
        (ram if kind == "ram" or (not kind and size < 32) else storage).add(size)
    return frozenset(ram), frozenset(storage)


def _amount(n: str, unit: str) -> tuple[float, str]:
    """Normalise to grams or millilitres: 1 kg -> 1000 g, 1 L -> 1000 ml."""
    if unit == "ml":
        return float(n), "ml"
    if unit.startswith("l"):  # l, ltr, litre, liter
        return float(n) * 1000, "ml"
    return float(n) * (1000 if unit.startswith("kg") else 1), "g"


def _quantity(t: str) -> tuple[float, str, int] | None:
    t = re.sub(r"\b[345]g\b", " network ", t)  # "5G" is the network, not 5 grams
    packs = [(int(c), *_amount(n, u)) for c, n, u in re.findall(r"(\d+)\s*x\s*" + _QTY, t)]
    if packs:
        count, amount, unit = max(packs, key=lambda p: p[1])
        return amount, unit, count
    found = [_amount(n, u) for n, u in re.findall(_QTY, t)]
    pack = re.search(r"pack of (\d+)", t)
    count = int(pack.group(1)) if pack else 1
    if found:
        # shortcut: the largest amount is taken as the pack size, so "12g protein ... (1 kg)"
        # reads as 1 kg; wrong if a title quotes a bigger number that is not the pack
        amount, unit = max(found)
        return amount, unit, count
    if pieces := re.search(r"(\d+)\s*(?:pcs|pieces)\b", t):
        return float(pieces.group(1)), "count", count
    return (1.0, "count", count) if pack else None


def _models(t: str) -> frozenset[str]:
    t = re.sub(r"(\d)-(?=[a-z])", r"\1 ", t.replace("%", " pct "))  # "6.78-inch" -> "6.78 inch"
    tokens = re.findall(r"[a-z0-9]+(?:[-.][a-z0-9]+)*", t)
    keys = set()
    for i, tok in enumerate(tokens):
        if not re.search(r"\d", tok) or tok in ("3g", "4g", "5g"):
            continue
        if m := re.fullmatch(r"\d+(?:\.\d+)?([a-z]*)", tok):
            nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
            prev = tokens[i - 1] if i else ""
            if m.group(1) in UNIT_WORDS or m.group(1) in ("st", "nd", "rd", "th"):
                continue  # "256gb", "7300mah", "10x", "2nd"
            if not m.group(1) and (
                nxt in UNIT_WORDS
                or prev in ("gen", "of", "x")  # "Snapdragon 8 Gen 5", "pack of 4", "2 x 100 g"
                or re.fullmatch(r"(19|20)\d\d", tok)  # years are handled separately
            ):
                continue
        variants = []
        for nxt in tokens[i + 1 :]:
            if nxt not in VARIANT_WORDS:
                break
            variants.append(nxt)
        keys.add(" ".join([tok, *variants]))
    return frozenset(keys)


def parse(title: str) -> TitleAttrs:
    t = title.lower()
    ram, storage = _memory(t)
    years = set(re.findall(r"\b(19[89]\d|20[0-4]\d)\b", t))
    years |= {f"gen {n}" for n in re.findall(r"\b(\d+)(?:st|nd|rd|th)\s*gen", t)}
    return TitleAttrs(
        storage_gb=storage,
        ram_gb=ram,
        colours=frozenset(COLOUR_FAMILY[w] for w in re.findall(r"[a-z]+", t) if w in COLOUR_FAMILY),
        years=frozenset(years),
        condition=next((c for c, rx in CONDITIONS.items() if re.search(rx, t)), "new"),
        quantity=_quantity(t),
        models=_models(t),
        # " + " joins two products only when a word follows: "750ml + Dettol", not "50MP + 13MP"
        bundle=bool(
            re.search(r"\bcombo\b|\bbundle\b|\s\+\s+[a-z]|\bwith (?:charger|adapter|case)\b", t)
        ),
        imported=bool(
            re.search(r"international|global version|\bimported\b|\b(?:us|uk) version", t)
        ),
    )


def _clash(a: frozenset, b: frozenset) -> bool:
    return bool(a) and bool(b) and not a & b


def mismatches(a: TitleAttrs, b: TitleAttrs) -> list[str]:
    """Attribute names (AttrName vocabulary) on which two titles contradict each other."""
    qty = (
        a.quantity is not None
        and b.quantity is not None
        and a.quantity[1] == b.quantity[1]  # g vs ml cannot be compared
        and (abs(a.quantity[0] - b.quantity[0]) > 1e-6 or a.quantity[2] != b.quantity[2])
    )
    checks = {
        "storage": _clash(a.storage_gb, b.storage_gb),
        "ram": _clash(a.ram_gb, b.ram_gb),
        "colour": _clash(a.colours, b.colours),
        "model_year": _clash(a.years, b.years),
        "condition": a.condition != b.condition,
        "pack_size": qty,
        "bundle": a.bundle != b.bundle,
        "region": a.imported != b.imported,
        "different_model": _clash(a.models, b.models),
    }
    return [name for name, hit in checks.items() if hit]
