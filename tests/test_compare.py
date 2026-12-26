import json

import pytest
from factory import many_pairs
from test_llm import FakeAPI

from pme import compare, evaluate
from pme.compare import gold_labels, min_detectable, paired
from pme.data import cmd_split, to_line


@pytest.mark.parametrize("d, need", [(5, None), (6, 6), (10, 8), (15, 9)])
def test_min_detectable(d, need):
    # e.g. 15 disagreeing pairs need a 12-3 split (gap 9): p=0.035, while 11-4 gives p=0.118
    assert min_detectable(d) == need


def families(n=20):
    """n families, each with one "same" and one "different" pair."""
    gold, family = {}, {}
    for f in range(n):
        for j, same in enumerate((True, False)):
            pid = f"p{2 * f + j:04d}"
            gold[pid], family[pid] = same, f"fam-{f}"
    return gold, family


def test_a_clearly_better_matcher_wins():
    gold, family = families()
    always_same = dict.fromkeys(gold, True)
    r = paired(always_same, dict(gold), gold, family)
    assert (r["a_wrong_b_right"], r["a_right_b_wrong"]) == (20, 0)
    assert r["f1_diff"] == pytest.approx(1 - 2 / 3) and r["ci"][0] > 0
    assert r["verdict"] == "B ahead: the CI excludes 0"


def test_identical_matchers_have_no_winner():
    gold, family = families()
    r = paired(dict(gold), dict(gold), gold, family)
    assert r["f1_diff"] == 0 and r["verdict"] == "no winner: the CI includes 0"


def test_systems_scored_on_different_labels_are_refused():
    a = {"preds": [{"pair_id": "p0001", "label": "same"}]}
    b = {"preds": [{"pair_id": "p0001", "label": "different"}]}
    with pytest.raises(ValueError, match="different pairs or labels"):
        gold_labels({"m0": a, "m1": b})


def test_end_to_end_on_synthetic_results(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", False))
    data, out = tmp_path / "data", tmp_path / "results"
    data.mkdir()
    (data / "pairs.jsonl").write_text("".join(to_line(p) + "\n" for p in many_pairs(n_families=6)))
    cmd_split(data / "pairs.jsonl", data / "split.json", 0.4, 0, force=False)
    assert evaluate.run("m0", "dev", data, out) == 0
    assert evaluate.run("m2", "dev", data, out, api=FakeAPI([])) == 0
    argv = ["--split", "dev", "--data-dir", str(data), "--out-dir", str(out)]
    assert compare.main(argv) == 0
    text = (out / "comparison_dev.md").read_text()
    assert "| m2 majority |" in text and "in-sample" in text and "run-to-run consistency" in text
    assert (
        "treat pairs as independent" in text and "family-bootstrap CI is the main evidence" in text
    )
    assert json.loads(next(out.glob("m2_dev_*.json")).read_text())["meta"]["k"] == 5


def test_k1_shows_no_majority_and_no_consistency(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", False))
    data, out = tmp_path / "data", tmp_path / "results"
    data.mkdir()
    (data / "pairs.jsonl").write_text("".join(to_line(p) + "\n" for p in many_pairs(n_families=6)))
    cmd_split(data / "pairs.jsonl", data / "split.json", 0.4, 0, force=False)
    assert evaluate.run("m2", "dev", data, out, api=FakeAPI([]), k=1) == 0
    assert compare.main(["--split", "dev", "--data-dir", str(data), "--out-dir", str(out)]) == 0
    text = (out / "comparison_dev.md").read_text()
    assert "| m2 single |" in text and "m2 majority" not in text
    assert "Not measured: one call per pair (k=1)." in text
