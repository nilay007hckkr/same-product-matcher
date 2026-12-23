# Decisions

One line per decision: date, what was decided, why.

- 2026-12-23: Dataset v0 has 165 pairs in 42 families (69 same, 96 different; 101 electronics, 45 grocery, 19 other). Every listing was read once from its product page on 2026-12-23. Why: enough pairs for a 40/60 family split, while keeping each one checkable.
- 2026-12-23: Stores used: Flipkart, Amazon.in, Blinkit, Croma, Reliance Digital. BigBasket returned "access denied" and Zepto showed a challenge page at collection time, so neither is in v0. Why: blocked pages were skipped, not worked around. Grocery coverage is limited to Flipkart, Amazon and Blinkit.
- 2026-12-23: The set is not rebalanced to 50/50 (42% same). Report precision, recall and F1 for "same", plus accuracy per neg_type, not plain accuracy. Why: plain accuracy would reward a matcher that leans to "different".
- 2026-12-23: v0 has no condition, region, model_year or unrelated negatives. Why: no priced refurbished, imported or older-year listing was found for these product lines. Results say nothing about those cases.
- 2026-12-23: Store colour names for the same colour (Flipkart "Splendid Blue" vs Blinkit "Blue") count as same. attrs keep each store's own wording, so `validate` warns on p0020, p0072 and p0074. Why: matching store wording is part of the task, so the warnings are expected.
- 2026-12-23: A negative where two or more attrs differ is `multi`. p0075 (Buds 3 vs Nord Buds 3 Pro, colour also differs) and p0140 (detergent powder vs liquid) were changed from different_model. Why: `validate` flags these, and per-type accuracy should be clean.
- 2026-12-23: A different pack setup is a different product even at the same total quantity (Tata Tea 2 x 250 g vs 500 g in p0134, Maggi 2 x 280 g vs 560 g in p0117). Why: a price comparison is per SKU, and multipacks are priced differently.
- 2026-12-23: Blinkit shows the pack size on its own line, so it is added to the title in brackets, e.g. "Amul Salted Butter (500 g)". Why: without it, Blinkit titles carry less information than other stores' titles, which would bias title-only matchers.
- 2026-12-23: price is the main price shown on the page at the default location on 2026-12-23. Bank-offer and "Buy at" prices are ignored. For out-of-stock items, the shown price is kept. Odd low Flipkart grocery prices are recorded as shown. Why: one fixed rule. Blinkit and Flipkart grocery prices vary by location.
- 2026-12-23: Product identity is Amazon /dp/<ASIN>, Flipkart pid (the variant; itm is only the product page), and Blinkit /prid/<n>, because one Blinkit product can have several URL slugs. Why: leak checks have to compare products, not URL strings.
- 2026-12-23: Zepto: zeptonow.com now redirects to zepto.com, so both domains map to zepto. Why: product links now use zepto.com.
- 2026-12-23: M2 runs on Groq gpt-oss-20b, not the local llama.cpp server. Why: that server runs another study every day, and sharing it would add load and timing noise to both.
- 2026-12-23: M2 uses temperature 0 for the main runs, repeated k=5 times per pair. Each run logs the model id, reasoning_effort, prompt version, git SHA and date. Why: temperature 0 is still not deterministic on a hosted API, so run-to-run disagreement is measured, not assumed to be zero.
