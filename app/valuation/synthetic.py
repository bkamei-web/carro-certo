"""Synthetic market generator for DEVELOPMENT AND TESTS ONLY.

Rows are flagged synthetic=1 and the API reports the synthetic share of every valuation.
The generator has known ground-truth parameters, so tests can check the engine recovers them.
"""
from __future__ import annotations
import math
import os
import random
from datetime import date, timedelta
from .. import db
from ..config import REGION, REF_YEAR
from .ingest import ingest_listings, ingest_transactions

TRUTH = {"private_sale": 0.93, "dealer_tradein": 0.83, "instant_buyer": 0.78, "auction": 0.71,
         "dealer_premium": 0.08, "km_per_10k": -0.018, "monthly_trend": -0.012}
REGION_EFFECT = {"SE": 0.0, "S": 0.01, "CO": 0.02, "NE": -0.01, "N": 0.03}
UF_WEIGHTS = {"SP": 30, "MG": 11, "RJ": 9, "PR": 7, "RS": 6, "SC": 5, "BA": 4, "GO": 4, "DF": 3, "PE": 3,
              "CE": 3, "ES": 2, "PA": 2, "MT": 2, "MS": 2, "AM": 1, "RN": 1, "PB": 1, "AL": 1, "SE": 1, "PI": 1, "MA": 1, "TO": 1}


def true_log_ratio(dep, age, km, uf, dealer, days_ago):
    dep = dep * 0.8
    first = 0.08 + dep * 0.4  # first-year hit incl. dealer margin and taxes on the new car
    return (math.log(1 - first) + max(age - 1, 0) * math.log(1 - dep) + TRUTH["km_per_10k"] * (km / 10000 - 1.3 * max(age, 0.5))
            + REGION_EFFECT[REGION[uf]] + (TRUTH["dealer_premium"] if dealer else 0) - TRUTH["monthly_trend"] * days_ago / 30)


def generate(today: date | None = None, seed=7, scale=1.0):
    if os.environ.get("CARROCERTO_SYNTHETIC", "1") == "0":
        # Defense in depth, beyond the guard in main.startup(): synthetic data must never be
        # generated in production, even if something calls generate() directly.
        raise RuntimeError("CARROCERTO_SYNTHETIC=0: synthetic market generation is disabled.")
    rnd = random.Random(seed)
    today = today or date(REF_YEAR, 11, 15)
    ufs, weights = zip(*UF_WEIGHTS.items())
    with db.session() as con:
        fams = [dict(r) for r in con.execute("SELECT * FROM used_families")]
    listings, txs = [], []
    for f in fams:
        years = list(range(f["first_year"], min(f["last_year"], REF_YEAR) + 1))
        popularity = rnd.uniform(0.6, 1.6) * scale
        for y in years:
            n = int(popularity * rnd.randint(25, 70) * (1.4 if REF_YEAR - y <= 6 else 0.8))
            for _ in range(n):
                age = REF_YEAR - y + (today.month - 6) / 12 + rnd.uniform(-0.3, 0.3)
                km = max(500, int(rnd.gauss(13000 * max(age, 0.4), 4500 * math.sqrt(max(age, 0.4)))))
                uf = rnd.choices(ufs, weights)[0]
                dealer = rnd.random() < 0.55
                days_ago = rnd.randint(0, 119)
                lp = true_log_ratio(f["dep_rate"], age, km, uf, dealer, days_ago) + rnd.gauss(0, 0.07)
                price = round(f["ref_new_price"] * math.exp(lp), -2)
                if rnd.random() < 0.01:
                    price *= rnd.choice([0.1, 10])  # typos the engine must reject
                listed = today - timedelta(days=days_ago)
                dom = int(rnd.expovariate(1 / (30 + 40 * f["dep_rate"] * 5)))
                delisted = listed + timedelta(days=dom) if listed + timedelta(days=dom) <= today else None
                listings.append({"source": "synthetic", "external_id": f"syn-{len(listings)}", "family_id": f["family_id"],
                                 "model_year": y, "km": km, "uf": uf, "seller_type": "dealer" if dealer else "private",
                                 "asking_price": price, "listed_on": listed.isoformat(),
                                 "delisted_on": delisted.isoformat() if delisted else ""})
                if rnd.random() < 0.18:
                    ch = rnd.choices(["private_sale", "dealer_tradein", "instant_buyer", "auction"], [4, 4, 2, 1])[0]
                    base = f["ref_new_price"] * math.exp(true_log_ratio(f["dep_rate"], age, km, uf, False, days_ago))
                    txs.append({"source": "synthetic", "channel": ch, "family_id": f["family_id"], "model_year": y, "km": km,
                                "uf": uf, "price": round(base * TRUTH[ch] * math.exp(rnd.gauss(0, 0.05)), -2),
                                "closed_on": listed.isoformat()})
    return ingest_listings(listings, synthetic=True), ingest_transactions(txs, synthetic=True)
