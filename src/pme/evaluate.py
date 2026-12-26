"""Run a matcher on one split; write results/<matcher>_<split>_<timestamp>.json.

    uv run python -m pme.evaluate --matcher m0 --split dev
    uv run python -m pme.evaluate --matcher m1 --split test   # once, from a clean commit
    uv run --env-file .env python -m pme.evaluate --matcher m2 --split dev

M0/M1: on dev the threshold is swept and the best one applied (an in-sample, optimistic number);
on test the threshold recorded in pme.matchers is used. M2 calls the LLM k times per pair and
reports the first run ("single") and the majority vote. A test run is refused when the tree has
uncommitted changes (results/ aside) or a test result for this matcher already exists; --force
overrides that and is written into the results file.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from importlib.metadata import version
from pathlib import Path

from pme import llm, matchers
from pme.data import NEG_TYPES, check_pairs, load_pairs, load_split, split_of
from pme.schema import ListingView, Pair

MATCHERS = ("m0", "m1", "m2")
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


def summarise(pairs: list[Pair], info: list[dict], labels: list[bool], yhat: list[bool]) -> dict:
    """The same metrics on all pairs, cross-store pairs only, and the certain pairs only."""

    def on(keep: list[int]) -> dict:
        return confusion([labels[i] for i in keep], [yhat[i] for i in keep])

    return {
        "all": confusion(labels, yhat),
        "cross_store": on([i for i, r in enumerate(info) if r["cross_store"]]),
        "certain": on([i for i, r in enumerate(info) if not r["uncertain"]]),
        "by_type": errors_by_type(pairs, yhat),
    }


def run_threshold(matcher, split_name, pairs, views, info, labels):
    """M0/M1: score every pair, then decide with a threshold. None if no threshold is recorded."""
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
            return None
    preds = [
        i | matchers.decide(c, clash, threshold).model_dump() | {"latency_ms": ms}
        for i, (c, clash, ms) in zip(info, scored, strict=True)
    ]
    metrics = summarise(pairs, info, labels, [r["same_product"] for r in preds]) | {
        "latency_ms_mean": sum(r["latency_ms"] for r in preds) / len(preds) if preds else 0.0,
        "cost_usd_per_pair": 0.0,  # runs locally, no API
    }
    meta = {
        "model_id": MODEL_IDS[matcher](),
        "prompt_version": None,
        "k": 1,
        "params": {"threshold": threshold, "threshold_source": source},
    }
    return preds, metrics, meta, rows


def run_llm(pairs, views, info, labels, api, k=llm.K, pace=0.0):
    """M2: k calls per pair, `pace` seconds apart. A failed call counts as "different"."""
    import openai

    preds, any_ok = [], False
    for i, (a, b) in zip(info, views, strict=True):
        runs = []
        for _ in range(k):
            try:
                runs.append(llm.m2_call(api, a, b))
            except openai.APIError as e:
                # a rate limit or nothing working yet is a setup problem, not a flaky answer:
                # stop and write nothing rather than score it as "different"
                if isinstance(e, openai.RateLimitError) or not any_ok:
                    raise
                runs.append({"result": None, "error": f"{type(e).__name__}: {e}"})
            any_ok = any_ok or runs[-1]["result"] is not None
            time.sleep(pace)
        ok = [r["result"] for r in runs if r["result"]]
        votes = [r["same_product"] for r in ok]
        majority = sum(votes) > len(votes) / 2  # no answers, or a tie after failures: different
        agree = next((r for r in ok if r["same_product"] == majority), None)
        preds.append(
            i
            | {
                "same_product": majority,
                "mismatched_attributes": agree["mismatched_attributes"] if agree else [],
                "confidence": sum(r["confidence"] for r in ok) / len(ok) if ok else 0.0,
                "single": runs[0]["result"],  # the first run is what one call would answer
                "runs": runs,
            }
        )
    calls = [r for p in preds for r in p["runs"]]
    single = [bool(p["single"] and p["single"]["same_product"]) for p in preds]
    answered = [p for p in preds if all(r["result"] for r in p["runs"])]
    total_cost = sum(r.get("cost_usd", 0.0) for r in calls)
    metrics = {
        "single": summarise(pairs, info, labels, single),
        "majority": summarise(pairs, info, labels, [p["same_product"] for p in preds]),
        "consistency": {
            "pairs_all_k_agree": sum(
                len({r["result"]["same_product"] for r in p["runs"]}) == 1 for p in answered
            ),
            "pairs_all_k_answered": len(answered),
            "majority_differs_from_single": sum(
                p["same_product"] != s for p, s in zip(preds, single, strict=True)
            ),
            "failed_calls": sum(r["result"] is None for r in calls),
            "calls": len(calls),
        },
        "latency_ms_mean": sum(r.get("latency_ms", 0.0) for r in calls) / len(calls)
        if calls
        else 0.0,
        "tokens": {
            "input": sum(r.get("input_tokens", 0) for r in calls),
            "output": sum(r.get("output_tokens", 0) for r in calls),
        },
        "cost_usd_per_call": total_cost / len(calls) if calls else 0.0,
        "cost_usd_per_pair": total_cost / len(preds) if preds else 0.0,  # all k calls
    }
    meta = {
        "model_id": llm.MODEL,
        "prompt_version": llm.PROMPT_VERSION,
        "prompt_sha256": llm.prompt_sha256(),
        "k": k,
        "params": {
            "pace_s": pace,
            "temperature": llm.TEMPERATURE,
            "reasoning_effort": llm.REASONING_EFFORT,
            "base_url": llm.BASE_URL,
            "price_usd_per_1m_tokens": {"input": llm.PRICE_IN, "output": llm.PRICE_OUT},
            "failed_call": "counts as different",
        },
    }
    return preds, metrics, meta, None


def run(
    matcher: str,
    split_name: str,
    data_dir: Path,
    out_dir: Path,
    force: bool = False,
    api=None,
    k: int = llm.K,
    pace: float = 0.0,
) -> int:
    pairs, errors = load_pairs(data_dir / "pairs.jsonl")
    if errors or check_pairs(pairs)[0]:
        print("pairs.jsonl has errors: run python -m pme.data validate")
        return 1
    split = load_split(data_dir / "split.json")
    if not split:
        print("no split.json: without it every family counts as dev, future test pairs included")
        return 1
    if matcher == "m2" and api is None and not os.environ.get("GROQ_API_KEY"):
        print("GROQ_API_KEY not set: copy .env.example to .env, fill it in, and run with")
        print("  uv run --env-file .env python -m pme.evaluate --matcher m2 --split ...")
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
    info = [
        {
            "pair_id": p.pair_id,
            "label": p.label,
            "neg_type": p.neg_type,
            "cross_store": p.left.store != p.right.store,
            "uncertain": p.pair_id in uncertain,
        }
        for p in chosen
    ]
    if matcher == "m2":
        done_run = run_llm(chosen, views, info, labels, api or llm.client(), k, pace)
    else:
        done_run = run_threshold(matcher, split_name, chosen, views, info, labels)
        if done_run is None:
            return 1
    preds, metrics, matcher_meta, rows = done_run
    meta = {
        "matcher": matcher,
        "split": split_name,
        "date": datetime.now().isoformat(timespec="seconds"),
        "git_sha": sha,
        "git_dirty": dirty,
        **matcher_meta,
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


def table(m: dict) -> list[str]:
    lines = [f"{'':12} {'n':>4} {'P':>6} {'R':>6} {'F1':>6} {'acc':>6}   tp  fp  fn  tn"]
    for name in ("all", "cross_store", "certain"):
        c = m[name]
        lines.append(
            f"{name:12} {c['n']:>4} {c['precision']:>6.3f} {c['recall']:>6.3f} {c['f1']:>6.3f} "
            f"{c['accuracy']:>6.3f} {c['tp']:>4}{c['fp']:>4}{c['fn']:>4}{c['tn']:>4}"
            f"   (F1 if all 'same': {c['f1_if_all_same']:.3f})"
        )
    lines.append("wrong by type (false match for negatives, miss for same):")
    lines += [f"  {k:16} {v['wrong']:>3}/{v['n']}" for k, v in m["by_type"].items()]
    return lines


def report(meta: dict, metrics: dict, rows: list | None, preds: list, by_id: dict) -> str:
    p = meta["params"]
    head = f"{meta['matcher']} on {meta['split']}: {meta['n_pairs']} pairs, "
    if "threshold" in p:
        lines = [head + f"threshold {p['threshold']:.3f} ({p['threshold_source']})", ""]
        lines += table(metrics)
    else:
        lines = [head + f"{meta['model_id']}, {meta['prompt_version']}, k={meta['k']}"]
        for name in ("single", "majority") if meta["k"] > 1 else ("single",):
            lines += [
                "",
                f"-- {name} run" if name == "single" else "-- majority of k",
                *table(metrics[name]),
            ]
        c = metrics["consistency"]
        agree = (
            f"all k runs agree on {c['pairs_all_k_agree']}/{c['pairs_all_k_answered']} pairs; "
            f"majority differs from the single run on {c['majority_differs_from_single']}"
            if meta["k"] > 1
            else "run-to-run consistency not measured (k=1)"
        )
        lines += [
            "",
            f"{agree}; failed calls {c['failed_calls']}/{c['calls']}",
            f"latency {metrics['latency_ms_mean']:.0f} ms/call, "
            f"cost ${metrics['cost_usd_per_pair']:.5f}/pair (all k calls)",
        ]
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
    ap.add_argument("--matcher", choices=MATCHERS, required=True)
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--out-dir", type=Path, default=Path("results"))
    ap.add_argument("--force", action="store_true", help="override the test-once guard (recorded)")
    ap.add_argument("--k", type=int, default=llm.K, help="m2: calls per pair (recorded)")
    ap.add_argument("--pace", type=float, default=0.0, help="m2: seconds between calls")
    args = ap.parse_args(argv)
    return run(
        args.matcher, args.split, args.data_dir, args.out_dir, args.force, k=args.k, pace=args.pace
    )


if __name__ == "__main__":
    sys.exit(main())
