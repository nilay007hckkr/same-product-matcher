# pme: same-product matching for Indian e-commerce listings

Work in progress.

```sh
uv sync
uv run python -m pme.data add        # enter labelled pairs (rules: data/LABELING.md)
uv run python -m pme.data validate
uv run pytest
```
