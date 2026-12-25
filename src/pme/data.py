"""Data CLI for the hand-labelled pairs.

uv run python -m pme.data add        # enter pairs interactively
uv run python -m pme.data validate   # schema + cross-row checks, collection stats
uv run python -m pme.data split      # family-grouped dev/test split, written once
uv run python -m pme.data relabel    # blind second labelling pass on a random 20%
uv run python -m pme.data kappa      # agreement between the first labels and the blind relabel
"""

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from pme.schema import (
    AttrName,
    Attrs,
    Listing,
    NegType,
    Pair,
    Store,
    canonical_url,
    differing_attrs,
    listing_key,
    store_from_url,
)

Ask = Callable[[str], str]
NEG_TYPES: tuple[str, ...] = get_args(NegType)
SINGLE_ATTR: set[str] = set(get_args(AttrName))
GROCERY_STORES = {"blinkit", "zepto", "bigbasket"}
MAX_PAIRS_PER_FAMILY = 5
MAX_UNRELATED_SHARE = 0.10


# ---------------------------------------------------------------- reading and checking


def load_pairs(path: Path) -> tuple[list[Pair], list[str]]:
    """Parse every line; return the valid pairs and one error per bad line."""
    pairs, errors = [], []
    if not path.exists():
        return pairs, errors
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            pairs.append(Pair.model_validate_json(line))
        except ValidationError as e:
            msgs = "; ".join(f"{'.'.join(map(str, d['loc']))}: {d['msg']}" for d in e.errors())
            errors.append(f"line {n}: {msgs}")
    return pairs, errors


def label_warnings(p: Pair) -> list[str]:
    """Flag labels that the hand-read attrs do not support (likely slips, or missing attrs)."""
    diff = differing_attrs(p.left.attrs, p.right.attrs)
    if p.label == "same" and diff:
        return [f"{p.pair_id}: labelled same but attrs differ on {sorted(diff)}"]
    if p.neg_type in SINGLE_ATTR:
        if p.neg_type not in diff:
            return [f"{p.pair_id}: neg_type={p.neg_type} but attrs don't show it (missing/equal)"]
        if extra := diff - {p.neg_type}:
            return [f"{p.pair_id}: neg_type={p.neg_type} but attrs also differ on {sorted(extra)}"]
    if p.neg_type == "multi" and len(diff) < 2:
        return [f"{p.pair_id}: neg_type=multi but attrs show {len(diff)} difference(s)"]
    return []


def check_pairs(pairs: list[Pair]) -> tuple[list[str], list[str]]:
    """Checks that span rows. Returns (errors, warnings)."""
    errors, warnings = [], []
    errors += [
        f"{i}: duplicate pair_id" for i, c in Counter(p.pair_id for p in pairs).items() if c > 1
    ]
    seen: dict[frozenset[str], str] = {}
    first: dict[str, tuple[str, Listing]] = {}
    families: dict[str, set[str]] = defaultdict(set)
    for p in pairs:
        key = frozenset((listing_key(p.left.url), listing_key(p.right.url)))
        if key in seen:
            errors.append(f"{p.pair_id}: same two listings as {seen[key]}")
        seen.setdefault(key, p.pair_id)
        for side in (p.left, p.right):
            lk = listing_key(side.url)
            if lk not in first and side.store == "flipkart" and not lk.startswith("flipkart:"):
                warnings.append(
                    f"{p.pair_id}: Flipkart URL without pid, variants may share it: {lk}"
                )
            families[lk].add(p.family_id)
            pid, ref = first.setdefault(lk, (p.pair_id, side))
            if (side.store, side.title, side.attrs) != (ref.store, ref.title, ref.attrs):
                errors.append(f"{p.pair_id}: listing {lk} differs from its copy in {pid}")
        warnings += label_warnings(p)
    errors += [
        f"listing {lk} is in families {sorted(fams)}: it would leak across the split"
        for lk, fams in families.items()
        if len(fams) > 1
    ]
    sizes = Counter(p.family_id for p in pairs)
    warnings += [
        f"family {f} has {n} pairs (target <= {MAX_PAIRS_PER_FAMILY})"
        for f, n in sizes.items()
        if n > MAX_PAIRS_PER_FAMILY
    ]
    negs = [p.neg_type for p in pairs if p.label == "different"]
    if negs and negs.count("unrelated") / len(negs) > MAX_UNRELATED_SHARE:
        warnings.append(f"{negs.count('unrelated')}/{len(negs)} negatives are 'unrelated' (easy)")
    return errors, warnings


