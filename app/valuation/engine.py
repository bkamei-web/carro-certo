"""Market-based used-car valuation.

Pipeline (market data only; FIPE is not used anywhere):
 1. Comparables: recent asking prices for the same model family (listings table).
 2. Hedonic model: weighted ridge regression of log(price / reference new price) on age, age²,
    km, region, seller type and listing recency. Recent listings weigh more (half-life 45 days).
    Families with too few listings fall back to a pooled model for their body type.
 3. Asking -> closed price: ratios per sales channel learned from closed transactions
    (licensed indices, dealer appraisal logs, auctions, user-reported deals), shrunk toward
    pooled ratios and then toward priors when data is thin.
 4. Adjustments that listings can't observe (condition, accident/auction history) are priors.

In production value_used() delegates to median.py instead (VALUATION_MODE=median): the
median of real regional ads, minimum 5 ads, outliers outside 70-130% of the median
dropped, shown as a P25-P75 range. The regression below stays as value_used_regression()
for the existing tests and for when closed-transaction data exists.
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
import numpy as np
from ..config import (REGION, REF_YEAR, CHANNEL_PRIORS, CHANNEL_PRIOR_WEIGHT,
                      CONDITION_ADJ, HISTORY_ADJ)
from .. import config
from .. import db

HALF_LIFE_DAYS = 45
# Entry versions sell below the model average and top versions above it (typically 15-25% between entry and top of a line)
VERSION_ADJ = {"entrada": -0.12, "intermediaria": 0.0, "topo": 0.15}  # FIPE Dec/2026: top versions 30-37% above entry
VERSION_LABEL = {"entrada": "de entrada", "intermediaria": "intermediária", "topo": "topo de linha"}
WINDOW_DAYS = 120
MIN_FAMILY_N = 40
REGIONS = ["N", "NE", "CO", "S"]  # SE is the base level
CHANNEL_LABEL = {"private_sale": "Venda para particular", "dealer_tradein": "Troca na concessionária",
                 "instant_buyer": "Compra instantânea / lojista", "auction": "Leilão / repasse"}

# Families split by trim into sub-families (see valuation/collect.py split_family_by_trim):
# valuing the parent aggregates the children's listings, because the parent was emptied
# by the re-attribution (its rows now sit in the sub-families). Onix/Onix Plus are NOT
# aggregated: gm-onix kept its hatch rows and gm-onixplus its sedan rows, so each family
# already values on its own. Only honda-city is empty as a parent.
SUBFAMILIES = {
    "honda-city": ["auto-honda-city-sedan", "auto-honda-city-hatchback"],
}


def subfamilies(family_id: str) -> list[str]:
    """Sub-families whose listings belong to this parent family (empty for most families)."""
    return list(SUBFAMILIES.get(family_id, []))


def _today(con) -> date:
    # Newest used-car ad (0 km rows must not extend the freshness window).
    row = con.execute("SELECT MAX(listed_on) FROM listings "
                      "WHERE (condition IS NULL OR condition <> 'new')").fetchone()[0]
    return date.fromisoformat(row) if row else date.today()


def _features(age, km, uf, dealer, days_ago):
    reg = REGION.get(uf, "SE")
    a = max(age, 0.0)
    return [1.0, a, a * a, km / 10000.0, *[1.0 if reg == r else 0.0 for r in REGIONS],
            1.0 if dealer else 0.0, days_ago / 30.0]


@dataclass
class Fit:
    beta: np.ndarray
    sigma: float
    n: int
    level: str          # "family" | "pooled:<body>"
    dom_median: float | None
    synthetic_share: float
    as_of: date

    def predict_log(self, age, km, uf, dealer=False, days_ago=0.0):
        return float(np.dot(self.beta, _features(age, km, uf, dealer, days_ago)))

    @property
    def monthly_trend(self):
        return math.exp(-self.beta[-1]) - 1  # beta is per month in the past; forward trend is the negative


def _fit_rows(rows, ref_price_of, today, level):
    X, y, w, dom, syn = [], [], [], [], 0
    for r in rows:
        listed = date.fromisoformat(r["listed_on"])
        days_ago = (today - listed).days
        if days_ago > WINDOW_DAYS:
            continue
        age = REF_YEAR - r["model_year"] + (today.month - 6) / 12
        X.append(_features(age, r["km"], r["uf"], r["seller_type"] == "dealer", days_ago))
        y.append(math.log(r["asking_price"] / ref_price_of(r["family_id"])))
        w.append(0.5 ** (days_ago / HALF_LIFE_DAYS))
        syn += r["synthetic"]
        if r["delisted_on"]:
            dom.append((date.fromisoformat(r["delisted_on"]) - listed).days)
    if len(y) < 15:
        return None
    X, y, w = np.array(X), np.array(y), np.array(w)

    def solve(mask):
        Xm, ym, wm = X[mask], y[mask], w[mask]
        lam = np.eye(X.shape[1]) * 0.5
        lam[0, 0] = 0.0
        sw = np.sqrt(wm)[:, None]
        return np.linalg.solve((Xm * sw).T @ (Xm * sw) + lam, (Xm * sw).T @ (ym * sw[:, 0]))

    beta = solve(np.ones(len(y), bool))
    res = y - X @ beta
    mad = np.median(np.abs(res - np.median(res))) * 1.4826 or 1e-6
    keep = np.abs(res) < 4 * mad                      # drop typos, scams, wrong-family matches
    beta = solve(keep)
    res = (y - X @ beta)[keep]
    sigma = float(np.sqrt(np.average(res ** 2, weights=w[keep])))
    return Fit(beta, sigma, int(keep.sum()), level, float(np.median(dom)) if dom else None,
               syn / len(rows), today)


@lru_cache(maxsize=512)
def _fit_cached(family_id: str, data_version: int) -> Fit | None:
    with db.session() as con:
        fam = con.execute("SELECT * FROM used_families WHERE family_id=?", (family_id,)).fetchone()
        if not fam:
            return None
        today = _today(con)
        refs = {r["family_id"]: r["ref_new_price"] for r in con.execute("SELECT family_id, ref_new_price FROM used_families")}
        rows = con.execute("SELECT * FROM listings WHERE family_id=? "
                           "AND (condition IS NULL OR condition <> 'new')", (family_id,)).fetchall()
        fit = _fit_rows(rows, refs.get, today, "family") if len(rows) >= MIN_FAMILY_N else None
        if fit is None:  # fallback: same body type, all families, prices relative to each ref_new_price
            rows = con.execute("SELECT l.* FROM listings l JOIN used_families f USING(family_id) WHERE f.body=? "
                               "AND (l.condition IS NULL OR l.condition <> 'new')",
                               (fam["body"],)).fetchall()
            fit = _fit_rows(rows, refs.get, today, f"pooled:{fam['body']}")
        return fit


def data_version(con) -> int:
    """Cache key for the fitted/ratio/depreciation caches. Round 23 (F4): the
    old MAX(id) formula only moved on INSERT, so a re-attribution UPDATE or a
    purge DELETE left the caches serving fits computed over the old data
    until some unrelated insert happened. The version now folds in the
    data_epoch write counter, which every mutating path bumps
    (db.bump_data_epoch). A database that predates the counter reads as
    epoch 0 and behaves exactly as before until its first write."""
    a = con.execute("SELECT COALESCE(MAX(id),0) FROM listings").fetchone()[0]
    b = con.execute("SELECT COALESCE(MAX(id),0) FROM transactions").fetchone()[0]
    try:
        row = con.execute("SELECT v FROM data_epoch WHERE id=1").fetchone()
        epoch = row[0] if row else 0
    except Exception:
        epoch = 0
    return epoch * 10**13 + a * 1_000_003 + b


def get_fit(family_id: str) -> Fit | None:
    with db.session() as con:
        v = data_version(con)
    return _fit_cached(family_id, v)


@lru_cache(maxsize=512)
def _channel_ratios(family_id: str, data_version: int):
    """Ratio closed price / predicted private ask, per channel. family -> pooled -> prior."""
    fit = get_fit(family_id)
    with db.session() as con:
        refs = {r["family_id"]: (r["ref_new_price"], r["body"]) for r in con.execute("SELECT family_id, ref_new_price, body FROM used_families")}
        rows = con.execute("SELECT * FROM transactions").fetchall()
    pooled, fam = {c: [] for c in CHANNEL_PRIORS}, {c: [] for c in CHANNEL_PRIORS}
    for t in rows:
        f = fit if t["family_id"] == family_id else get_fit(t["family_id"])
        if not f or t["family_id"] not in refs:
            continue
        days_ago = (f.as_of - date.fromisoformat(t["closed_on"])).days
        age = REF_YEAR - t["model_year"] + (f.as_of.month - 6) / 12
        ask = refs[t["family_id"]][0] * math.exp(f.predict_log(age, t["km"] or 13000 * max(age, 1), t["uf"] or "SP", False, days_ago))
        ratio = t["price"] / ask
        if 0.4 < ratio < 1.3:
            pooled[t["channel"]].append(ratio)
            if t["family_id"] == family_id:
                fam[t["channel"]].append(ratio)
    out = {}
    for c, prior in CHANNEL_PRIORS.items():
        k = CHANNEL_PRIOR_WEIGHT
        p_n = len(pooled[c])
        p_est = (p_n * float(np.median(pooled[c])) + k * prior) / (p_n + k) if p_n else prior
        f_n = len(fam[c])
        est = (f_n * float(np.median(fam[c])) + k * p_est) / (f_n + k) if f_n else p_est
        out[c] = {"ratio": est, "n_family": f_n, "n_pooled": p_n,
                  "source": "family" if f_n >= k else "pooled" if p_n >= k else "prior"}
    return out


def channel_ratios(family_id: str):
    with db.session() as con:
        v = data_version(con)
    return _channel_ratios(family_id, v)


def year_sample(family_id: str, model_year: int):
    """The ads of one family+year, as GET /api/used/market/{family} reports them in by_year:
    n, avg_ask, avg_km. Same query shape as market_stats (every listing of the year, real or
    bootstrap, no freshness window and no region filter), so the number on the trade-in screen
    matches the market tab. Sub-families aggregate into the parent, like the valuation itself.
    This is the sample basis the trade-in block shows — not a previous median (there is no
    history table), just the current ads behind this year's number."""
    with db.session() as con:
        fams = [family_id] + subfamilies(family_id)
        row = con.execute("""SELECT COUNT(*) n, AVG(asking_price) avg_ask, AVG(km) avg_km
                             FROM listings WHERE family_id IN (%s) AND model_year=?
                             AND (condition IS NULL OR condition <> 'new')""" % ",".join("?" * len(fams)),
                          (*fams, model_year)).fetchone()
    n = row["n"]
    return {"n": n, "avg_km": round(row["avg_km"]) if row["avg_km"] is not None else None,
            "avg_ask": round(row["avg_ask"]) if row["avg_ask"] is not None else None}


