"""Qualified dealer offers (round 24): from extracted ads to a registry
the app can display without lying.

The extraction (app/dealer_ads/offers.py) reads a price out of each ad's
free text, but a single ad is advertising, not a price: the 2026-12-08
divergence report's tail ran to -78% (a Titano at R$ 60 mil) because
used cars without textual signs, direct-sale prices and one-off dealer
bait all carry real-looking numbers. This module is the filter between
that base and the buyer:

- A1 cluster: a model's offer price exists only when >= 3 DISTINCT
  advertisers announce within a +-5% band; the reference price is the
  lowest price of the best-corroborated cluster, never a lone ad.
- A2 sanity ceiling: a discount beyond 35% under the model's cheapest
  list price needs a cluster of >= 5 advertisers to be displayable.
- A3 cross-check: below the P25 of the app's own 0km listings for the
  model (Webmotors base), the same >= 5 requirement applies; below P25
  with no qualifying cluster the ad is quarantined as cruzamento_p25.
- A4 channels: probable-used and direct-sale ads never enter.
- A5 recency: only ads started within 30 days of the newest sweep.
- A6 conditions: a condition (taxa zero, bonus, free IPVA/registration)
  is displayable per model with >= 2 distinct recent advertisers,
  even without a qualified cash price.

Everything excluded is counted in dealer_offer_quarantine BY REASON
(C2) — usado, canal_direto, recencia, confianca_baixa, teto_sanidade,
cruzamento_p25, sem_cluster, sem_tabela — so the exclusion is auditable
in the admin view, not silent.

The registry (dealer_offers) is recomputed at sweep end and by the
admin extract endpoint (C1). /api/simulate only reads it, and only
while the newest sweep is <= 21 days old (C3). Offers are display
data: nothing here feeds score, order or anchor.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone

log = logging.getLogger("carrocerto.dealer_ads.qualify")

CLUSTER_MIN = 3          # distinct advertisers in the price band
CLUSTER_MIN_STRICT = 5   # beyond the ceiling / below the listings P25
BAND = 0.05              # +-5% price band
CEILING = 0.35           # max displayable discount vs cheapest list
RECENCY_DAYS = 30        # ads started within this window of the sweep
COND_MIN = 2             # distinct advertisers for a displayable condition
DISPLAY_VALIDITY_DAYS = 21  # C3: offers vanish when the sweep is older

QUARANTINE_REASONS = ("usado", "canal_direto", "recencia", "confianca_baixa",
                      "teto_sanidade", "cruzamento_p25", "sem_cluster",
                      "sem_tabela")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _parse_date(s) -> date | None:
    """'2026-12-05' or an ISO datetime -> date; None when unreadable."""
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def _parse_dt(s) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def newest_sweep(con) -> datetime | None:
    """When the newest finished sweep ran: dealer_ad_runs first (the
    sweep of record), the ads' last_seen as fallback for bases seeded
    without run rows."""
    row = con.execute(
        "SELECT finished_at, started_at FROM dealer_ad_runs "
        "WHERE status='ok' ORDER BY id DESC LIMIT 1").fetchone()
    if row:
        return _parse_dt(row["finished_at"]) or _parse_dt(row["started_at"])
    row = con.execute("SELECT MAX(last_seen) AS m FROM dealer_ads").fetchone()
    return _parse_dt(row["m"]) if row else None


def sweep_freshness(con, today: date | None = None) -> tuple[bool, str | None]:
    """(fresh, sweep_iso): fresh while the newest sweep is at most
    DISPLAY_VALIDITY_DAYS old (C3). No sweep on record -> not fresh."""
    sweep = newest_sweep(con)
    if sweep is None:
        return False, None
    today = today or date.today()
    return (today - sweep.date()).days <= DISPLAY_VALIDITY_DAYS, sweep.isoformat()


def _cheapest_list(con) -> dict[tuple[str, str], float]:
    return {(r["brand"], r["model"]): r["p"] for r in con.execute(
        "SELECT brand, model, MIN(price) AS p FROM catalog_versions "
        "GROUP BY brand, model")}


def _norm_key(brand: str, model: str) -> tuple[str, str]:
    b = (brand or "").lower().replace("caoa ", "").strip()
    return b, (model or "").lower().strip()


def _p25_new_listings(con) -> dict[tuple[str, str], float]:
    """P25 of the app's own 0km asking prices per model (listings with
    condition='new', mapped through used_families). Models with fewer
    than 5 listings have no trustworthy P25 and are absent."""
    fams = {}
    for r in con.execute("SELECT family_id, brand, model FROM used_families"):
        fams[r["family_id"]] = _norm_key(r["brand"], r["model"])
    prices: dict[tuple[str, str], list[float]] = {}
    for r in con.execute(
            "SELECT family_id, asking_price FROM listings WHERE condition='new'"):
        k = fams.get(r["family_id"])
        if k:
            prices.setdefault(k, []).append(r["asking_price"])
    out = {}
    for k, vals in prices.items():
        if len(vals) < 5:
            continue
        vals.sort()
        out[k] = vals[int(0.25 * (len(vals) - 1))]
    return out


def _advertiser(ad: dict) -> str:
    return ad.get("page_id") or ad.get("page_name") or "?"


def _ad_date(ad: dict) -> date | None:
    return _parse_date(ad.get("started_on")) or _parse_date(ad.get("first_seen"))


def _uf_of(local: str | None) -> str | None:
    """'Goiânia/GO' -> 'GO'; a bare 'GO' stays 'GO'; a city without UF
    gives None (the location is inferred and the UF is not invented)."""
    if not local:
        return None
    tail = local.rsplit("/", 1)[-1].strip().upper()
    if len(tail) == 2 and tail.isalpha():
        return tail
    return local.strip().upper() if len(local.strip()) == 2 else None


def _clusters(ads: list[dict]) -> list[list[dict]]:
    """All maximal +-BAND windows over the ads' prices, best first:
    most distinct advertisers, then most ads, then the lowest price.
    Each window is anchored at one ad's price and holds every ad priced
    within [anchor, anchor * (1 + BAND)]."""
    prices = sorted({a["preco_anunciado"] for a in ads})
    windows = []
    for anchor in prices:
        hi = anchor * (1 + BAND)
        members = [a for a in ads if anchor <= a["preco_anunciado"] <= hi]
        windows.append(members)
    windows.sort(key=lambda ms: (-len({_advertiser(a) for a in ms}),
                                 -len(ms), min(a["preco_anunciado"] for a in ms)))
    return windows


def _required(window: list[dict], tabela: float | None, p25: float | None) -> int:
    """Advertisers a window must have: the strict count when its
    reference price is beyond the sanity ceiling or below the listings
    P25 (A2/A3), the plain count otherwise."""
    ref = min(a["preco_anunciado"] for a in window)
    if tabela and ref < tabela * (1 - CEILING):
        return CLUSTER_MIN_STRICT
    if p25 is not None and ref < p25:
        return CLUSTER_MIN_STRICT
    return CLUSTER_MIN


def qualify_all(con, today: date | None = None) -> dict:
    """Recompute the dealer_offers registry + quarantine counts from
    the stored ads. Idempotent; returns the summary the callers report."""
    sweep = newest_sweep(con)
    if sweep is None:
        con.execute("DELETE FROM dealer_offers")
        con.execute("DELETE FROM dealer_offer_quarantine")
        return {"modelos": 0, "com_preco": 0, "com_condicoes": 0,
                "quarentena": {}, "varredura_em": None}
    cutoff = sweep.date() - timedelta(days=RECENCY_DAYS)
    tabelas = _cheapest_list(con)
    p25s = _p25_new_listings(con)
    ads = [dict(r) for r in con.execute(
        """SELECT source, ad_archive_id, query, brand, model, page_name, page_id,
             ad_library_url, local_inferido, started_on, first_seen, last_seen,
             preco_anunciado, parcela_anunciada, taxa_zero, bonus_rs,
             ipva_gratis, emplac_gratis, preco_confianca, provavel_usado,
             canal_direto FROM dealer_ads""")]
    by_model: dict[tuple[str, str], list[dict]] = {}
    for a in ads:
        by_model.setdefault((a["brand"], a["model"]), []).append(a)

    quarantine = {r: 0 for r in QUARANTINE_REASONS}
    rows, n_preco, n_cond = [], 0, 0
    for (brand, model), group in sorted(by_model.items()):
        tabela = tabelas.get((brand, model))
        p25 = p25s.get(_norm_key(brand, model))

        def recent(a):
            d = _ad_date(a)
            return d is not None and d >= cutoff

        # --- price qualification (A1-A5) ---
        pool = [a for a in group
                if a["preco_anunciado"] is not None
                and a["preco_confianca"] == "alta"
                and not a["provavel_usado"] and not a["canal_direto"]
                and recent(a)]
        winner: list[dict] = []
        if pool:
            for window in _clusters(pool):
                if len({_advertiser(a) for a in window}) >= _required(window, tabela, p25):
                    winner = window
                    break
        winner_ids = {(a["source"], a["ad_archive_id"], a["query"]) for a in winner}

        # --- quarantine accounting: every price-bearing ad not in the
        # winning cluster, one reason each, most specific first ---
        for a in group:
            if a["preco_anunciado"] is None:
                continue
            if (a["source"], a["ad_archive_id"], a["query"]) in winner_ids:
                continue
            if a["provavel_usado"]:
                quarantine["usado"] += 1
            elif a["canal_direto"]:
                quarantine["canal_direto"] += 1
            elif not recent(a):
                quarantine["recencia"] += 1
            elif a["preco_confianca"] != "alta":
                quarantine["confianca_baixa"] += 1
            elif tabela is None:
                quarantine["sem_tabela"] += 1
            elif a["preco_anunciado"] < tabela * (1 - CEILING):
                quarantine["teto_sanidade"] += 1
            elif p25 is not None and a["preco_anunciado"] < p25:
                quarantine["cruzamento_p25"] += 1
            else:
                quarantine["sem_cluster"] += 1

        # --- conditions (A6): recent, retail, not-used ads ---
        cond_pool = [a for a in group
                     if not a["provavel_usado"] and not a["canal_direto"]
                     and recent(a)]

        def cond_count(flag):
            return len({_advertiser(a) for a in cond_pool if a[flag]})

        tz, bo, ip, em = (cond_count("taxa_zero"),
                          len({_advertiser(a) for a in cond_pool if a["bonus_rs"] is not None}),
                          cond_count("ipva_gratis"), cond_count("emplac_gratis"))
        bonus_rs = max((a["bonus_rs"] for a in cond_pool if a["bonus_rs"] is not None),
                       default=None)
        has_cond = any(n >= COND_MIN for n in (tz, bo, ip, em))
        if not winner and not has_cond:
            continue

        ref_ads = winner or cond_pool
        preco = min(a["preco_anunciado"] for a in winner) if winner else None
        ufs = sorted({u for a in ref_ads if (u := _uf_of(a["local_inferido"]))})
        anunciantes, seen_adv = [], set()
        for a in sorted(ref_ads, key=lambda x: (x["page_name"] or "")):
            adv = _advertiser(a)
            if adv in seen_adv:
                continue
            seen_adv.add(adv)
            anunciantes.append({"pagina": a["page_name"], "local": a["local_inferido"]})
        # Representative ad: one with a readable location first, then the
        # most recently seen — the link the buyer can open and check.
        rep = max(ref_ads, key=lambda a: (bool(a["local_inferido"]), a["last_seen"] or ""))
        parcelas = [a["parcela_anunciada"] for a in cond_pool
                    if a["parcela_anunciada"] is not None]
        rows.append({
            "brand": brand, "model": model,
            "preco_oferta": preco,
            "n_anunciantes": len({_advertiser(a) for a in winner}),
            "n_anuncios": len(winner),
            "tabela_min": tabela,
            "desconto_pct": (round((1 - preco / tabela) * 100, 1)
                             if preco and tabela else None),
            "abaixo_p25": 1 if (preco and p25 is not None and preco < p25) else 0,
            "ufs": json.dumps(ufs, ensure_ascii=False),
            "anunciantes": json.dumps(anunciantes, ensure_ascii=False),
            "anuncio_url": rep["ad_library_url"],
            "anuncio_pagina": rep["page_name"],
            "anuncio_local": rep["local_inferido"],
            "taxa_zero_lojas": tz, "bonus_rs": bonus_rs, "bonus_lojas": bo,
            "ipva_gratis_lojas": ip, "emplac_gratis_lojas": em,
            "parcela_min": min(parcelas) if parcelas else None,
            "varredura_em": sweep.isoformat(), "calculado_em": _now(),
        })
        n_preco += bool(winner)
        n_cond += bool(has_cond)

    con.execute("DELETE FROM dealer_offers")
    con.executemany(
        """INSERT INTO dealer_offers (brand, model, preco_oferta, n_anunciantes,
             n_anuncios, tabela_min, desconto_pct, abaixo_p25, ufs, anunciantes,
             anuncio_url, anuncio_pagina, anuncio_local, taxa_zero_lojas,
             bonus_rs, bonus_lojas, ipva_gratis_lojas, emplac_gratis_lojas,
             parcela_min, varredura_em, calculado_em)
           VALUES (:brand, :model, :preco_oferta, :n_anunciantes, :n_anuncios,
             :tabela_min, :desconto_pct, :abaixo_p25, :ufs, :anunciantes,
             :anuncio_url, :anuncio_pagina, :anuncio_local, :taxa_zero_lojas,
             :bonus_rs, :bonus_lojas, :ipva_gratis_lojas, :emplac_gratis_lojas,
             :parcela_min, :varredura_em, :calculado_em)""", rows)
    con.execute("DELETE FROM dealer_offer_quarantine")
    con.executemany("INSERT INTO dealer_offer_quarantine (motivo, anuncios) VALUES (?, ?)",
                    [(k, v) for k, v in quarantine.items() if v])
    log.info("dealer offers qualified: %d models (%d price, %d conditions), "
             "quarantine %s", len(rows), n_preco, n_cond, quarantine)
    return {"modelos": len(rows), "com_preco": n_preco, "com_condicoes": n_cond,
            "quarentena": {k: v for k, v in quarantine.items() if v},
            "varredura_em": sweep.isoformat()}


_REGISTRY_COLS = ("brand", "model", "preco_oferta", "n_anunciantes", "n_anuncios",
                  "tabela_min", "desconto_pct", "abaixo_p25", "ufs", "anunciantes",
                  "anuncio_url", "anuncio_pagina", "anuncio_local", "taxa_zero_lojas",
                  "bonus_rs", "bonus_lojas", "ipva_gratis_lojas",
                  "emplac_gratis_lojas", "parcela_min", "varredura_em",
                  "calculado_em")


def _row_out(r) -> dict:
    d = {c: r[c] for c in _REGISTRY_COLS}
    d["ufs"] = json.loads(d["ufs"] or "[]")
    d["anunciantes"] = json.loads(d["anunciantes"] or "[]")
    return d


def registry_rows(con) -> list[dict]:
    """The registry as plain dicts (admin view)."""
    try:
        return [_row_out(r) for r in con.execute(
            "SELECT * FROM dealer_offers ORDER BY brand, model")]
    except Exception:
        return []  # registry not created yet (pre-round-24 database)


def load_registry(con) -> dict[tuple[str, str], dict]:
    return {(d["brand"], d["model"]): d for d in registry_rows(con)}


def quarantine_counts(con) -> dict[str, int]:
    try:
        return {r["motivo"]: r["anuncios"] for r in con.execute(
            "SELECT motivo, anuncios FROM dealer_offer_quarantine")}
    except Exception:
        return {}
