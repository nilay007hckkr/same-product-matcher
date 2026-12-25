# pme: same-product matching for Indian e-commerce listings

A price comparison is only useful if both prices belong to the same product. Two store listings
can share almost every word and still be different products: 128 GB vs 256 GB, salted vs
unsalted, 2 x 250 g vs 500 g. This repo asks one question and tries to answer it with evidence:

> Does an LLM matcher beat a rules + embeddings matcher at deciding whether two listings are the
> same product (same model, variant, condition and pack size)?

## Status (2026-12-25): no answer yet

| step | state |
|---|---|
| dataset v0, family split, uncertain pairs fixed | done |
| M0 and M1 built and tuned on dev | done |
| M2 (LLM) built and tested against a mocked API | done, **not run**: no API key on the build machine |
| blind relabel of every test pair by the author | **pending**: the test answer key waits for it |
| page re-check of the 15 uncertain pairs | **pending** |
| test runs and the M1 vs M2 comparison | **pending**: the test split has not been used |

The dev numbers below come from the split the thresholds were tuned on. They are not the answer.

## Data

- 165 listing pairs in 42 product families: 69 "same", 96 "different". Stores: Flipkart (151
  listing slots), Blinkit (91), Amazon.in (69), Croma (11), Reliance Digital (8). BigBasket and
  Zepto showed access-denied or challenge pages at collection time and were skipped.
- Each listing was read once from its own product page on 2026-12-23. The record keeps the store,
  title, URL, price, date and the attributes from the spec table; no images. Pages behind a login
  or a challenge were skipped.
- Labelling rules: [data/LABELING.md](data/LABELING.md). Every decision about the data is a line in
  [DECISIONS.md](DECISIONS.md).
- First-pass labels: TODO(author): say who produced them. The author relabels every test pair
  blind before any test run, and kappa between the two passes is reported.
- Split by family before any matcher ran (40% dev, seed 0), so no product family is in both.

| type | all | dev | test |
|---|---|---|---|
| same | 69 | 28 | 41 |
| colour | 19 | 10 | 9 |
| different_model | 25 | 13 | 12 |
| pack_size | 16 | 7 | 9 |
| multi (2+ attributes differ) | 12 | 4 | 8 |
| storage | 11 | 2 | 9 |
| ram | 8 | 2 | 6 |
| bundle | 5 | 1 | 4 |

**Limits.** The set is small: 98 test pairs can only show gaps of about 8 to 12 accuracy points (see
DECISIONS.md). Everything was collected on one day. There are no condition, region, model-year or
unrelated negatives. All 30 same-store pairs are "different", so matchers see titles only, without
the store name. Some Flipkart grocery prices are clearly wrong as shown (e.g. a 4 kg oil at Rs 130);
price is not used. 15 labels are judgement calls that could not be checked on the page; every
result is reported with and without them.

## Matchers

All three see only the two titles and return `{same_product, mismatched_attributes, confidence}`.

- **M0, baseline:** rapidfuzz `token_set_ratio` on lowercased titles, with a threshold tuned on dev.
- **M1, rules + embeddings:** a title parser ([src/pme/attrs.py](src/pme/attrs.py)) reads
  storage, RAM, colour family, year or generation, condition, pack size and count, bundle, region
  and model numbers. Any clash means "different". Otherwise "same" if the MiniLM
  (all-MiniLM-L6-v2, pinned) cosine similarity reaches a threshold tuned on dev.
- **M2, LLM:** Groq `openai/gpt-oss-20b` with a strict JSON schema, temperature 0, the frozen
  prompt [prompts/m2_v1.txt](prompts/m2_v1.txt), called 5 times per pair. It reports the first
  call and the majority of the 5.

## Results on dev (tuning split, in-sample)

| matcher | P | R | F1 [95% CI, by family] | acc | F1 cross-store | F1 certain | ms/pair |
|---|---|---|---|---|---|---|---|
| answer "same" always | 0.418 | 1.000 | 0.589 | 0.418 | 0.651 | 0.552 | - |
| M0 | 0.446 | 0.893 | 0.595 [0.485, 0.673] | 0.493 | 0.667 | 0.553 | 0.0 |
| M1 | 0.703 | 0.929 | 0.800 [0.667, 0.906] | 0.806 | 0.825 | 0.772 | 5.9 |

| type (n on dev) | M0 wrong | M1 wrong |
|---|---|---|
| same (28): missed | 3 | 2 |
| colour (10) | 7 | 4 |
| different_model (13) | 9 | 7 |
| pack_size (7) | 7 | 0 |
| multi (4) | 4 | 0 |
| storage (2) / ram (2) / bundle (1) | 2 / 2 / 0 | 0 / 0 / 0 |

Full tables with Wilson CIs: [results/comparison_dev.md](results/comparison_dev.md).

## What the dev split already shows

- **M0 is barely better than answering "same" every time** (F1 0.595 vs 0.589). Word overlap can't
  tell 128 GB from 256 GB.
- **M1's gain comes from the rules, not from the embeddings.** With the similarity threshold at 0,
  meaning rules only, M1 reaches the same dev F1 of 0.800.
- **What M1 still gets wrong:** variants that differ by a word, not a number (Salted vs
  Unsalted butter, Lite vs Superlite salt, Original vs Skincare hand wash), and colour negatives
  where one title names no colour, which no title-only matcher can decide.
- **One rule broke on real titles:** " + " was read as a bundle until "50MP + 13MP Camera" showed
  up. It now needs a word after the "+".

## Reproduce

```sh
uv sync
uv run python -m pme.data validate
uv run python -m pme.evaluate --matcher m0 --split dev
uv run python -m pme.evaluate --matcher m1 --split dev
uv run --env-file .env python -m pme.evaluate --matcher m2 --split dev   # needs GROQ_API_KEY
uv run python -m pme.compare --split dev
uv run pytest
```

Every results file records the date, git SHA, whether there were uncommitted changes, the model
id, the prompt version and hash, k, the threshold and where it came from, and every prediction. A
test run is refused with uncommitted changes or if that matcher has already been run on test.

## Remaining steps, in order

1. Blind relabel of every test pair: `uv run python -m pme.data relabel --split test --frac 1.0`,
   then `uv run python -m pme.data kappa`. Settle each disagreement on the product page, log it in
   DECISIONS.md, and commit.
2. Re-check the 15 pairs in `data/uncertain_pairs.txt` on their pages; log any change.
3. Add `GROQ_API_KEY` to `.env` (from `.env.example`), run M2 on dev, read its errors, and only
   then decide whether the prompt stays at v1. A change means a new `m2_v2.txt` and a line in
   DECISIONS.md.
4. Run each matcher on test once (`--split test`), then `uv run python -m pme.compare --split test`.
5. Report the comparison as it comes out, including "can't tell" if the CI includes 0.

## What I'd do next

More families (to resolve gaps smaller than about 10 points), negatives for condition, region and
model year, a left/right order-swap check for the LLM, and a variant of each matcher that also
sees the spec table, since many errors come from titles that leave the attribute out.