# ---------------------------------------------------------------- split


def make_split(pairs: list[Pair], dev_frac: float = 0.4, seed: int = 0) -> dict[str, str]:
    """Assign whole families to dev or test, so no product family is in both."""
    sizes = Counter(p.family_id for p in pairs)
    families = sorted(sizes)
    random.Random(seed).shuffle(families)
    split, n = {}, {"dev": 0, "test": 0}
    for f in families:
        # the family goes to whichever side is further below its target share of pairs
        side = "dev" if n["dev"] * (1 - dev_frac) <= n["test"] * dev_frac else "test"
        split[f] = side
        n[side] += sizes[f]
    return split


def load_split(path: Path) -> dict[str, str]:
    return json.loads(path.read_text())["families"] if path.exists() else {}


def split_of(p: Pair, split: dict[str, str]) -> str:
    return split.get(p.family_id, "dev")  # families added after the freeze never enter test


def split_table(pairs: list[Pair], split: dict[str, str]) -> str:
    rows = ["same", *NEG_TYPES]
    count = Counter((p.neg_type or "same", split_of(p, split)) for p in pairs)
    fams = {s: {p.family_id for p in pairs if split_of(p, split) == s} for s in ("dev", "test")}
    lines = [f"{'':16} {'dev':>5} {'test':>5}"]
    lines += [f"{r:16} {count[r, 'dev']:>5} {count[r, 'test']:>5}" for r in rows]
    n_dev = sum(count[r, "dev"] for r in rows)
    n_test = sum(count[r, "test"] for r in rows)
    lines.append(f"{'pairs':16} {n_dev:>5} {n_test:>5}")
    lines.append(f"{'families':16} {len(fams['dev']):>5} {len(fams['test']):>5}")
    return "\n".join(lines)


# ---------------------------------------------------------------- agreement


def cohen_kappa(a: list[str], b: list[str]) -> float:
    """Cohen's kappa for two labellings of the same items; nan if chance agreement is 1."""
    n = len(a)
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    pe = sum(a.count(c) * b.count(c) for c in set(a) | set(b)) / n**2
    return float("nan") if pe == 1 else (po - pe) / (1 - pe)


# ---------------------------------------------------------------- interactive helpers


def ask_text(ask: Ask, prompt: str, default: str | None = None) -> str:
    while True:
        value = ask(f"{prompt} [{default}]: " if default else f"{prompt}: ").strip()
        if value or default:
            return value or default
        print("  required")


def ask_choice(ask: Ask, prompt: str, options: list[str], default: str | None = None) -> str:
    menu = "  ".join(f"{i}={o}" for i, o in enumerate(options, 1))
    while True:
        value = ask_text(ask, f"{prompt} ({menu})", default)
        if value.isdigit() and 1 <= int(value) <= len(options):
            return options[int(value) - 1]
        if value in options:
            return value
        if len(hits := [o for o in options if o.startswith(value)]) == 1:
            return hits[0]
        print("  pick a number, a listed value or a unique prefix")


def parse_attrs(text: str) -> Attrs:
    """'storage_gb=128; colour=Ice Blue' -> Attrs (pydantic converts the strings)."""
    fields = {}
    for part in text.split(";"):
        if part.strip():
            key, sep, value = part.partition("=")
            if not sep:
                raise ValueError(f"expected key=value, got {part.strip()!r}")
            fields[key.strip()] = value.strip()
    return Attrs.model_validate(fields)


def ask_listing(ask: Ask, known: dict[str, Listing], side: str) -> Listing:
    while True:
        try:
            url = canonical_url(ask_text(ask, f"{side} url"))
            break
        except ValueError as e:
            print(f"  {e}")
    if (lk := listing_key(url)) in known:
        print(f"  reusing: {known[lk].store} | {known[lk].title}")
        return known[lk]
    store = ask_choice(ask, "  store", list(get_args(Store)), store_from_url(url))
    title = ask_text(ask, "  title (exactly as shown)")
    while True:
        try:
            return Listing(
                store=store,
                title=title,
                url=url,
                price=ask_text(ask, "  price INR (selling price)"),
                seen_on=ask_text(ask, "  seen_on", date.today().isoformat()),
                attrs=parse_attrs(
                    ask(f"  attrs ({'; '.join(Attrs.model_fields)}) key=value; ...: ")
                ),
            )
        except ValueError as e:  # pydantic's ValidationError is a ValueError
            print(f"  {e}\n  re-enter price, date and attrs")


