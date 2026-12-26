"""M2 with the API replaced by a fake: no key, no network."""

import json
from types import SimpleNamespace
from typing import get_args

import openai
import pytest
from factory import many_pairs

from pme import evaluate, llm
from pme.data import cmd_split, to_line
from pme.schema import AttrName, ListingView, MatchResult


class FakeAPI:
    """Answers from a list of (same_product, confidence) or exceptions, in call order."""

    def __init__(self, answers):
        self.answers, self.requests = list(answers), []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **kwargs):
        self.requests.append(kwargs)
        answer = self.answers.pop(0) if self.answers else (True, 0.9)
        if isinstance(answer, Exception):
            raise answer
        content = (
            answer
            if isinstance(answer, str)
            else json.dumps(
                {"same_product": answer[0], "mismatched_attributes": [], "confidence": answer[1]}
            )
        )
        message = SimpleNamespace(content=content)
        usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=500)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)], usage=usage)


A = ListingView(title="Test Phone 5G (Black, 128 GB)")
B = ListingView(title="Test Phone 5G 128 GB Black")


def connection_error():
    return openai.APIConnectionError(request=SimpleNamespace(headers={}))


def test_schema_is_strict_and_matches_match_result():
    assert set(llm.SCHEMA["properties"]) == set(MatchResult.model_fields)
    assert llm.SCHEMA["required"] == list(MatchResult.model_fields)
    assert llm.SCHEMA["additionalProperties"] is False
    assert llm.SCHEMA["properties"]["mismatched_attributes"]["items"]["enum"] == list(
        get_args(AttrName)
    )


def test_request_uses_the_frozen_prompt_and_settings():
    api = FakeAPI([(True, 0.9)])
    llm.m2_call(api, A, B)
    [req] = api.requests
    assert (req["model"], req["temperature"], req["reasoning_effort"]) == (
        "openai/gpt-oss-20b",
        0.0,
        "medium",
    )
    assert req["response_format"]["json_schema"]["strict"] is True
    assert req["messages"][0] == {"role": "system", "content": llm.PROMPT_PATH.read_text()}
    assert A.title in req["messages"][1]["content"] and B.title in req["messages"][1]["content"]


def test_answer_tokens_and_cost_are_recorded():
    r = llm.m2_call(FakeAPI([(True, 0.8)]), A, B)
    assert r["result"] == {"same_product": True, "mismatched_attributes": [], "confidence": 0.8}
    assert (r["input_tokens"], r["output_tokens"]) == (1000, 500)
    assert r["cost_usd"] == pytest.approx((1000 * 0.17 + 500 * 0.36) / 1e6)


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        json.dumps({"same_product": True, "mismatched_attributes": [], "confidence": 1.5}),
    ],
)
def test_a_bad_answer_is_recorded_not_raised(content):
    r = llm.m2_call(FakeAPI([content]), A, B)
    assert r["result"] is None and r["error"]


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "git_state", lambda: ("abc123", False))
    d = tmp_path / "data"
    d.mkdir()
    (d / "pairs.jsonl").write_text("".join(to_line(p) + "\n" for p in many_pairs(n_families=4)))
    cmd_split(d / "pairs.jsonl", d / "split.json", 0.4, 0, force=False)
    return d


def read_result(tmp_path):
    [out] = (tmp_path / "results").glob("m2_dev_*.json")
    return json.loads(out.read_text())


def test_m2_needs_a_key(data, tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert evaluate.run("m2", "dev", data, tmp_path / "results") == 1


def test_m2_reports_single_majority_consistency_and_cost(data, tmp_path):
    # first pair: runs disagree, single says "same", majority says "different"
    api = FakeAPI([(True, 0.6), (False, 0.3), (False, 0.2), (False, 0.4), (True, 0.7)])
    assert evaluate.run("m2", "dev", data, tmp_path / "results", api=api) == 0
    rec = read_result(tmp_path)
    first = rec["predictions"][0]
    assert first["single"]["same_product"] is True and first["same_product"] is False
    assert first["confidence"] == pytest.approx((0.6 + 0.3 + 0.2 + 0.4 + 0.7) / 5)
    n = rec["meta"]["n_pairs"]
    c = rec["metrics"]["consistency"]
    assert c["calls"] == 5 * n and c["failed_calls"] == 0
    assert c["pairs_all_k_agree"] == n - 1 and c["majority_differs_from_single"] == 1
    assert rec["metrics"]["cost_usd_per_pair"] == pytest.approx(
        5 * (1000 * 0.17 + 500 * 0.36) / 1e6
    )
    assert rec["meta"]["prompt_version"] == "m2_v1" and rec["meta"]["k"] == 5
    assert len(rec["meta"]["prompt_sha256"]) == 64


def test_a_failed_call_counts_as_different_and_is_counted(data, tmp_path):
    api = FakeAPI([(True, 0.9)] * 5 + [connection_error()] * 5)  # second pair: every call fails
    assert evaluate.run("m2", "dev", data, tmp_path / "results", api=api) == 0
    rec = read_result(tmp_path)
    second = rec["predictions"][1]
    assert second["same_product"] is False and second["single"] is None
    assert rec["metrics"]["consistency"]["failed_calls"] == 5


def test_failure_before_any_success_stops_the_run(data, tmp_path):
    with pytest.raises(openai.APIConnectionError):
        evaluate.run("m2", "dev", data, tmp_path / "results", api=FakeAPI([connection_error()]))
    assert not (tmp_path / "results").exists()


def rate_limited():
    # run_llm only checks the type; the real constructor needs a full HTTP response
    error = openai.RateLimitError.__new__(openai.RateLimitError)
    Exception.__init__(error, "rate limited")
    return error


def test_a_rate_limit_stops_the_run_even_after_successes(data, tmp_path):
    api = FakeAPI([(True, 0.9)] * 5 + [rate_limited()])
    with pytest.raises(openai.RateLimitError):
        evaluate.run("m2", "dev", data, tmp_path / "results", api=api)
    assert not (tmp_path / "results").exists()  # nothing half-scored is written


def test_k_and_pace_are_applied_and_recorded(data, tmp_path):
    assert evaluate.run("m2", "dev", data, tmp_path / "results", api=FakeAPI([]), k=1) == 0
    rec = read_result(tmp_path)
    assert rec["meta"]["k"] == 1 and rec["meta"]["params"]["pace_s"] == 0.0
    assert rec["metrics"]["consistency"]["calls"] == rec["meta"]["n_pairs"]