def sample_text(sample):
    """One line for the trade-in block, e.g. 'Avaliado com 72 anúncios, média de 147 mil km'.
    None when there are no ads of that year at all."""
    n = sample["n"]
    if not n:
        return None
    avg_km = sample["avg_km"]
    km = f"{round(avg_km / 1000)} mil km" if avg_km is not None and avg_km >= 1000 else f"{avg_km} km"
    word = "anúncio" if n == 1 else "anúncios"
    return f"Avaliado com {n} {word}, média de {km}"


def value_used(family_id: str, model_year: int, km: int, uf: str, condition="bom", single_owner=False,
               dealer_service=False, history="nenhum", outstanding_loan=0.0, dealer_offer=0.0,
               private_sale_costs=450.0, debts=0.0, history_verified=False, version_level=None):
    """The valuation the buyer sees. VALUATION_MODE=median (default in production) uses the
    median of real regional ads (median.py); "regression" keeps the hedonic ridge model below
    for the existing tests and for when closed-transaction data exists. Both return the same
    response shape, so the API, the agent and the frontend do not care which one ran.
    MIN_FAMILY_N=40 and the pooled-body fallback below do NOT apply in median mode."""
    if config.VALUATION_MODE == "median":
        from . import median
        return median.value_used_median(family_id, model_year, km, uf, condition, single_owner,
                                        dealer_service, history, outstanding_loan, dealer_offer,
                                        private_sale_costs, debts, history_verified, version_level)
    return value_used_regression(family_id, model_year, km, uf, condition, single_owner, dealer_service,
                                 history, outstanding_loan, dealer_offer, private_sale_costs, debts,
                                 history_verified, version_level)