def to_line(p: Pair) -> str:
    d = p.model_dump(mode="json")
    for side in ("left", "right"):  # keep the file readable: drop attrs that were not filled
        d[side]["attrs"] = {k: v for k, v in d[side]["attrs"].items() if v is not None}
    return json.dumps(d, ensure_ascii=False)


# ---------------------------------------------------------------- commands


def cmd_add(pairs_path: Path, ask: Ask = input) -> int:
    pairs, errors = load_pairs(pairs_path)
    if errors:
        print("\n".join(errors), "\nfix pairs.jsonl before adding", sep="\n")
        return 1
    known = {listing_key(s.url): s for p in pairs for s in (p.left, p.right)}
    family = category = None
    while True:
        print(f"\n--- pair {len(pairs) + 1} (Ctrl-C to stop; nothing half-entered is saved)")
        family = ask_text(ask, "family_id", family)
        left = ask_listing(ask, known, "left")
        right = ask_listing(ask, known, "right")
        guess = "grocery" if {left.store, right.store} & GROCERY_STORES else "electronics"
        category = ask_choice(
            ask, "category", ["electronics", "grocery", "other"], category or guess
        )
        label = ask_choice(ask, "label", ["same", "different"])
        neg_type = ask_choice(ask, "neg_type", list(NEG_TYPES)) if label == "different" else None
        notes = ask("notes: ").strip()
        next_n = max((int(p.pair_id[1:]) for p in pairs), default=0) + 1
        try:
            pair = Pair(
                pair_id=f"p{next_n:04d}",
                family_id=family,
                category=category,
                left=left,
                right=right,
                label=label,
                neg_type=neg_type,
                notes=notes,
            )
        except ValidationError as e:
            print(f"NOT SAVED: {e}")
            continue
        before = set(check_pairs(pairs)[0])
        after_errors, warnings = check_pairs([*pairs, pair])
        if new := [e for e in after_errors if e not in before]:
            print("NOT SAVED:", *new, sep="\n  ")
            continue
        with pairs_path.open("a", encoding="utf-8") as f:
            f.write(to_line(pair) + "\n")
        pairs.append(pair)
        known |= {listing_key(left.url): left, listing_key(right.url): right}
        print(f"saved {pair.pair_id}", *label_warnings(pair), sep="\n  ")
        if ask("another? [Y/n]: ").strip().lower() == "n":
            return 0


def cmd_validate(pairs_path: Path, split_path: Path) -> int:
    pairs, errors = load_pairs(pairs_path)
    cross_errors, warnings = check_pairs(pairs)
    errors += cross_errors
    split = load_split(split_path)
    if split and (new := sorted({p.family_id for p in pairs} - split.keys())):
        warnings.append(f"{len(new)} families not in split.json, counted as dev: {new}")
    for e in errors:
        print(f"ERROR   {e}")
    for w in warnings:
        print(f"warning {w}")
    labels = Counter(p.label for p in pairs)
    print(
        f"\n{len(pairs)} pairs, {len({p.family_id for p in pairs})} families, "
        f"{labels['same']} same / {labels['different']} different"
    )
    print(split_table(pairs, split) if split else "no split yet")
    return 1 if errors else 0


def cmd_split(pairs_path: Path, split_path: Path, dev_frac: float, seed: int, force: bool) -> int:
    pairs, errors = load_pairs(pairs_path)
    if errors or check_pairs(pairs)[0]:
        print("validate first: pairs.jsonl has errors")
        return 1
    if split_path.exists() and not force:
        print(split_table(pairs, load_split(split_path)))
        print(f"\n{split_path} exists and is frozen; --force only if no matcher has seen test")
        return 1
    split = make_split(pairs, dev_frac, seed)
    meta = {"seed": seed, "dev_frac": dev_frac, "created_on": date.today().isoformat()}
    split_path.write_text(json.dumps({**meta, "families": dict(sorted(split.items()))}, indent=2))
    print(split_table(pairs, split))
    return 0


