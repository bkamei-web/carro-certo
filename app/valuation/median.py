"""Used-car valuation by the median of real regional ads.

This is the valuation the buyer sees in production (VALUATION_MODE=median):
 1. Real listings only (synthetic=0), same family and model year, from the last 120 days,
    in the buyer's macro-region first, widened to the whole country when the region is thin.
 2. Same version level when the buyer told us one (entry/intermediate/top); otherwise the
    sample mixes versions and says so.
 3. Each ad is adjusted to the buyer's km (-2.5% per 10,000 km above the ad's km, the
    same KM_LOG_PER_10K the new-car resale curve uses).
 4. Outliers outside 70-130% of the median are dropped; at least 5 ads must remain,
    otherwise there is NO valuation (LookupError) — never an invented number, never FIPE.
 5. The result is a range (P25-P75), not a single "true" price. Every channel is the
    median times a fixed prior, labelled as an estimate, because there is no
    closed-transaction feed in v1: private sale 0.95 (realization factor, round 41),
    trade-in 0.82, instant buyer 0.79. The median itself stays the asking reference
    (market_value / ads_median).

FIPE is never imported here and never enters the calculation. The caller may pass a
fipe_reference dict (display only) that is echoed in the response.
"""
from __future__ import annotations
import math
from datetime import date
import numpy as np
from ..config import REGION, REF_YEAR, CONDITION_ADJ, HISTORY_ADJ
from .. import db
from .ingest import classify_version
from ..pricing import KM_LOG_PER_10K
from .engine import VERSION_ADJ, VERSION_LABEL, CHANNEL_LABEL, WINDOW_DAYS, subfamilies, year_sample, sample_text

MIN_ADS = 5  # overridden by CARROCERTO_VALUATION_MIN_ADS (config.VALUATION_MIN_ADS)
TRADEIN_PRIOR = 0.82   # dealer trade-in appraisal as a share of the median asking price
INSTANT_PRIOR = 0.79   # instant-buyer purchase as a share of the median asking price
# Round 41 (Breno's decision, 2026-12-23): the private-sale channel is a closing
# estimate, not the asking price — a 5% realization factor over the median asking
# price. Calibration: the project's FIPE x bank study (2026-12-06) found the
# transaction-side appraisal ~5% below the asking reference on average (9 of 11
# cases below FIPE). It is a prior like the other channels' and is revised when
# the app has its own closed-transaction series; it is NOT a FIPE alignment —
# FIPE never enters this module.
PRIVATE_REALIZATION_PRIOR = 0.95
DEALER_ASK_PREMIUM = 0.08  # dealer asking prices run ~8% above private ones (CHANNEL_PRIORS basis)


def _today(con) -> date:
    # "Today" for the freshness window is the newest used-car ad: 0 km rows must
    # not extend it (same exclusion as the median query below).
    row = con.execute("SELECT MAX(listed_on) FROM listings WHERE synthetic=0 "
                      "AND (condition IS NULL OR condition <> 'new')").fetchone()[0]
    return date.fromisoformat(row) if row else date.today()


def _percentile(values, pct):
    return float(np.percentile(np.array(values, dtype=float), pct))


