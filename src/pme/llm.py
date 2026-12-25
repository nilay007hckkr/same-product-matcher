"""M2: an LLM decides from the two titles, with strict JSON-schema output (Groq gpt-oss-20b).

Needs GROQ_API_KEY in the environment: uv run --env-file .env python -m pme.evaluate ...
"""

import hashlib
import json
import os
import time
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from pme.schema import AttrName, ListingView, MatchResult

MODEL = "openai/gpt-oss-20b"
BASE_URL = "https://api.groq.com/openai/v1"
TEMPERATURE = 0.0
REASONING_EFFORT = "medium"  # the model's default; not tuned
K = 5  # runs per pair, to measure run-to-run variation
PROMPT_VERSION = "m2_v1"
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / f"{PROMPT_VERSION}.txt"
# USD per 1M tokens, from https://console.groq.com/docs/model/openai/gpt-oss-20b on 2026-12-25
PRICE_IN, PRICE_OUT = 0.17, 0.36

# Strict mode needs every field required and no extra keys (Groq structured-outputs docs).
# The 0..1 range of confidence is checked by MatchResult afterwards, not by the schema.
SCHEMA = {
    "type": "object",
    "properties": {
        "same_product": {"type": "boolean"},
        "mismatched_attributes": {
            "type": "array",
            "items": {"type": "string", "enum": list(get_args(AttrName))},
        },
        "confidence": {"type": "number"},
    },
    "required": ["same_product", "mismatched_attributes", "confidence"],
    "additionalProperties": False,
}


def prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def prompt_sha256() -> str:
    return hashlib.sha256(PROMPT_PATH.read_bytes()).hexdigest()


def client():
    from openai import OpenAI  # Groq serves the OpenAI chat-completions API

    return OpenAI(base_url=BASE_URL, api_key=os.environ["GROQ_API_KEY"], max_retries=8)


def m2_call(api, left: ListingView, right: ListingView) -> dict:
    """One call. Returns the result (or the error) with raw output, tokens, latency and cost."""
    t0 = time.perf_counter()
    response = api.chat.completions.create(
        model=MODEL,
        temperature=TEMPERATURE,
        reasoning_effort=REASONING_EFFORT,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "match_result", "strict": True, "schema": SCHEMA},
        },
        messages=[
            {"role": "system", "content": prompt()},
            {"role": "user", "content": f"Listing A: {left.title}\nListing B: {right.title}"},
        ],
    )
    ms = (time.perf_counter() - t0) * 1000
    raw = response.choices[0].message.content
    tokens_in, tokens_out = response.usage.prompt_tokens, response.usage.completion_tokens
    record = {
        "raw": raw,
        "latency_ms": ms,
        "input_tokens": tokens_in,
        "output_tokens": tokens_out,  # includes the hidden reasoning tokens
        "cost_usd": (tokens_in * PRICE_IN + tokens_out * PRICE_OUT) / 1e6,
    }
    try:
        return record | {"result": MatchResult.model_validate(json.loads(raw)).model_dump()}
    except (json.JSONDecodeError, ValidationError) as e:  # a bad answer is data, not a crash
        return record | {"result": None, "error": str(e)}