def value_used_regression(family_id: str, model_year: int, km: int, uf: str, condition="bom", single_owner=False,
               dealer_service=False, history="nenhum", outstanding_loan=0.0, dealer_offer=0.0,
               private_sale_costs=450.0, debts=0.0, history_verified=False, version_level=None):
    """history_verified: history came from a plate lookup (auction/accident records), not from the buyer's word.
    debts: IPVA, licensing and fines found on the plate; paid at the sale, so they come off what the buyer receives."""
    with db.session() as con:
        fam = con.execute("SELECT * FROM used_families WHERE family_id=?", (family_id,)).fetchone()
    if not fam:
        raise KeyError(family_id)
    fit = get_fit(family_id)
    if fit is None:
        raise LookupError("Sem dados de mercado suficientes para este modelo")
    age = REF_YEAR - model_year + (fit.as_of.month - 6) / 12
    ref = fam["ref_new_price"]
    log_ask = fit.predict_log(age, km, uf, dealer=False)
    ask_private = ref * math.exp(log_ask)
    ask_dealer = ref * math.exp(fit.predict_log(age, km, uf, dealer=True))
    adj = [("Estado de conservação", CONDITION_ADJ[condition]),
           ("Histórico (verificado pela placa)" if history_verified else "Histórico (informado pelo cliente)", HISTORY_ADJ[history]),
           ("Único dono", 0.02 if single_owner else 0.0), ("Revisões em concessionária", 0.02 if dealer_service else 0.0)]
    if version_level in VERSION_ADJ:  # the model average mixes entry and top versions
        adj.append((f"Versão ({VERSION_LABEL[version_level]})", VERSION_ADJ[version_level]))
    adj_factor = 1 + sum(a for _, a in adj)
    ratios = channel_ratios(family_id)
    z = 1.2816  # 80% interval
    channels = {}
    for c, r in ratios.items():
        mid = ask_private * r["ratio"] * adj_factor
        val = dealer_offer if (c == "dealer_tradein" and dealer_offer > 0) else mid
        costs = private_sale_costs if c == "private_sale" else 0.0
        channels[c] = {"label": CHANNEL_LABEL[c], "value": round(val), "low": round(mid * math.exp(-z * fit.sigma)),
                       "high": round(mid * math.exp(z * fit.sigma)), "ratio_to_ask": round(r["ratio"], 3),
                       "ratio_source": r["source"], "n_transactions": r["n_family"], "costs": costs,
                       "net": round(val - costs - outstanding_loan - debts),
                       "from_dealer_offer": bool(c == "dealer_tradein" and dealer_offer > 0)}
    del channels["auction"]
    market = channels["private_sale"]["value"]
    gap = channels["private_sale"]["net"] - channels["dealer_tradein"]["net"]
    rec = "private_sale" if gap > max(4000, 0.06 * channels["dealer_tradein"]["net"]) else "dealer_tradein"
    n, level = fit.n, fit.level
    confidence = "alta" if level == "family" and n >= 150 and fit.sigma < 0.12 else \
                 "média" if level == "family" and n >= MIN_FAMILY_N else "baixa"
    dom = fit.dom_median
    # Round 16, item 10 — the sample basis for the valued year (same by_year row the market
    # tab reports), so the buyer sees why the number is what it is. In regression mode the
    # fit itself is family-wide; the row still describes this year's ads.
    amostra = year_sample(family_id, model_year)
    return {
        "family_id": family_id, "label": f"{fam['brand']} {fam['model']} {model_year}",
        "market_value": market, "asking_private": round(ask_private * adj_factor),
        "asking_dealer": round(ask_dealer * adj_factor), "adjustments": [{"label": l, "pct": a} for l, a in adj if a],
        "channels": channels, "recommended": rec, "gap_private_vs_dealer": round(gap),
        "debts_deducted": round(debts), "history_verified": history_verified,
        "days_to_sell_private": round(dom) if dom else None,
        "monthly_trend_pct": round(fit.monthly_trend * 100, 2),
        "retention_vs_new": round(market / ref, 3), "ref_new_price": ref,
        "amostra_ano": amostra, "amostra_texto": sample_text(amostra),
        "model": {"level": level, "n_listings": n, "sigma": round(fit.sigma, 3), "confidence": confidence,
                  "as_of": fit.as_of.isoformat(), "synthetic_share": round(fit.synthetic_share, 2)},
        "priors_used": [("Estado de conservação é ajuste de referência (sem vistoria); o histórico foi verificado pela placa."
                         if history_verified else "Estado de conservação e histórico são ajustes de referência (ainda sem dados de vistoria nem consulta da placa).")]
                       + [f"Razão de fechamento '{CHANNEL_LABEL[c]}' usa valor de referência (poucas transações)."
                          for c, r in ratios.items() if r["source"] == "prior" and c != "auction"],
    }


