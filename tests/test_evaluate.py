import json

import pytest
from factory import make_pair, many_pairs

from pme import evaluate, matchers
from pme.data import cmd_split, load_split, split_of, to_line
from pme.evaluate import best, confusion, errors_by_type, load_ids, sweep


def test_confusion():
    m = confusion([True, True, False, False], [True, False, True, False])
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 1)
    assert m["precision"] == m["recall"] == m["f1"] == m["accuracy"] == 0.5
    assert confusion([True, False], [False, False])["precision"] == 0.0
    # 2 of 4 are "same": answering "same" always gives P=0.5, R=1, F1=2/3
    assert m["f1_if_all_same"] == pytest.approx(2 / 3)


def test_sweep_picks_the_best_f1_threshold():
    labels = [True, True, False, True, False]
    scores = [0.9, 0.8, 0.7, 0.6, 0.5]
    # t=0.6 -> tp 3, fp 1, fn 0 -> F1 6/7, the maximum
    assert best(sweep(labels, scores))["threshold"] == 0.6


def test_ties_go_to_higher_precision_then_higher_threshold():
    rows = [
        {"threshold": 0.5, "f1": 0.8, "precision": 0.7},
        {"threshold": 0.7, "f1": 0.8, "precision": 0.9},
        {"threshold": 0.9, "f1": 0.8, "precision": 0.9},
    ]
    assert best(rows)["threshold"] == 0.9


def test_errors_by_type():
    pairs = [make_pair(), make_pair(label="same", neg_type=None)]
    assert errors_by_type(pairs, [True, True]) == {
        "same": {"n": 1, "wrong": 0},
        "storage": {"n": 1, "wrong": 1},
    }


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", False))
    d = tmp_path / "data"
    d.mkdir()
    (d / "pairs.jsonl").write_text("".join(to_line(p) + "\n" for p in many_pairs()))
    return d


def test_refuses_without_a_split(data, tmp_path):
    assert evaluate.run("m0", "dev", data, tmp_path / "results") == 1
    assert not (tmp_path / "results").exists()


def test_dev_run_uses_only_dev_pairs_and_records_meta(data, tmp_path):
    cmd_split(data / "pairs.jsonl", data / "split.json", 0.4, 0, force=False)
    assert evaluate.run("m0", "dev", data, tmp_path / "results") == 0
    [out] = (tmp_path / "results").glob("m0_dev_*.json")
    rec = json.loads(out.read_text())
    split = load_split(data / "split.json")
    dev_ids = {p.pair_id for p in many_pairs() if split_of(p, split) == "dev"}
    assert {r["pair_id"] for r in rec["predictions"]} == dev_ids
    meta = rec["meta"]
    assert meta["split"] == "dev" and meta["git_sha"] == "abc123" and meta["k"] == 1
    assert meta["params"]["threshold"] == best(rec["sweep"])["threshold"]
    assert {"date", "model_id", "prompt_version", "n_pairs"} <= meta.keys()


def test_test_run_is_guarded(data, tmp_path, monkeypatch):
    out = tmp_path / "results"
    cmd_split(data / "pairs.jsonl", data / "split.json", 0.4, 0, force=False)
    monkeypatch.setattr(matchers, "M0_THRESHOLD", None)
    assert evaluate.run("m0", "test", data, out) == 1  # no recorded threshold yet
    monkeypatch.setattr(matchers, "M0_THRESHOLD", 0.9)
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", True))
    assert evaluate.run("m0", "test", data, out) == 1  # uncommitted changes
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", False))
    assert evaluate.run("m0", "test", data, out) == 0
    assert evaluate.run("m0", "test", data, out) == 1  # second test run
    assert evaluate.run("m0", "test", data, out, force=True) == 0
    forced = [json.loads(f.read_text())["meta"]["forced"] for f in sorted(out.glob("m0_test_*"))]
    assert sorted(forced) == [False, True]


def test_load_ids(tmp_path):
    f = tmp_path / "ids.txt"
    f.write_text("# header\np0002\n\np0005  # why\n")
    assert load_ids(f) == {"p0002", "p0005"}
    assert load_ids(tmp_path / "missing.txt") == set()


def test_certain_row_leaves_out_the_uncertain_pairs(data, tmp_path):
    cmd_split(data / "pairs.jsonl", data / "split.json", 0.4, 0, force=False)
    split = load_split(data / "split.json")
    dev = [p for p in many_pairs() if split_of(p, split) == "dev"]
    (data / "uncertain_pairs.txt").write_text(f"{dev[0].pair_id}\n{dev[1].pair_id}\n")
    assert evaluate.run("m0", "dev", data, tmp_path / "results") == 0
    [out] = (tmp_path / "results").glob("m0_dev_*.json")
    rec = json.loads(out.read_text())
    assert rec["metrics"]["certain"]["n"] == len(dev) - 2
    assert sum(r["uncertain"] for r in rec["predictions"]) == 2


def test_sweep_never_calls_a_blocked_pair_same():
    rows = sweep([True, False, True], [0.0, 0.0, 0.9], blocked=[False, True, False])
    at_zero = next(r for r in rows if r["threshold"] == 0.0)
    assert (at_zero["tp"], at_zero["fp"]) == (2, 0)  # the blocked negative stays "different"
