# Labelling rules

The same rules apply to the first pass and to the blind relabel. If a case is not covered here,
label it, say why in `notes`, and add a line to `DECISIONS.md`.

## `same` vs `different`

`same` means a buyer at either store receives the identical item: same brand and model, same
variant (storage, RAM, colour), same condition, same pack size and count, same bundle contents,
same regional version.

Things that do not matter: seller, price, delivery, bank offers, and how the title is worded.

- Colour names that differ only in store wording for the same SKU are `same`. Confirm with the
  spec table or the model number.
- Same total quantity in a different pack is `different` (2 x 500 g vs 1 kg): a different SKU.

## `neg_type`: the one thing that differs

| neg_type | differs in | example of the kind |
|---|---|---|
| storage | storage | 128 GB vs 256 GB |
| ram | RAM | 8 GB vs 12 GB |
| colour | colour | black vs blue |
| model_year | year or generation, same model name | 2023 vs 2024 edition |
| condition | new vs refurbished / renewed / open box / pre-activated | |
| pack_size | quantity or count | 500 g vs 1 kg, pack of 4 vs 12 |
| bundle | what is in the box | phone vs phone + charger combo |
| region | regional or imported version | international vs Indian unit |
| different_model | a different model with a similar title | M35 vs M34, 15 vs 15 Plus |
| multi | two or more of the above | |
| unrelated | an obviously different product (keep to <= 10% of negatives) | |

## `family_id`

Lowercase-hyphen id of the product line, e.g. `brand-model`. Every variant of a product line
shares one family, and so does a near model you compare against it (`different_model`). A listing
that appears in two families is an error, because it would leak across the dev/test split.

## `attrs`

Read them from the spec table, not the title. They are the gold answer and matchers never see
them. Enter them as `key=value; key=value`. For a negative, fill the attribute that differs on
both sides, or `validate` will warn.

- `storage_gb`, `ram_gb`: integers; 1 TB = 1024.
- `unit_qty` + `unit` (`g`, `ml`, `count`): per item, normalised (1 kg -> `unit_qty=1000; unit=g`).
- `pack_count`: number of items. "4 x 70 g" -> `pack_count=4; unit_qty=70; unit=g`.
- `condition`: `new` (default), `refurbished`, `open_box`, `pre_activated`, `used`.
- `bundle`, `region`: leave empty for the plain product and the standard Indian version.

## URL, price, date

- Paste the URL of the exact variant (variant selected): the Amazon `/dp/` id and the Flipkart
  `pid` change per variant. Tracking parameters are stripped automatically.
- `price`: the selling price shown, in INR, not the MRP. `seen_on`: the day you looked.
- No images and no logins. Each listing is read from its own product page; pages behind a
  login or a challenge are skipped.

## Targets

120-200 pairs, about half `same`; at least 40 families, at most 5 pairs per family; most
negatives hard.

## Order of work

1. Work family by family: open 3-5 listings of one product line across stores and variants,
   then enter the pairs with `uv run python -m pme.data add`. Run `validate` after each session.
2. When collection is done, run `split` and commit `pairs.jsonl` and `split.json` together.
3. At least a day later run `relabel` (it hides labels, attrs and notes), then `kappa`.
   Resolve disagreements by re-checking the page and log each label change in `DECISIONS.md`.
   Kappa stays on the first-pass labels, which `relabel.jsonl` keeps. All label fixes happen
   before any matcher runs on test.
