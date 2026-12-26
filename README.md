# pme: same-product matching for Indian e-commerce listings

A price comparison is only useful if both prices belong to the same product. Two store listings
can share almost every word and still be different products: 128 GB vs 256 GB, salted vs
unsalted, 2 x 250 g vs 500 g. This repo asks one question and tries to answer it with evidence:

> Does an LLM matcher beat a rules + embeddings matcher at deciding whether two listings are the
> same product (same model, variant, condition and pack size)?

## Answer (2026-12-26): yes, on this data, with caveats

On 98 held-out pairs, **the LLM matcher (M2, one call per pair) beats rules + embeddings (M1)**:
F1 0.911 vs 0.804, difference +0.107, 95% CI [0.034, 0.181] from a family bootstrap; exact
McNemar 18 vs 5 discordant pairs, p = 0.011. The CI excludes 0.

The caveats matter as much as the number:

- **The labels are first-pass labels, only partly verified.** My blind relabel covered 15 of 98
  test pairs (kappa 0.286, see Data). Because the first pass was automated, an LLM matcher
  could be favoured by sharing its judgement.
- **M2 ran once per pair** (k=1). My Groq account allows 100 requests a day, so run-to-run
  consistency was not measured, and there was no M2 dev run.
- **M2 is about 180 times slower than M1, and not free:** about 1.1 s and $0.00016 per pair,
  against 6 ms and nothing for M1.
- **The two fail in opposite ways.** M1 never misses a true match but makes 20 false matches. M2
  makes 2 false matches and misses 5 true matches, 4 of them judgement-call pairs.

| step | state |
|---|---|
| dataset v0, family split, uncertain pairs fixed | done |
| M0 and M1 tuned on dev, then run once on test | done |
| M2 run once on test, one call per pair | done |
| blind relabel of the test pairs | **partial**: 15 of 98 (kappa 0.286) |
| page re-check of the 16 uncertain pairs | **pending** |
| M2 run-to-run consistency (k=5) | **pending**: about 490 more requests |

## Data

- 165 listing pairs in 42 product families: 69 "same", 96 "different". Stores: Flipkart (151
  listing slots), Blinkit (91), Amazon.in (69), Croma (11), Reliance Digital (8). BigBasket and
  Zepto showed access-denied or challenge pages at collection time and were skipped.
- Each listing was read once from its own product page on 2026-12-23. The record keeps the store,
  title, URL, price, date and the attributes from the spec table; no images. Pages behind a login
  or a challenge were skipped.
- Labelling rules: [data/LABELING.md](data/LABELING.md). Every decision about the data is a line in
  [DECISIONS.md](DECISIONS.md).
- First-pass labels: I made them with an automated labelling pass when the pairs were collected.
  I relabelled 15 of the 98 test pairs blind: agreement 9 of 15, kappa 0.286. In 5 of the 6
  disagreements the difference is printed in the titles (e.g. 512 GB vs 256 GB) and my blind label
  said "same", a slip. The sixth (p0139) needs the page. Test results therefore use the first-pass
  labels, stated as unverified.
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
price is not used. 16 labels are judgement calls that could not be checked on the page; every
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

## Results on test (98 pairs, 25 families; run once, first-pass labels)

| matcher | P | R | F1 [95% CI, by family] | acc | F1 cross-store | F1 certain | ms/pair |
|---|---|---|---|---|---|---|---|
| answer "same" always | 0.418 | 1.000 | 0.590 | 0.418 | 0.695 | 0.530 | - |
| M0 | 0.441 | 1.000 | 0.612 [0.530, 0.681] | 0.469 | 0.726 | 0.554 | 0.0 |
| M1 | 0.672 | 1.000 | 0.804 [0.731, 0.865] | 0.796 | 0.863 | 0.765 | 5.9 |
| M2 (1 call) | 0.947 | 0.878 | 0.911 [0.822, 0.977] | 0.929 | 0.923 | 0.952 | 1078 |

**M1 vs M0:** F1 +0.192, 95% CI [0.145, 0.245] from a family bootstrap; exact McNemar 34 vs 2
discordant pairs, p < 0.001. The CI excludes 0, so M1 is better than the baseline.

**M2 vs M1:** F1 +0.107, 95% CI [0.034, 0.181]; McNemar 18 vs 5, p = 0.011. The CI excludes 0,
so M2 is better than M1 on these labels. With 23 discordant pairs a gap of at least 11 was
needed; the observed gap is 13.

| type (n on test) | M0 wrong | M1 wrong | M2 wrong |
|---|---|---|---|
| same (41): missed | 0 | 0 | 5 |
| storage (9) | 9 | 1 | 0 |
| ram (6) | 6 | 0 | 0 |
| pack_size (9) | 9 | 0 | 0 |
| multi (8) | 5 | 1 | 0 |
| colour (9) | 7 | 7 | 0 |
| different_model (12) | 12 | 8 | 2 |
| bundle (4) | 4 | 3 | 0 |

Full tables with Wilson CIs and failure examples: [results/comparison_test.md](results/comparison_test.md).

### What the test split shows

- **M0 is barely better than answering "same" every time:** F1 0.612 vs 0.590. It catches 5 of 57
  negatives.
- **M1 never missed a true match (recall 1.0)** and almost never confuses storage, RAM or pack
  size. All 20 of its errors are false matches.
- **Colour is M1's weakest type (7 of 9 wrong), for reasons visible in the titles:** "JetBlack"
  written as one word is not recognised (p0014); "Light Gray" and "Graphite" both map to grey
  (p0019). Different-model errors (8 of 12): six are variants named by words, not numbers (Bru Gold
  vs Bru Instant, AirPods 4 with and without noise cancellation). Two have different part codes but
  share another token ("M4", "Class 10"), and M1 only flags model numbers when the titles share
  none. Bundle errors (3 of 4) are freebies, a mug or AppleCare, that the bundle words (charger,
  adapter, case, combo) don't cover.
- **These are not fixed in the parser:** changing rules after seeing test errors would be tuning
  on test. They are the first thing to fix in a v2, judged on new data.
- **M2 gets every colour, bundle, storage, RAM and pack-size negative right.** Its 2 false matches
  are AirPods 4 with vs without noise cancellation (p0069, p0070), where only feature words differ.
- **M2's 5 misses lean on judgement calls:**
  - 4 of the 5 are on the uncertain list. On the certain pairs M2's F1 is 0.952.
  - On two OnePlus pairs (p0072, p0074) it called a colour mismatch when one title names no colour.
  - A bare "SanDisk Ultra MicroSD Card" title (p0092) was too vague for it.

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

## What the dev split showed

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

1. Measure M2's run-to-run consistency with k=5 on a later day (about 490 requests):
   `uv run --env-file .env python -m pme.evaluate --matcher m2 --split test --k 5 --pace 9 --force`.
2. Finish the blind relabel of the remaining 83 test pairs (the same command carries on), then
   `kappa`. Settle disagreements on the page and log them in DECISIONS.md.
3. Re-check the 16 pairs in `data/uncertain_pairs.txt` on their pages; log any change.
4. If steps 2-3 change labels, re-run every matcher on test with `--force` and report both runs.

## What I'd do next

More families (to resolve gaps smaller than about 10 points), negatives for condition, region and
model year, a left/right order-swap check for the LLM, and a variant of each matcher that also
sees the spec table, since many errors come from titles that leave the attribute out.