def cmd_relabel(
    pairs_path: Path,
    out: Path,
    frac: float,
    seed: int,
    ask: Ask = input,
    split: dict[str, str] | None = None,
    only: str | None = None,
) -> int:
    pairs, errors = load_pairs(pairs_path)
    if errors:
        print("validate first")
        return 1
    if only:  # e.g. every test pair, so the test answer key is the human relabel
        if not split:
            print("--split needs data/split.json")
            return 1
        pairs = [p for p in pairs if split_of(p, split) == only]
    by_id = {p.pair_id: p for p in pairs}
    ids = sorted(by_id)
    sample = random.Random(seed).sample(ids, k=round(frac * len(ids)))
    lines = out.read_text().splitlines() if out.exists() else []
    done = {json.loads(line)["pair_id"] for line in lines if line.strip()}
    todo = [by_id[i] for i in sample if i not in done]
    print(f"{len(sample)} sampled, {len(todo)} left. Labels, attrs and notes are hidden.")
    for i, p in enumerate(todo, 1):
        print(f"\n[{i}/{len(todo)}] {p.pair_id}")
        for side in (p.left, p.right):
            print(f"  {side.store:16} {side.title}\n  {'':16} {side.url}")
        label = ask_choice(ask, "label", ["same", "different"])
        neg_type = ask_choice(ask, "neg_type", list(NEG_TYPES)) if label == "different" else None
        record = {
            "pair_id": p.pair_id,
            "label": label,
            "neg_type": neg_type,
            "relabelled_on": date.today().isoformat(),
            # first-pass labels frozen here: kappa must not change when pairs.jsonl is fixed later
            "first_label": p.label,
            "first_neg_type": p.neg_type,
        }
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    return 0


def cmd_kappa(relabel_path: Path) -> int:
    if not relabel_path.exists():
        print("no relabel.jsonl yet")
        return 1
    rows = [json.loads(line) for line in relabel_path.read_text().splitlines() if line.strip()]
    if not rows:
        print("relabel.jsonl is empty")
        return 1
    first, second = [r["first_label"] for r in rows], [r["label"] for r in rows]
    fine1 = [r["first_neg_type"] or "same" for r in rows]
    fine2 = [r["neg_type"] or "same" for r in rows]
    agree = sum(a == b for a, b in zip(first, second, strict=True))
    kappa = cohen_kappa(first, second)
    print(f"n={len(rows)}  label agreement {agree}/{len(rows)}  kappa={kappa:.3f}")
    print(f"label+neg_type kappa={cohen_kappa(fine1, fine2):.3f}")
    for r, a, b in zip(rows, fine1, fine2, strict=True):
        if a != b:
            print(f"  disagree {r['pair_id']}: first={a} second={b}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pme.data")
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("add", help="enter pairs interactively")
    sub.add_parser("validate", help="schema and cross-row checks")
    sp = sub.add_parser("split", help="family-grouped dev/test split (once)")
    sp.add_argument("--dev-frac", type=float, default=0.4)
    sp.add_argument("--seed", type=int, default=0)
    sp.add_argument("--force", action="store_true")
    rp = sub.add_parser("relabel", help="blind second pass on a random sample")
    rp.add_argument("--frac", type=float, default=0.2)
    rp.add_argument("--seed", type=int, default=1)
    rp.add_argument("--split", choices=["dev", "test"], help="relabel only this split")
    sub.add_parser("kappa", help="agreement between the first labels and the blind relabel")
    args = ap.parse_args(argv)

    pairs_path = args.data_dir / "pairs.jsonl"
    split_path = args.data_dir / "split.json"
    relabel_path = args.data_dir / "relabel.jsonl"
    try:
        match args.cmd:
            case "add":
                return cmd_add(pairs_path)
            case "validate":
                return cmd_validate(pairs_path, split_path)
            case "split":
                return cmd_split(pairs_path, split_path, args.dev_frac, args.seed, args.force)
            case "relabel":
                split = load_split(split_path)
                return cmd_relabel(
                    pairs_path, relabel_path, args.frac, args.seed, split=split, only=args.split
                )
            case "kappa":
                return cmd_kappa(relabel_path)
    except (KeyboardInterrupt, EOFError):
        print("\nstopped; every completed entry is saved")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