def value_used_median(family_id: str, model_year: int, km: int, uf: str, condition="bom", single_owner=False,
                      dealer_service=False, history="nenhum", outstanding_loan=0.0, dealer_offer=0.0,
                      private_sale_costs=450.0, debts=0.0, history_verified=False, version_level=None,
                      fipe_reference=None, min_ads: int | None = None):
    """Same signature as engine.value_used, plus fipe_reference (display only, never used)."""
    from ..config import VALUATION_MIN_ADS
    need = min_ads if min_ads is not None else VALUATION_MIN_ADS
    with db.session() as con:
        fam = con.execute("SELECT * FROM used_families WHERE family_id=?", (family_id,)).fetchone()
        if not fam:
            raise KeyError(family_id)
        today = _today(con)
        # Used-car valuation: 0 km ads (condition='new') are never in the sample.
        # Legacy rows (condition NULL) count as used, so this changes nothing for
        # data collected before the column existed.
        # Families split by trim aggregate their sub-families: the parent honda-city
        # was emptied by the re-attribution (its rows now sit in sedan/hatchback),
        # so valuing it must count the children's ads, or every City trade-in 422s.
        fams = [family_id] + subfamilies(family_id)
        # Sub-families are not rows of used_families (only the parent is), so label
        # them from the table when known, else from the parent plus the last id segment.
        known = {dict(r)["family_id"]: dict(r)["model"] for r in con.execute(
            "SELECT family_id, model FROM used_families WHERE family_id IN (%s)" % ",".join("?" * len(fams[1:])),
            (*fams[1:],))} if len(fams) > 1 else {}
        sub_labels = [known.get(s) or f"{fam['brand']} {fam['model']} {s.rsplit('-', 1)[-1]}" for s in fams[1:]]
        q = ("SELECT * FROM listings WHERE family_id IN (%s) AND synthetic=0 AND model_year=? "
             "AND (condition IS NULL OR condition <> 'new')" % ",".join("?" * len(fams)))
        rows = [dict(r) for r in con.execute(q, (*fams, model_year))]
    region = REGION.get(uf, "SE")
    region_ufs = {u for u, r in REGION.items() if r == region}
    fresh = [r for r in rows if (today - date.fromisoformat(r["listed_on"])).days <= WINDOW_DAYS]
    in_region = [r for r in fresh if r["uf"] in region_ufs]
    sample, region_label = (in_region, region) if len(in_region) >= need else (fresh, "BR")
    version_mixed = False
    if version_level:
        same_level = [r for r in sample if classify_version(r.get("version_text")) == version_level]
        if len(same_level) >= need:
            sample = same_level
        else:
            version_mixed = True
    if len(sample) < need:
        if dealer_offer > 0:
            return _offer_only(fam, model_year, dealer_offer, outstanding_loan, debts, fipe_reference)
        raise LookupError("Sem anúncios suficientes nesta região para avaliar este modelo")

    # Adjust every ad to the buyer's km, then take the median and drop outliers.
    adjusted = [r["asking_price"] * math.exp(KM_LOG_PER_10K * (km - r["km"]) / 10000) for r in sample]
    med = float(np.median(adjusted))
    clean = [p for p in adjusted if 0.7 * med <= p <= 1.3 * med]
    if len(clean) < need:
        if dealer_offer > 0:
            return _offer_only(fam, model_year, dealer_offer, outstanding_loan, debts, fipe_reference)
        raise LookupError("Sem anúncios suficientes nesta região para avaliar este modelo")
    med = float(np.median(clean))
    low, high = _percentile(clean, 25), _percentile(clean, 75)
    sigma = float(np.std(np.log(np.array(clean, dtype=float)))) if len(clean) > 1 else 0.0

    adj = [("Estado de conservação", CONDITION_ADJ[condition]),
           ("Histórico (verificado pela placa)" if history_verified else "Histórico (informado pelo cliente)", HISTORY_ADJ[history]),
           ("Único dono", 0.02 if single_owner else 0.0), ("Revisões em concessionária", 0.02 if dealer_service else 0.0)]
    if version_level in VERSION_ADJ:
        adj.append((f"Versão ({VERSION_LABEL[version_level]})", VERSION_ADJ[version_level]))
    adj_factor = 1 + sum(a for _, a in adj)
    ref = fam["ref_new_price"]
    asking_private = round(med * adj_factor)
    asking_dealer = round(med * adj_factor * (1 + DEALER_ASK_PREMIUM))
    ratios = {"private_sale": (PRIVATE_REALIZATION_PRIOR, "prior"), "dealer_tradein": (TRADEIN_PRIOR, "prior"),
              "instant_buyer": (INSTANT_PRIOR, "prior")}
    z = 1.2816  # 80% interval, kept for shape compatibility with the regression path
    channels = {}
    for c, (ratio, source) in ratios.items():
        mid = med * ratio * adj_factor
        val = dealer_offer if (c == "dealer_tradein" and dealer_offer > 0) else mid
        costs = private_sale_costs if c == "private_sale" else 0.0
        channels[c] = {"label": CHANNEL_LABEL[c], "value": round(val),
                       "low": round(low * ratio * adj_factor), "high": round(high * ratio * adj_factor),
                       "ratio_to_ask": round(ratio, 3), "ratio_source": source, "n_transactions": 0,
                       "costs": costs, "net": round(val - costs - outstanding_loan - debts),
                       "from_dealer_offer": bool(c == "dealer_tradein" and dealer_offer > 0)}
    # Round 41: market_value stays the median ASKING price (same number as
    # asking_private / ads_median); only the private-sale channel carries the
    # realization factor. Before the round the two coincided (factor was 1.0).
    market = asking_private
    gap = channels["private_sale"]["net"] - channels["dealer_tradein"]["net"]
    rec = "private_sale" if gap > max(4000, 0.06 * channels["dealer_tradein"]["net"]) else "dealer_tradein"
    n = len(clean)
    confidence = "alta" if n >= 50 and sigma < 0.12 else "média" if n >= 15 else "baixa"
    dom = [ (date.fromisoformat(r["delisted_on"]) - date.fromisoformat(r["listed_on"])).days
            for r in sample if r.get("delisted_on")]
    collected_on = max(r["listed_on"] for r in sample)
    priors = ["Estado de conservação e histórico são ajustes de referência (ainda sem dados de vistoria nem consulta da placa)."
              if not history_verified else
              "Estado de conservação é ajuste de referência (sem vistoria); o histórico foi verificado pela placa.",
              "A referência de mercado é a mediana dos preços pedidos nos anúncios. A venda para particular é estimada em 95% dessa mediana: a venda costuma fechar abaixo do anunciado (desconto de fechamento de 5%, calibrado pelo estudo FIPE × banco de 2026-12-06).",
              "Troca e compra instantânea usam valores de referência (estimativa, sem transações fechadas na base)."]
    if version_mixed:
        priors.append("Poucos anúncios desta versão na região: a faixa mistura versões de entrada, intermediárias e topo.")
    if len(fams) > 1:
        priors.append("A avaliação soma os anúncios de " + " e ".join(sub_labels) +
                      ", que são a mesma família na tabela FIPE.")
    # Round 16, item 10 — the sample basis for the valued year (same by_year row the market
    # tab reports), so the buyer sees why the number is what it is. n_ads above is the
    # median's own clean sample (fresh, regional, outliers dropped); amostra_ano is the
    # year's ads as a whole — the number the round-15 report quoted (72 ads, 147 mil km).
    amostra = year_sample(family_id, model_year)
    return {
        "family_id": family_id, "label": f"{fam['brand']} {fam['model']} {model_year}",
        "market_value": market, "asking_private": asking_private, "asking_dealer": asking_dealer,
        "adjustments": [{"label": l, "pct": a} for l, a in adj if a],
        "channels": channels, "recommended": rec, "gap_private_vs_dealer": round(gap),
        "debts_deducted": round(debts), "history_verified": history_verified,
        "days_to_sell_private": round(float(np.median(dom))) if dom else None,
        "monthly_trend_pct": None,  # the median path does not estimate a trend; the screen shows "—"
        "retention_vs_new": round(market / ref, 3), "ref_new_price": ref,
        "amostra_ano": amostra, "amostra_texto": sample_text(amostra),
        "model": {"level": "median", "n_listings": n, "sigma": round(sigma, 3), "confidence": confidence,
                  "as_of": collected_on, "synthetic_share": 0.0, "region": region_label,
                  "version_mixed": version_mixed, "valuation_source": "anuncios_reais",
                  "familias_agregadas": fams[1:]},
        "priors_used": priors,
        # Median-path fields (display): range of real asking prices, never a single "true" price.
        "ads_median": round(med * adj_factor), "ads_low": round(low * adj_factor), "ads_high": round(high * adj_factor),
        "n_ads": n, "collected_on": collected_on, "region": region_label,
        "fipe_reference": fipe_reference, "valuation_source": "anuncios_reais",
    }


