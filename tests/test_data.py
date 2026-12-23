import json
import math
import random

import pytest
from factory import AMAZON, CROMA, FLIPKART, make_pair, side

from pme.data import (
    check_pairs,
    cmd_add,
    cmd_kappa,
    cmd_relabel,
    cmd_split,
    cmd_validate,
    cohen_kappa,
    load_pairs,
    load_split,
    make_split,
    parse_attrs,
    split_of,
    to_line,
)


def scripted(*answers):
    it = iter(answers)
    return lambda prompt: next(it)


def write(path, pairs):
    path.write_text("".join(to_line(p) + "\n" for p in pairs), encoding="utf-8")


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


# ---------------------------------------------------------------- reading


def test_round_trip_and_bad_lines_reported_by_line_number(tmp_path):
    f = tmp_path / "pairs.jsonl"
    good = make_pair()
    bad_label = json.loads(to_line(good)) | {"pair_id": "p0002", "label": "maybe"}
    f.write_text(f"{to_line(good)}\n\n{{not json\n{json.dumps(bad_label)}\n")
    pairs, errors = load_pairs(f)
    assert pairs == [good]
    assert [e.split(":")[0] for e in errors] == ["line 3", "line 4"]


def test_parse_attrs():
    a = parse_attrs("storage_gb=128; colour=Ice Blue;  ram_gb = 8 ;")
    assert (a.storage_gb, a.colour, a.ram_gb) == (128, "Ice Blue", 8)
    with pytest.raises(ValueError, match="key=value"):
        parse_attrs("storage_gb=128; 256")
    with pytest.raises(ValueError, match="storage"):
        parse_attrs("storage=128")


# ---------------------------------------------------------------- cross-row checks


def test_duplicate_pair_id():
    errors, _ = check_pairs([make_pair(), make_pair(right=side(CROMA, storage_gb=256))])
    assert "p0001: duplicate pair_id" in errors


def test_same_two_listings_in_either_order():
    swapped = make_pair(
        pair_id="p0002", left=side(FLIPKART, storage_gb=256), right=side(AMAZON, storage_gb=128)
    )
    errors, _ = check_pairs([make_pair(), swapped])
    assert "p0002: same two listings as p0001" in errors


def test_listing_in_two_families_is_a_leak():
    other = make_pair(pair_id="p0002", family_id="other-phone", right=side(CROMA, storage_gb=256))
    errors, _ = check_pairs([make_pair(), other])
    assert any("would leak across the split" in e and "amazon_in:B0TEST0001" in e for e in errors)


def test_one_blinkit_product_under_two_slugs_still_counts_as_a_leak():
    a = make_pair(left=side("https://blinkit.com/prn/test-butter/prid/900001"))
    b = make_pair(
        pair_id="p0002",
        family_id="other-butter",
        left=side("https://blinkit.com/prn/test-butter-500-g/prid/900001"),
        right=side(CROMA, storage_gb=256),
    )
    errors, _ = check_pairs([a, b])
    assert any("blinkit:900001 is in families" in e for e in errors)


def test_same_flipkart_pid_on_another_page_is_a_duplicate_pair():
    other_page = "https://www.flipkart.com/test-phone-black/p/itmother?pid=MOBTEST0002"
    errors, _ = check_pairs(
        [make_pair(), make_pair(pair_id="p0002", right=side(other_page, storage_gb=256))]
    )
    assert "p0002: same two listings as p0001" in errors


def test_flipkart_url_without_pid_warns_once_per_listing():
    no_pid = side("https://www.flipkart.com/test-phone/p/itmtest", storage_gb=256)
    pairs = [
        make_pair(right=no_pid),
        make_pair(pair_id="p0002", left=side(CROMA, storage_gb=128), right=no_pid),
    ]
    errors, warnings = check_pairs(pairs)
    assert not errors
    assert [w for w in warnings if "Flipkart URL without pid" in w] == [
        "p0001: Flipkart URL without pid, variants may share it: "
        "https://www.flipkart.com/test-phone/p/itmtest"
    ]


def test_reused_listing_must_match_its_first_copy():
    retyped = make_pair(
        pair_id="p0002",
        left=side(AMAZON, title="Test Phone 5G (Black)", storage_gb=128),
        right=side(CROMA, storage_gb=256),
    )
    errors, _ = check_pairs([make_pair(), retyped])
    assert any("differs from its copy in p0001" in e for e in errors)


@pytest.mark.parametrize(
    "over, warning",
    [
        ({}, None),
        ({"label": "same", "neg_type": None}, "labelled same but attrs differ on ['storage']"),
        ({"neg_type": "colour"}, "neg_type=colour but attrs don't show it"),
        ({"neg_type": "multi"}, "neg_type=multi but attrs show 1"),
        (
            {
                "right": side(FLIPKART, storage_gb=256, colour="Blue"),
                "left": side(AMAZON, storage_gb=128, colour="Black"),
            },
            "also differ on ['colour']",
        ),
    ],
)
def test_label_warnings(over, warning):
    _, warnings = check_pairs([make_pair(**over)])
    if warning is None:
        assert warnings == []
    else:
        assert len(warnings) == 1 and warning in warnings[0]


def test_family_size_and_easy_negative_warnings():
    pairs = [
        make_pair(
            pair_id=f"p{k:04d}",
            left=side(f"https://www.croma.com/t/p/{k}1"),
            right=side(f"https://www.croma.com/t/p/{k}2"),
            neg_type="unrelated",
        )
        for k in range(1, 7)
    ]
    _, warnings = check_pairs(pairs)
    assert any("has 6 pairs" in w for w in warnings)
    assert any("6/6 negatives are 'unrelated'" in w for w in warnings)


