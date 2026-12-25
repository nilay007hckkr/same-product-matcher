"""Matchers: (left, right) ListingView -> MatchResult. They never see attrs, price or labels."""

from rapidfuzz import fuzz, utils

from pme.schema import ListingView, MatchResult

# Chosen from the dev sweep (python -m pme.evaluate --matcher m0 --split dev); see DECISIONS.md.
M0_THRESHOLD: float | None = 0.6461538461538461  # results/m0_dev_20261225T110921_881534.json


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
    t = M0_THRESHOLD if threshold is None else threshold
    if t is None:
        raise ValueError("M0 threshold not set: run the dev sweep and record it first")
    s = m0_score(left, right)
    return MatchResult(same_product=s >= t, mismatched_attributes=[], confidence=s)
