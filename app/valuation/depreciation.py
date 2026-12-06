"""Resale measured in the used-car market: how much value each model really loses per year.

Only real listings count (partner feeds, never the simulated bootstrap). For each listing of the last 180 days:
  closed value ≈ asking price × private-sale ratio (dealer asks also lose the dealer premium);
  retained share = closed value / today's new price of the model;
  the yearly rate d solves the same curve the app uses for every cost: first year loses 1.4·d, each later year d.
The model's rate is the median of its listings. Fewer than MIN_N listings, or none at least 9 months old,
means there is nothing to measure yet and the catalog estimate stays, flagged as an estimate.
"""
from __future__ import annotations
from datetime import date, timedelta
from functools import lru_cache
from statistics import median
from .. import db
from ..config import REF_YEAR, CHANNEL_PRIORS, DEALER_LISTING_PREMIUM_PRIOR

MIN_N = 20
MIN_AGE = .75
WINDOW_DAYS = 180


def implied_rate(retained: float, age: float) -> float | None:
    """Yearly rate d with value(age) = 1 - 1.4·d·age up to one year, then (1 - 1.4·d)·(1 - d)^(age - 1)."""
    if age <= 0 or retained <= 0:
        return None
    if age <= 1:
        return (1 - retained) / (1.4 * age)
    f = lambda d: (1 - 1.4 * d) * (1 - d) ** (age - 1) - retained
    lo, hi = -.2, .7
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if f(lo) * f(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


@lru_cache(maxsize=4)
def _all(data_version: int) -> dict:
    out = {}
    with db.session() as con:
        newest = con.execute("SELECT MAX(listed_on) FROM listings WHERE synthetic=0 "
                             "AND (condition IS NULL OR condition <> 'new')").fetchone()[0]
        if not newest:
            return out
        today = date.fromisoformat(newest)
        since = (today - timedelta(days=WINDOW_DAYS)).isoformat()
        refs = {r["family_id"]: r["ref_new_price"] for r in con.execute("SELECT family_id, ref_new_price FROM used_families")}
        rows = con.execute("""SELECT family_id, model_year, seller_type, asking_price, source FROM listings
                              WHERE synthetic=0 AND listed_on >= ?
                              AND (condition IS NULL OR condition <> 'new')""", (since,)).fetchall()
    by = {}
    for r in rows:
        ref = refs.get(r["family_id"])
        if not ref:
            continue
        age = REF_YEAR - r["model_year"] + (today.month - 6) / 12
        if age < MIN_AGE:
            continue
        ask = r["asking_price"] / ((1 + DEALER_LISTING_PREMIUM_PRIOR) if r["seller_type"] == "dealer" else 1)
        d = implied_rate(ask * CHANNEL_PRIORS["private_sale"] / ref, age)
        if d is not None:
            by.setdefault(r["family_id"], []).append((d, r["source"], r["model_year"]))
    for fid, v in by.items():
        if len(v) >= MIN_N:
            out[fid] = {"dep_rate": round(min(.40, max(.02, median(x[0] for x in v))), 3), "n": len(v),
                        "anos_modelo": sorted({x[2] for x in v}), "fontes": sorted({x[1] for x in v}), "ate": today.isoformat()}
    return out


def measured() -> dict:
    """family_id -> measured yearly depreciation, for families with enough real listings."""
    from .engine import data_version
    with db.session() as con:
        v = data_version(con)
    return _all(v)