# ---------------------------------------------------------------- split


def test_split_keeps_families_and_listings_on_one_side():
    pairs = many_pairs()
    split = make_split(pairs, dev_frac=0.4, seed=0)
    by_side = {s: [p for p in pairs if split_of(p, split) == s] for s in ("dev", "test")}
    fams = {s: {p.family_id for p in ps} for s, ps in by_side.items()}
    urls = {s: {x.url for p in ps for x in (p.left, p.right)} for s, ps in by_side.items()}
    assert not fams["dev"] & fams["test"]
    assert not urls["dev"] & urls["test"]
    # greedy assignment lands within one family (<= 5 pairs) of the target
    assert abs(len(by_side["dev"]) / len(pairs) - 0.4) <= 5 / len(pairs)


def test_split_is_deterministic_per_seed():
    pairs = many_pairs()
    assert make_split(pairs, seed=0) == make_split(pairs, seed=0)
    assert make_split(pairs, seed=0) != make_split(pairs, seed=1)


def test_families_added_after_the_freeze_go_to_dev():
    assert split_of(make_pair(family_id="brand-new"), {"test-phone": "test"}) == "dev"


def test_split_is_written_once(tmp_path):
    pairs_path, split_path = tmp_path / "pairs.jsonl", tmp_path / "split.json"
    write(pairs_path, many_pairs())
    assert cmd_split(pairs_path, split_path, 0.4, 0, force=False) == 0
    saved = json.loads(split_path.read_text())
    assert saved["seed"] == 0 and load_split(split_path) == saved["families"]
    assert cmd_split(pairs_path, split_path, 0.4, 1, force=False) == 1
    assert load_split(split_path) == saved["families"]


def test_split_refuses_invalid_data(tmp_path):
    pairs_path = tmp_path / "pairs.jsonl"
    write(pairs_path, [make_pair(), make_pair(right=side(CROMA, storage_gb=256))])
    assert cmd_split(pairs_path, tmp_path / "split.json", 0.4, 0, force=False) == 1
    assert not (tmp_path / "split.json").exists()


# ---------------------------------------------------------------- agreement


def test_cohen_kappa():
    assert cohen_kappa(["s", "s", "d", "d"], ["s", "d", "d", "d"]) == pytest.approx(0.5)
    assert cohen_kappa(["s", "d"], ["s", "d"]) == 1.0
    assert math.isnan(cohen_kappa(["s", "s"], ["s", "s"]))


def test_relabel_is_blind_resumable_and_feeds_kappa(tmp_path, capsys):
    pairs_path, out = tmp_path / "pairs.jsonl", tmp_path / "relabel.jsonl"
    pairs = many_pairs(n_families=5)
    write(pairs_path, pairs)
    n = round(0.2 * len(pairs))
    assert cmd_relabel(pairs_path, out, 0.2, 1, ask=scripted(*["same"] * n)) == 0
    printed = capsys.readouterr().out
    assert "storage_gb" not in printed and "different" not in printed  # attrs and labels hidden
    rows = [json.loads(line) for line in out.read_text().splitlines()]
    assert len(rows) == n and {r["first_label"] for r in rows} <= {"same", "different"}
    assert cmd_relabel(pairs_path, out, 0.2, 1, ask=scripted()) == 0  # nothing left to ask
    assert cmd_kappa(out) == 0


# ---------------------------------------------------------------- add / validate


def test_add_two_pairs_reusing_a_listing(tmp_path):
    pairs_path = tmp_path / "pairs.jsonl"
    tracked_amazon = "https://www.amazon.in/Test-Phone/dp/B0TEST0001/ref=sr_1_1?keywords=x"
    ask = scripted(
        # pair 1
        "test-phone",
        AMAZON, "", "Test Phone 5G (Black, 128 GB)", "10000", "", "storage_gb=128; colour=Black",
        FLIPKART, "", "Test Phone 5G (Black, 256 GB)", "12000", "2026-12-23",
        "storage_gb=256; colour=Black",
        "", "d", "st", "", "y",
        # pair 2: left is pasted with tracking params and must be reused, not re-entered
        "",
        tracked_amazon,
        CROMA, "", "Test Phone 5G 128GB Black", "9998", "", "storage_gb=128; colour=black; oops",
        "9999", "", "storage_gb=128; colour=black",
        "", "s", "colour written in lower case", "n",
    )  # fmt: skip
    assert cmd_add(pairs_path, ask=ask) == 0
    pairs, errors = load_pairs(pairs_path)
    assert not errors and [p.pair_id for p in pairs] == ["p0001", "p0002"]
    assert (pairs[0].label, pairs[0].neg_type) == ("different", "storage")
    assert (pairs[1].label, pairs[1].neg_type) == ("same", None)
    assert pairs[1].left == pairs[0].left
    assert pairs[1].right.price == 9999  # the bad attrs line forced a re-entry
    assert pairs[1].family_id == "test-phone" and pairs[1].category == "electronics"


def test_validate_exit_code(tmp_path):
    pairs_path = tmp_path / "pairs.jsonl"
    write(pairs_path, [make_pair()])
    assert cmd_validate(pairs_path, tmp_path / "split.json") == 0
    write(pairs_path, [make_pair(), make_pair(right=side(CROMA, storage_gb=256))])
    assert cmd_validate(pairs_path, tmp_path / "split.json") == 1
