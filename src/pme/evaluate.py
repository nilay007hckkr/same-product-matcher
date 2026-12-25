"""Run a matcher on one split; write results/<matcher>_<split>_<timestamp>.json.

    uv run python -m pme.evaluate --matcher m0 --split dev
    uv run python -m pme.evaluate --matcher m0 --split test   # once, from a clean commit

On dev, M0's threshold is swept and the best one is applied: an in-sample, optimistic number.
On test, the threshold recorded in pme.matchers is used. A test run is refused when the tree has
uncommitted changes (results/ aside) or a test result for this matcher already exists; --force
overrides that and is written into the results file.
"""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from pme import matchers
from pme.data import NEG_TYPES, check_pairs, load_pairs, load_split, split_of
from pme.schema import ListingView, Pair

SCORERS = {"m0": lambda a, b: (matchers.m0_score(a, b), []), "m1": matchers.m1_score}
MODEL_IDS = {
    "m0": lambda: f"rapidfuzz {version('rapidfuzz')} token_set_ratio + default_process",
    "m1": lambda: (
        f"{matchers.MINILM}@{matchers.MINILM_REVISION} "
        f"(sentence-transformers {version('sentence-transformers')}) + pme.attrs rules"
    ),
}


def confusion(labels: list[bool], preds: list[bool]) -> dict:
    """Counts and metrics with "same" as the positive class (precision is 0 if nothing is)."""
    pairs = list(zip(labels, preds, strict=True))
    tp = sum(y and p for y, p in pairs)
    fp = sum(p and not y for y, p in pairs)
    fn = sum(y and not p for y, p in pairs)
    tn = len(pairs) - tp - fp - fn
    return {
        "n": len(pairs),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": tp / (tp + fp) if tp + fp else 0.0,
        "recall": tp / (tp + fn) if tp + fn else 0.0,
        "f1": 2 * tp / (2 * tp + fp + fn) if tp else 0.0,
        "accuracy": (tp + tn) / len(pairs) if pairs else 0.0,
        # F1 of answering "same" for every pair: the bar any matcher has to clear
        "f1_if_all_same": 2 * (tp + fn) / (len(pairs) + tp + fn) if pairs else 0.0,
    }


def errors_by_type(pairs: list[Pair], preds: list[bool]) -> dict[str, dict[str, int]]:
    """n and wrong per neg_type: a false match for a negative, a miss for 'same'."""
    out: dict[str, dict[str, int]] = {}
    for p, pred in zip(pairs, preds, strict=True):
        row = out.setdefault(p.neg_type or "same", {"n": 0, "wrong": 0})
        row["n"] += 1
        row["wrong"] += pred != (p.label == "same")
    return {k: out[k] for k in ["same", *NEG_TYPES] if k in out}


def sweep(labels: list[bool], scores: list[float], blocked: list[bool] | None = None) -> list[dict]:
    """Metrics for every observed score used as the threshold.

    A pair is "same" if its score >= threshold and it is not blocked (an attribute clash).
    """
    pairs = list(zip(scores, blocked or [False] * len(scores), strict=True))
    return [
        {"threshold": t, **confusion(labels, [s >= t and not b for s, b in pairs])}
        for t in sorted(set(scores))
    ]


def best(rows: list[dict]) -> dict:
    # highest F1; ties go to higher precision, then the higher threshold, because a false match
    # (wrong product in a price comparison) is the costlier error
    return max(rows, key=lambda r: (r["f1"], r["precision"], r["threshold"]))


def load_ids(path: Path) -> set[str]:
    """Pair ids, one per line; # starts a comment. A missing file means no ids."""
    lines = path.read_text().splitlines() if path.exists() else []
    return {s for line in lines if (s := line.split("#")[0].strip())}


