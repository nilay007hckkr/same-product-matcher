"""Matchers: (left, right) ListingView -> MatchResult. They never see attrs, price or labels.

M0 and M1 first score a pair: score(left, right) -> (confidence, mismatched attributes).
A threshold chosen on dev then decides: same product = no mismatch and confidence >= threshold.
"""

import functools

from rapidfuzz import fuzz, utils

from pme import attrs
from pme.schema import ListingView, MatchResult

# Chosen from the dev sweeps (python -m pme.evaluate --matcher m0|m1 --split dev); see DECISIONS.md.
M0_THRESHOLD: float | None = 0.6461538461538461  # results/m0_dev_20261225T110921_881534.json
M1_THRESHOLD: float | None = 0.5713995695114136  # results/m1_dev_20261225T111741_256005.json

MINILM = "sentence-transformers/all-MiniLM-L6-v2"
MINILM_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"  # pinned: same weights every run


def decide(confidence: float, mismatched: list[str], threshold: float | None) -> MatchResult:
    if threshold is None:
        raise ValueError("threshold not set: run the dev sweep and record it first")
    return MatchResult(
        same_product=not mismatched and confidence >= threshold,
        mismatched_attributes=mismatched,
        confidence=confidence,
    )


def m0_score(left: ListingView, right: ListingView) -> float:
    """Word-overlap similarity of the two titles, 0..1, ignoring word order, case and punctuation.

    token_set_ratio scores 1.0 when one title's words are a subset of the other's, so a short
    title that omits the variant matches every variant: a known limit of this baseline.
    """
    # rapidfuzz 4 applies no preprocessing by default: without default_process, case and
    # punctuation alone push the same phone's titles from 0.98 to 0.62
    return fuzz.token_set_ratio(left.title, right.title, processor=utils.default_process) / 100


def m0(left: ListingView, right: ListingView, threshold: float | None = None) -> MatchResult:
    """M0 baseline: same product when the title similarity reaches the threshold."""
    return decide(m0_score(left, right), [], M0_THRESHOLD if threshold is None else threshold)


@functools.cache
def load_encoder():
    from sentence_transformers import SentenceTransformer  # heavy: imported only when M1 runs

    return SentenceTransformer(MINILM, revision=MINILM_REVISION, device="cpu")


def title_similarity(a: str, b: str) -> float:
    """Cosine similarity of the two titles' MiniLM embeddings, clipped to 0..1."""
    ea, eb = load_encoder().encode([a, b], normalize_embeddings=True)
    return min(1.0, max(0.0, float(ea @ eb)))


def m1_score(left: ListingView, right: ListingView) -> tuple[float, list[str]]:
    """Any attribute clash in the titles gives confidence 0; otherwise the MiniLM similarity."""
    clash = attrs.mismatches(attrs.parse(left.title), attrs.parse(right.title))
    return (0.0 if clash else title_similarity(left.title, right.title)), clash


def m1(left: ListingView, right: ListingView, threshold: float | None = None) -> MatchResult:
    """M1: rules first (any clash means different), then a threshold on title similarity."""
    confidence, clash = m1_score(left, right)
    return decide(confidence, clash, M1_THRESHOLD if threshold is None else threshold)
