"""Watchlist for Instagram dealer-ad monitoring (full catalog, Brazil-wide).

One entry per unique (brand, model) in the catalog (data/catalog_new.csv).
`terms` is the keyword list sent to the Ad Library actor for that model —
one run per entry. Terms use the full "Brand Model" phrase: the Ad Library
keyword search matches ad text, and a bare model name is too noisy ("Toro"
is also a bull, "Strada" is a street, "Montana" is a US state, "Ranger"
and "S10" match everything). The actor charges per ad returned, so precise
terms also keep the bill down.

The watchlist is built from the catalog, not hardcoded: many versions share
a model, so entries are deduped by (brand, model) — 187 versions become 98
queries. The pickups (Titano, Toro, Strada, ...) are in the list naturally,
as catalog models; they are not special-cased.

There is no per-dealer list: the repo only has brand-level dealer counts
(data/dealer_network.csv), so monitoring is by brand/model across Brazil
and the advertiser (dealer name + page) comes back inside each ad.

To watch a specific dealership instead, add its Facebook Page ID to
`page_ids` (a future collector input — the actor accepts page IDs as well
as keywords).
"""
from __future__ import annotations

import csv
from pathlib import Path

from app.config import DATA_DIR

CATALOG_PATH = DATA_DIR / "catalog_new.csv"


def load_catalog_queries(catalog_path: str | Path | None = None) -> list[dict]:
    """Build one query per unique (brand, model) in the catalog CSV.

    Rows are deduped by (brand, model) and sorted by brand then model so
    the sweep order is deterministic. Rows with a blank brand or model are
    skipped.
    """
    path = Path(catalog_path) if catalog_path is not None else CATALOG_PATH
    seen: set[tuple[str, str]] = set()
    queries: list[dict] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            brand = (row.get("brand") or "").strip()
            model = (row.get("model") or "").strip()
            if not brand or not model:
                continue
            if (brand, model) in seen:
                continue
            seen.add((brand, model))
            # Round 23 (F7): a few catalog models already carry the brand
            # ("Omoda 5" under brand Omoda, "Jaecoo 7" under Jaecoo) — the
            # naive f"{brand} {model}" searched the Ad Library for the
            # doubled "Omoda Omoda 5", which matches almost nothing. The
            # brand must match as a whole word: Ram's "Rampage" merely
            # starts with the letters R-a-m and keeps its "Ram Rampage".
            term = model if model.lower().startswith(brand.lower() + " ") else f"{brand} {model}"
            queries.append({"brand": brand, "model": model, "terms": [term]})
    queries.sort(key=lambda q: (q["brand"], q["model"]))
    return queries


DEFAULT_QUERIES = load_catalog_queries()