def market_stats(family_id: str):
    fit = get_fit(family_id)
    with db.session() as con:
        fam = con.execute("SELECT * FROM used_families WHERE family_id=?", (family_id,)).fetchone()
        if fam is None:
            # same as value_used: unknown family is KeyError, mapped to 404
            # by the endpoint instead of 500ing on fam["brand"] below.
            raise KeyError(family_id)
        # Parent families split by trim (honda-city) aggregate their sub-families,
        # or the screen shows an empty by_year for a model with ads.
        fams = [family_id] + subfamilies(family_id)
        rows = con.execute("""SELECT model_year, COUNT(*) n, AVG(asking_price) avg_ask, AVG(km) avg_km
                              FROM listings WHERE family_id IN (%s) AND (condition IS NULL OR condition <> 'new')
                              GROUP BY model_year ORDER BY model_year""" % ",".join("?" * len(fams)),
                           (*fams,)).fetchall()
    return {"family_id": family_id, "brand": fam["brand"], "model": fam["model"],
            "by_year": [dict(r) for r in rows],
            "monthly_trend_pct": round(fit.monthly_trend * 100, 2) if fit else None,
            "days_to_sell_median": fit.dom_median if fit else None, "model_level": fit.level if fit else None,
            "familias_agregadas": fams[1:]}