def git_state() -> tuple[str, bool]:
    """(HEAD sha, uncommitted changes outside results/)."""

    def git(*args: str) -> str:
        return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout

    try:
        return git("rev-parse", "HEAD").strip(), bool(
            git("status", "--porcelain", "--", ".", ":!results")
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown", True


def run(matcher: str, split_name: str, data_dir: Path, out_dir: Path, force: bool = False) -> int:
    pairs, errors = load_pairs(data_dir / "pairs.jsonl")
    if errors or check_pairs(pairs)[0]:
        print("pairs.jsonl has errors: run python -m pme.data validate")
        return 1
    split = load_split(data_dir / "split.json")
    if not split:
        print("no split.json: without it every family counts as dev, future test pairs included")
        return 1
    chosen = [p for p in pairs if split_of(p, split) == split_name]
    uncertain = load_ids(data_dir / "uncertain_pairs.txt")
    sha, dirty = git_state()
    if split_name == "test" and not force:
        if dirty:
            print("uncommitted changes: commit first, so the test run maps to one git SHA")
            return 1
        if done := sorted(out_dir.glob(f"{matcher}_test_*.json")):
            print(f"test already run ({done[0]}); --force overrides and is recorded")
            return 1

    views = [(ListingView.of(p.left), ListingView.of(p.right)) for p in chosen]
    labels = [p.label == "same" for p in chosen]
    score = SCORERS[matcher]
    if views:
        score(*views[0])  # untimed warm-up: model loading is not per-pair latency
    scored = []
    for a, b in views:
        t0 = time.perf_counter()
        confidence, clash = score(a, b)
        scored.append((confidence, clash, (time.perf_counter() - t0) * 1000))
    rows = None
    name = f"{matcher.upper()}_THRESHOLD"
    if split_name == "dev":
        rows = sweep(labels, [c for c, _, _ in scored], [bool(m) for _, m, _ in scored])
        threshold, source = best(rows)["threshold"], "best F1 on this split, optimistic"
    else:
        threshold, source = getattr(matchers, name), f"pme.matchers.{name}"
        if threshold is None:
            print(f"{name} is not set: record the dev choice in pme/matchers.py first")
            return 1

    preds = []
    for p, (confidence, clash, ms) in zip(chosen, scored, strict=True):
        result = matchers.decide(confidence, clash, threshold)
        cross = p.left.store != p.right.store
        info = {
            "pair_id": p.pair_id,
            "label": p.label,
            "neg_type": p.neg_type,
            "cross_store": cross,
            "uncertain": p.pair_id in uncertain,
        }
        preds.append(info | result.model_dump() | {"latency_ms": ms})

    yhat = [r["same_product"] for r in preds]
    cross = [i for i, r in enumerate(preds) if r["cross_store"]]
    certain = [i for i, r in enumerate(preds) if not r["uncertain"]]
    metrics = {
        "all": confusion(labels, yhat),
        "cross_store": confusion([labels[i] for i in cross], [yhat[i] for i in cross]),
        "certain": confusion([labels[i] for i in certain], [yhat[i] for i in certain]),
        "by_type": errors_by_type(chosen, yhat),
        "latency_ms_mean": sum(r["latency_ms"] for r in preds) / len(preds) if preds else 0.0,
        "cost_usd_per_pair": 0.0,  # runs locally, no API
    }
    meta = {
        "matcher": matcher,
        "split": split_name,
        "date": datetime.now().isoformat(timespec="seconds"),
        "git_sha": sha,
        "git_dirty": dirty,
        "model_id": MODEL_IDS[matcher](),
        "prompt_version": None,
        "k": 1,
        "params": {"threshold": threshold, "threshold_source": source},
        "n_pairs": len(chosen),
        "forced": force,
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{matcher}_{split_name}_{datetime.now():%Y%m%dT%H%M%S_%f}.json"
    record = {"meta": meta, "metrics": metrics, "sweep": rows, "predictions": preds}
    with out.open("x", encoding="utf-8") as f:  # "x": a results file is never overwritten
        json.dump(record, f, indent=1, ensure_ascii=False)
    print(report(meta, metrics, rows, preds, {p.pair_id: p for p in chosen}))
    print(f"\nwrote {out}")
    return 0


def report(meta: dict, metrics: dict, rows: list | None, preds: list, by_id: dict) -> str:
    p = meta["params"]
    lines = [
        f"{meta['matcher']} on {meta['split']}: {meta['n_pairs']} pairs, "
        f"threshold {p['threshold']:.3f} ({p['threshold_source']})",
        f"\n{'':12} {'n':>4} {'P':>6} {'R':>6} {'F1':>6} {'acc':>6}   tp  fp  fn  tn",
    ]
    for name in ("all", "cross_store", "certain"):
        m = metrics[name]
        lines.append(
            f"{name:12} {m['n']:>4} {m['precision']:>6.3f} {m['recall']:>6.3f} {m['f1']:>6.3f} "
            f"{m['accuracy']:>6.3f} {m['tp']:>4}{m['fp']:>4}{m['fn']:>4}{m['tn']:>4}"
            f"   (F1 if all 'same': {m['f1_if_all_same']:.3f})"
        )
    lines.append("\nwrong by type (false match for negatives, miss for same):")
    lines += [f"  {k:16} {v['wrong']:>3}/{v['n']}" for k, v in metrics["by_type"].items()]
    if rows:
        lines.append("\nbest thresholds on this split:")
        for r in sorted(rows, key=lambda r: (r["f1"], r["precision"]), reverse=True)[:5]:
            m = f"P={r['precision']:.3f} R={r['recall']:.3f} F1={r['f1']:.3f}"
            lines.append(f"  t={r['threshold']:.3f}  {m}")

    def show(title: str, picked: list) -> None:
        lines.append(f"\n{title}:")
        for r in picked:
            pair = by_id[r["pair_id"]]
            lines.append(
                f"  {r['pair_id']} {r['neg_type'] or 'same':15} score={r['confidence']:.3f}"
            )
            lines.append(f"    {pair.left.store:16} {pair.left.title[:70]}")
            lines.append(f"    {pair.right.store:16} {pair.right.title[:70]}")

    negs = [r for r in preds if r["label"] == "different" and r["same_product"]]
    misses = [r for r in preds if r["label"] == "same" and not r["same_product"]]
    show("false matches, highest score first", sorted(negs, key=lambda r: -r["confidence"])[:5])
    show("missed same pairs, lowest score first", sorted(misses, key=lambda r: r["confidence"])[:5])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pme.evaluate")
    ap.add_argument("--matcher", choices=sorted(SCORERS), required=True)
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--out-dir", type=Path, default=Path("results"))
    ap.add_argument("--force", action="store_true", help="override the test-once guard (recorded)")
    args = ap.parse_args(argv)
    return run(args.matcher, args.split, args.data_dir, args.out_dir, args.force)


if __name__ == "__main__":
    sys.exit(main())
