"""Compare matchers on one split from their results files; write results/comparison_<split>.md.

    uv run python -m pme.compare --split test

Uses the latest results file of each matcher. Every file must hold the same pairs with the same
labels; if labels were fixed after a run, that run must be redone. Statistics come from the
whose-noise toolkit (pinned in pyproject.toml): exact McNemar on per-pair correctness, and a
bootstrap over product families (pairs of one family are correlated) for F1 and its difference.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from scipy import stats
from whose_noise.metrics import cluster_bootstrap_ci, mcnemar_exact, wilson_ci

from pme.data import load_pairs
from pme.evaluate import confusion

N_BOOT, SEED, ALPHA = 10_000, 0, 0.05
PAIRS_TO_COMPARE = [("m0", "m1"), ("m1", "m2 single"), ("m1", "m2 majority")]


def load_systems(out_dir: Path, split: str) -> dict[str, dict]:
    """name -> {file, preds, run_metrics, metrics, pred: {pair_id: same?}}; M2 gives two."""
    systems = {}
    for matcher in ("m0", "m1", "m2"):
        files = sorted(out_dir.glob(f"{matcher}_{split}_*.json"))
        if not files:
            continue
        rec = json.loads(files[-1].read_text(encoding="utf-8"))
        base = {"file": files[-1].name, "preds": rec["predictions"], "run_metrics": rec["metrics"]}
        if matcher == "m2":
            preds = base["preds"]
            single = {
                r["pair_id"]: bool(r["single"] and r["single"]["same_product"]) for r in preds
            }
            majority = {r["pair_id"]: r["same_product"] for r in preds}
            systems["m2 single"] = base | {"metrics": rec["metrics"]["single"], "pred": single}
            if rec["meta"]["k"] > 1:  # with one call per pair the majority is the single run
                systems["m2 majority"] = base | {
                    "metrics": rec["metrics"]["majority"],
                    "pred": majority,
                }
        else:
            pred = {r["pair_id"]: r["same_product"] for r in base["preds"]}
            systems[matcher] = base | {"metrics": rec["metrics"], "pred": pred}
    return systems


def gold_labels(systems: dict[str, dict]) -> dict[str, bool]:
    """The labels every system was scored on; they must agree."""
    seen = {}
    for name, s in systems.items():
        labels = {r["pair_id"]: r["label"] == "same" for r in s["preds"]}
        if seen and labels != seen:
            raise ValueError(f"{name} was scored on different pairs or labels: re-run it")
        seen = labels
    return seen


def f1(rows: list[tuple]) -> float:
    return confusion([r[0] for r in rows], [r[1] for r in rows])["f1"]


def by_family(ids: list[str], family: dict[str, str], row) -> dict[str, list]:
    out = defaultdict(list)
    for pid in ids:
        out[family[pid]].append(row(pid))
    return dict(out)


def flat(outcomes) -> list[tuple]:
    return [r for rows in outcomes.values() for r in rows]


def f1_ci(pred: dict, gold: dict, family: dict) -> tuple[float, float, float]:
    # The rows are (label, prediction) tuples, not the 0/1 trials whose-noise documents; its
    # cluster bootstrap only regroups them by family and hands them to stat_fn.
    outcomes = by_family(sorted(gold), family, lambda pid: (gold[pid], pred[pid]))
    return cluster_bootstrap_ci(outcomes, lambda o: f1(flat(o)), N_BOOT, ALPHA, SEED)


def min_detectable(n_discordant: int, alpha: float = ALPHA) -> int | None:
    """Smallest |b10 - b01| exact McNemar calls significant with this many discordant pairs."""
    for k in range((n_discordant + 1) // 2, n_discordant + 1):
        if stats.binomtest(k, n_discordant, 0.5).pvalue < alpha:
            return 2 * k - n_discordant
    return None  # even a one-sided split is not significant


def paired(a: dict, b: dict, gold: dict, family: dict) -> dict:
    """B vs A on the same pairs: McNemar on correctness and a family bootstrap of F1(B)-F1(A)."""
    ids = sorted(gold)
    b01, b10, p = mcnemar_exact(
        {pid: a[pid] == gold[pid] for pid in ids}, {pid: b[pid] == gold[pid] for pid in ids}
    )
    outcomes = by_family(ids, family, lambda pid: (gold[pid], a[pid], b[pid]))

    def diff(o) -> float:
        rows = flat(o)
        return f1([(y, pb) for y, _, pb in rows]) - f1([(y, pa) for y, pa, _ in rows])

    d, lo, hi = cluster_bootstrap_ci(outcomes, diff, N_BOOT, ALPHA, SEED)
    need = min_detectable(b01 + b10)
    return {
        "a_wrong_b_right": b01,
        "a_right_b_wrong": b10,
        "mcnemar_p": p,
        "f1_diff": d,
        "ci": (lo, hi),
        "min_detectable_pairs": need,
        "verdict": "no winner: the CI includes 0"
        if lo <= 0 <= hi
        else ("B ahead" if lo > 0 else "A ahead") + ": the CI excludes 0",
    }


def ci_text(lo: float, hi: float) -> str:
    return f"[{lo:.3f}, {hi:.3f}]"


def report(split: str, systems: dict, gold: dict, family: dict, titles: dict) -> str:
    n = len(gold)
    lines = [
        f"# Comparison on {split} ({n} pairs, {len(set(family[p] for p in gold))} families)",
        "",
    ]
    if split == "dev":
        lines += ["Dev is the tuning split: these numbers are in-sample and optimistic.", ""]
    lines += [
        "| matcher | P | R | F1 [95% CI, by family] | acc | F1 cross-store | F1 certain | ms/pair | $/pair |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for name, s in systems.items():
        m = s["metrics"]
        point, lo, hi = f1_ci(s["pred"], gold, family)
        cost, ms = s["run_metrics"]["cost_usd_per_pair"], s["run_metrics"]["latency_ms_mean"]
        a = m["all"]
        lines.append(
            f"| {name} | {a['precision']:.3f} | {a['recall']:.3f} | {point:.3f} {ci_text(lo, hi)} "
            f"| {a['accuracy']:.3f} | {m['cross_store']['f1']:.3f} | {m['certain']['f1']:.3f} "
            f"| {ms:.1f} | {cost:.5f} |"
        )
    pos = sum(gold.values()) / n
    lines += ["", f'Answering "same" for every pair scores F1 {2 * pos / (1 + pos):.3f}.', ""]
    if "m2 single" in systems:
        lines.append("M2 costs and latency are per pair for all k calls; latency is per call.")
        lines.append("")

    first = next(iter(systems.values()))["metrics"]["by_type"]  # same pairs in every system
    lines += [
        "## Errors by type (false-match rate for negatives, miss rate for same; Wilson 95% CI)",
        "",
        "| type | n | " + " | ".join(systems) + " |",
        "|---|---|" + "---|" * len(systems),
    ]
    for t, row in first.items():
        cells = []
        for s in systems.values():
            v = s["metrics"]["by_type"][t]
            lo, hi = wilson_ci(v["wrong"], v["n"])
            cells.append(f"{v['wrong']}/{v['n']} {ci_text(lo, hi)}")
        lines.append(f"| {t} | {row['n']} | " + " | ".join(cells) + " |")

    lines += [
        "",
        "Wilson intervals treat pairs as independent; pairs of one family are not, so they run narrow.",
        "",
        "## Paired comparisons (same pairs; B minus A)",
        "",
    ]
    lines += [
        "| A | B | A wrong, B right | A right, B wrong | McNemar p | F1(B)-F1(A) [95% CI] | needed gap | verdict |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for a_name, b_name in PAIRS_TO_COMPARE:
        if a_name in systems and b_name in systems:
            r = paired(systems[a_name]["pred"], systems[b_name]["pred"], gold, family)
            need = (
                "none possible"
                if r["min_detectable_pairs"] is None
                else f"{r['min_detectable_pairs']} pairs"
            )
            lines.append(
                f"| {a_name} | {b_name} | {r['a_wrong_b_right']} | {r['a_right_b_wrong']} "
                f"| {r['mcnemar_p']:.3f} | {r['f1_diff']:+.3f} {ci_text(*r['ci'])} | {need} | {r['verdict']} |"
            )
    lines += [
        "",
        "McNemar also treats pairs as independent; the family-bootstrap CI is the main evidence.",
        "No winner is named when that CI includes 0.",
        "",
        '"Needed gap": with this many disagreeing pairs, exact McNemar reaches p < 0.05 only if one',
        f"matcher wins at least this many more of them. As accuracy on {n} pairs, that is the gap / {n}.",
        "",
        f"Smallest detectable gap on {n} pairs, by number of disagreeing pairs:",
        "",
        "| disagreeing pairs | needed gap | as accuracy |",
        "|---|---|---|",
    ]
    for d in (5, 10, 15, 20, 30, 40):
        need = min_detectable(d)
        lines.append(
            f"| {d} | {need if need is not None else 'none possible'} | {'-' if need is None else f'{need / n:.1%}'} |"
        )

    if "m2 single" in systems and "m2 majority" not in systems:
        lines += ["", "## M2 run-to-run consistency", "", "Not measured: one call per pair (k=1)."]
    if "m2 majority" in systems:
        c = systems["m2 single"]["run_metrics"]["consistency"]
        lines += [
            "",
            "## M2 run-to-run consistency",
            "",
            f"All k runs agree on {c['pairs_all_k_agree']} of {c['pairs_all_k_answered']} fully answered pairs; "
            f"the majority differs from the single run on {c['majority_differs_from_single']} pairs; "
            f"failed calls: {c['failed_calls']} of {c['calls']}.",
        ]

    lines += ["", "## Failure examples", ""]
    for name, s in systems.items():
        rows = {r["pair_id"]: r for r in s["preds"]}
        wrong = [pid for pid in sorted(gold) if s["pred"][pid] != gold[pid]]
        fm = [pid for pid in wrong if not gold[pid]][:3]
        miss = [pid for pid in wrong if gold[pid]][:2]
        lines.append(f"### {name}: {len(wrong)} wrong")
        for pid in fm + miss:
            r = rows[pid]
            kind = f"false match ({r['neg_type']})" if not gold[pid] else "missed same"
            flagged = ", ".join(r.get("mismatched_attributes") or []) or "none"
            lines.append(f"- {pid}, {kind}, flagged: {flagged}, score {r['confidence']:.2f}")
            lines.append(f"  - {titles[pid][0]}")
            lines.append(f"  - {titles[pid][1]}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pme.compare")
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--data-dir", type=Path, default=Path("data"))
    ap.add_argument("--out-dir", type=Path, default=Path("results"))
    args = ap.parse_args(argv)
    systems = load_systems(args.out_dir, args.split)
    if not systems:
        print(f"no results for {args.split}")
        return 1
    pairs, _ = load_pairs(args.data_dir / "pairs.jsonl")
    family = {p.pair_id: p.family_id for p in pairs}
    titles = {p.pair_id: (p.left.title, p.right.title) for p in pairs}
    text = report(args.split, systems, gold_labels(systems), family, titles)
    out = args.out_dir / f"comparison_{args.split}.md"
    out.write_text(text + "\n", encoding="utf-8")
    print(text, f"\nwrote {out}", sep="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
