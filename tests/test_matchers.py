import pytest

from pme import matchers
from pme.matchers import m0, m0_score
from pme.schema import ListingView, MatchResult


def v(title: str) -> ListingView:
    return ListingView(title=title)


def test_matchers_see_the_title_only():
    assert set(ListingView.model_fields) == {"title"}


def test_m0_ignores_case_punctuation_and_word_order():
    a = v("SAMSUNG Galaxy M35 5G (Blue, 128 GB)")
    b = v("Samsung Galaxy M35 5G 128 GB Blue")
    assert m0_score(a, b) > 0.95


def test_m0_scores_a_word_subset_as_identical():
    # the known blind spot: a title without the variant matches every variant
    assert m0_score(v("Test Butter"), v("Test Butter (500 g)")) == 1.0


def test_m0_ranks_unrelated_titles_low():
    same = m0_score(v("Test Phone 5G (Black, 128 GB)"), v("Test Phone 5G 128 GB Black"))
    other = m0_score(v("Test Phone 5G (Black, 128 GB)"), v("Instant Coffee Jar (100 g)"))
    assert other < 0.5 < same


def test_m0_uses_the_threshold():
    a, b = v("Test Phone 5G 128 GB"), v("Test Phone 5G 256 GB")
    s = m0_score(a, b)
    assert m0(a, b, threshold=s) == MatchResult(
        same_product=True, mismatched_attributes=[], confidence=s
    )
    assert m0(a, b, threshold=s + 0.01).same_product is False


def test_m0_refuses_to_run_without_a_threshold(monkeypatch):
    monkeypatch.setattr(matchers, "M0_THRESHOLD", None)
    with pytest.raises(ValueError, match="threshold not set"):
        m0(v("a"), v("b"))