def _offer_only(fam, model_year, offer, outstanding_loan, debts, fipe_reference):
    """Not enough ads to value the car, but the buyer typed an offer they received: the plan uses that
    offer as the trade-in and nothing else. No market value, no private-sale or instant-buyer number is
    made up (those channels are marked na and hidden on screen)."""
    na = {"value": 0, "low": 0, "high": 0, "ratio_to_ask": 0, "ratio_source": "na", "n_transactions": 0,
          "costs": 0.0, "net": 0, "from_dealer_offer": False, "na": True}
    net = round(offer - outstanding_loan - debts)
    channels = {"dealer_tradein": {"label": CHANNEL_LABEL["dealer_tradein"], "value": round(offer), "low": round(offer),
                                   "high": round(offer), "ratio_to_ask": 1.0, "ratio_source": "oferta", "n_transactions": 0,
                                   "costs": 0.0, "net": net, "from_dealer_offer": True},
                "private_sale": {**na, "label": CHANNEL_LABEL["private_sale"]},
                "instant_buyer": {**na, "label": CHANNEL_LABEL["instant_buyer"]}}
    # The year's ads, for the record — but no sample line: no median was computed here,
    # the plan uses the offer the buyer typed, so "avaliado com N anúncios" would mislead.
    amostra = year_sample(fam["family_id"], model_year)
    return {"family_id": fam["family_id"], "label": f"{fam['brand']} {fam['model']} {model_year}",
            "market_value": round(offer), "asking_private": None, "asking_dealer": None, "adjustments": [],
            "amostra_ano": amostra, "amostra_texto": None,
            "channels": channels, "recommended": "dealer_tradein", "gap_private_vs_dealer": 0,
            "debts_deducted": round(debts), "history_verified": False, "days_to_sell_private": None,
            "monthly_trend_pct": None, "retention_vs_new": round(offer / fam["ref_new_price"], 3) if fam["ref_new_price"] else None,
            "ref_new_price": fam["ref_new_price"],
            "model": {"level": "offer", "n_listings": 0, "sigma": 0.0, "confidence": "—", "as_of": None, "synthetic_share": 0.0,
                      "region": None, "version_mixed": False, "valuation_source": "oferta_informada"},
            "priors_used": ["Sem anúncios suficientes deste modelo e ano para avaliar: o plano usa a oferta que você informou."],
            "n_ads": 0, "fipe_reference": fipe_reference, "valuation_source": "oferta_informada"}
