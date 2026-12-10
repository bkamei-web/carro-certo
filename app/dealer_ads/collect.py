"""Collect Instagram dealer ads into the dealer_ads table (one Apify run per model).

Mirrors app/valuation/collect.py: one pass over the watchlist, a run record
in dealer_ad_runs, per-query errors recorded instead of aborting the sweep.
A run costs Apify credits ($0.20 per 1,000 ads returned), so dry-run still
spends credits — it only skips writing to the database.

Usage (see scripts/collect_dealer_ads.py):
    python -m scripts.collect_dealer_ads                  # whole catalog watchlist
    python -m scripts.collect_dealer_ads --model Titano  # one model
    python -m scripts.collect_dealer_ads --dry-run       # count only, write nothing
Needs APIFY_TOKEN in the environment (free Apify account).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from app import config, db
from app.valuation.ingest import norm
from . import apify as apify_mod
from . import offers as offers_mod
from .apify import ApifyClient, is_instagram, normalize_ad
from .queries import DEFAULT_QUERIES

log = logging.getLogger("carrocerto.dealer_ads")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ---------- round 23 (F6): attribute each ad by its own text ----------
#
# normalize_ad used to stamp every returned row with the QUERY's brand and
# model, but the Ad Library keyword search matches loosely: a "Corolla"
# sweep returns Corolla Cross ads (and vice versa), so the stored
# attribution was wrong exactly where sibling models share a name. The
# post-filter below re-attributes a row when its own text (title first,
# then body) primarily mentions a sibling model instead. Siblings are
# same-brand models where one name extends the other (Corolla/Corolla
# Cross, Dolphin/Dolphin Mini, Onix/Onix Plus, HB20/HB20S, Kwid/Kwid
# E-Tech, EX5/EX5 EM-i). A row whose text mentions no sibling (or mentions
# the query model first) keeps the query attribution — the text cannot
# prove otherwise — and no row is ever dropped by this filter.

def _model_tokens(model: str) -> tuple[str, ...]:
    return tuple(norm(model).split())


def _siblings_index(queries=DEFAULT_QUERIES) -> dict[tuple[str, str], list[tuple[str, tuple]]]:
    by_brand: dict[str, list[tuple[str, tuple]]] = {}
    for q in queries:
        by_brand.setdefault(q["brand"], []).append((q["model"], _model_tokens(q["model"])))
    sibs: dict[tuple[str, str], list[tuple[str, tuple]]] = {}
    for brand, models in by_brand.items():
        for model, toks in models:
            rel = []
            for other, otoks in models:
                if other == model:
                    continue
                token_prefix = otoks[:len(toks)] == toks or toks[:len(otoks)] == otoks
                fused = (len(toks) == 1 and len(otoks) == 1
                         and (otoks[0].startswith(toks[0]) or toks[0].startswith(otoks[0])))
                if token_prefix or fused:
                    rel.append((other, otoks))
            if rel:
                sibs[(brand, model)] = rel
    return sibs


_SIBLINGS = _siblings_index()


def _first_mentions(tokens: list[str], candidates: list[tuple[str, tuple]]) -> dict[str, int]:
    """Earliest token position of each candidate model in the text. At each
    position the LONGEST matching name claims the span, so "corolla cross"
    counts for Corolla Cross (not Corolla) and the token "2008" counts for
    the 2008 (not the 208)."""
    found: dict[str, int] = {}
    i = 0
    while i < len(tokens):
        best = None
        for model, toks in candidates:
            n = len(toks)
            if tuple(tokens[i:i + n]) == toks and (best is None or n > len(best[1])):
                best = (model, toks)
        if best:
            found.setdefault(best[0], i)
            i += len(best[1])
        else:
            i += 1
    return found


def attribute_row(row: dict, brand: str, model: str,
                  sibs: dict | None = None) -> dict:
    """Re-attribute one normalized row by its own text (see the F6 note
    above). Returns the row, with brand/model replaced when a sibling model
    is the primary mention."""
    rel = (sibs if sibs is not None else _SIBLINGS).get((brand, model))
    if not rel:
        return row
    text = " ".join(x for x in (row.get("title"), row.get("ad_text")) if x)
    tokens = norm(text).split()
    if not tokens:
        return row
    found = _first_mentions(tokens, [(model, _model_tokens(model))] + rel)
    if not found:
        return row
    primary = min(found, key=lambda m: (found[m], -len(m)))
    if primary == model:
        return row
    return {**row, "brand": brand, "model": primary}


# ---------- offer extraction (2026-12-08): price + conditions per ad ----------
#
# Every stored row also carries the offer read out of its own text by
# offers.extract_offer: cash price, installment, taxa zero, bonus, free
# IPVA / registration. The extraction only trusts a price at full
# confidence when the ad's text confirms the model attribution — the
# same primary-mention test attribute_row uses. An ad filed under
# "Zeekr X" whose text sells the 7X (not a watchlist model) mentions
# neither "X" as primary nor any sibling, so its R$ 378 mil is stored
# flagged "baixa" instead of being read as the X's price.

_OFFER_COLUMNS = ("preco_anunciado", "preco_de", "parcela_anunciada",
                  "prazo_parcelas", "taxa_zero", "bonus_rs", "ipva_gratis",
                  "emplac_gratis", "preco_confianca", "valores_extraidos",
                  "local_inferido", "provavel_usado", "canal_direto")


def _attribution_confirmed(row: dict, brand: str, model: str,
                           sibs: dict | None = None) -> bool:
    """True when the ad's own text primarily mentions the attributed
    model (title first, then body — same test as attribute_row)."""
    rel = (sibs if sibs is not None else _SIBLINGS).get((brand, model), [])
    text = " ".join(x for x in (row.get("title"), row.get("ad_text")) if x)
    tokens = norm(text).split()
    if not tokens:
        return False
    found = _first_mentions(tokens, [(model, _model_tokens(model))] + rel)
    if not found:
        return False
    return min(found, key=lambda m: (found[m], -len(m))) == model


def annotate_offer(row: dict, brand: str, model: str,
                   sibs: dict | None = None) -> dict:
    """The offer dict for one row, in DB shape (bools as 0/1, the raw
    values list as JSON text)."""
    o = offers_mod.extract_offer(
        row.get("ad_text"), row.get("title"), row.get("cta_text"),
        attribution_ok=_attribution_confirmed(row, brand, model, sibs))
    return {
        "preco_anunciado": o["preco_anunciado"],
        "preco_de": o["preco_de"],
        "parcela_anunciada": o["parcela_anunciada"],
        "prazo_parcelas": o["prazo_parcelas"],
        "taxa_zero": 1 if o["taxa_zero"] else 0,
        "bonus_rs": o["bonus_rs"],
        "ipva_gratis": 1 if o["ipva_gratis"] else 0,
        "emplac_gratis": 1 if o["emplac_gratis"] else 0,
        "preco_confianca": o["preco_confianca"],
        "valores_extraidos": json.dumps(o["valores_extraidos"], ensure_ascii=False),
        # Inferred (never verified) dealer location, from the page name
        # or the ad text — see offers.infer_local.
        "local_inferido": offers_mod.infer_local(
            row.get("page_name"), row.get("ad_text"), row.get("title")),
        "provavel_usado": 1 if o["provavel_usado"] else 0,
        "canal_direto": 1 if o["canal_direto"] else 0,
    }


def _offer_values(offer: dict) -> tuple:
    return tuple(offer[c] for c in _OFFER_COLUMNS)


def reextract_all(con) -> dict:
    """(Re)run the offer extraction over every stored ad. Idempotent:
    the same text always produces the same fields. Returns the counts
    the admin endpoint reports."""
    rows = [dict(r) for r in con.execute(
        "SELECT source, ad_archive_id, query, brand, model, ad_text, title, cta_text, "
        "page_name FROM dealer_ads")]
    com_preco = com_condicoes = com_parcela = 0
    for r in rows:
        offer = annotate_offer(r, r["brand"], r["model"])
        con.execute(
            """UPDATE dealer_ads SET preco_anunciado=?, preco_de=?, parcela_anunciada=?,
                 prazo_parcelas=?, taxa_zero=?, bonus_rs=?, ipva_gratis=?,
                 emplac_gratis=?, preco_confianca=?, valores_extraidos=?,
                 local_inferido=?, provavel_usado=?, canal_direto=?
               WHERE source=? AND ad_archive_id=? AND query=?""",
            (*_offer_values(offer), r["source"], r["ad_archive_id"], r["query"]))
        if offer["preco_anunciado"] is not None:
            com_preco += 1
        if offer["parcela_anunciada"] is not None:
            com_parcela += 1
        if offer["taxa_zero"] or offer["bonus_rs"] is not None \
                or offer["ipva_gratis"] or offer["emplac_gratis"]:
            com_condicoes += 1
    out = {"processed": len(rows), "com_preco": com_preco,
           "com_parcela": com_parcela, "com_condicoes": com_condicoes}
    # Round 24 (C1): the qualified-offers registry is recomputed from the
    # fresh extraction, so the admin backfill refreshes what /api/simulate
    # displays without waiting for the next sweep.
    from . import qualify as qualify_mod
    out["qualificacao"] = qualify_mod.qualify_all(con)
    # Round 28 (item 2): a qualification recompute is also an alert
    # evaluation point (facts are snapshot-gated, so a backfill that
    # changes nothing sends nothing).
    try:
        from .. import alerts
        out["alertas"] = alerts.evaluate_and_notify(con)
    except Exception:
        log.exception("dealer ads: price-alert evaluation failed")
    return out


def store_ads(con, rows: list[dict], query: str, brand: str, model: str,
              now: str | None = None) -> tuple[int, int]:
    """Upsert normalized rows. Returns (new, updated).

    One row per (source, ad_archive_id, query): the same ad can match
    several watchlist terms and is then tracked under each of them.
    Re-collection refreshes last_seen and the ad fields but keeps first_seen.
    """
    now = now or _now()
    new, updated = 0, 0
    for r in rows:
        cur = con.execute(
            "SELECT 1 FROM dealer_ads WHERE source=? AND ad_archive_id=? AND query=?",
            (r["source"], r["ad_archive_id"], query),
        ).fetchone()
        offer = annotate_offer(r, brand, model)
        con.execute(
            """INSERT INTO dealer_ads (source, ad_archive_id, query, brand, model, platform,
                 page_name, page_id, ad_text, title, cta_text, link_url, ad_library_url,
                 creative_type, media_urls, started_on, ended_on, is_active,
                 first_seen, last_seen, raw_json,
                 preco_anunciado, preco_de, parcela_anunciada, prazo_parcelas,
                 taxa_zero, bonus_rs, ipva_gratis, emplac_gratis,
                 preco_confianca, valores_extraidos, local_inferido, provavel_usado,
                 canal_direto)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source, ad_archive_id, query) DO UPDATE SET
                 platform=excluded.platform, page_name=excluded.page_name,
                 page_id=excluded.page_id, ad_text=excluded.ad_text, title=excluded.title,
                 cta_text=excluded.cta_text, link_url=excluded.link_url,
                 ad_library_url=excluded.ad_library_url, creative_type=excluded.creative_type,
                 media_urls=excluded.media_urls, started_on=excluded.started_on,
                 ended_on=excluded.ended_on, is_active=excluded.is_active,
                 last_seen=excluded.last_seen, raw_json=excluded.raw_json,
                 preco_anunciado=excluded.preco_anunciado, preco_de=excluded.preco_de,
                 parcela_anunciada=excluded.parcela_anunciada,
                 prazo_parcelas=excluded.prazo_parcelas, taxa_zero=excluded.taxa_zero,
                 bonus_rs=excluded.bonus_rs, ipva_gratis=excluded.ipva_gratis,
                 emplac_gratis=excluded.emplac_gratis,
                 preco_confianca=excluded.preco_confianca,
                 valores_extraidos=excluded.valores_extraidos,
                 local_inferido=excluded.local_inferido,
                 provavel_usado=excluded.provavel_usado,
                 canal_direto=excluded.canal_direto""",
            (r["source"], r["ad_archive_id"], query, brand, model, r["platform"],
             r["page_name"], r["page_id"], r["ad_text"], r["title"], r["cta_text"],
             r["link_url"], r["ad_library_url"], r["creative_type"], r["media_urls"],
             r["started_on"], r["ended_on"], r["is_active"], now, now, r["raw_json"],
             *_offer_values(offer)),
        )
        if cur:
            updated += 1
        else:
            new += 1
    return new, updated


def _start_run(con, source: str, started: str) -> int:
    """The run row is written up front with status='running': a sweep killed
    by a redeploy still shows up (and keeps the queries already stored),
    instead of vanishing without a trace."""
    cur = con.execute(
        """INSERT INTO dealer_ad_runs (source, started_at, finished_at, ads_seen, ads_new,
               ads_updated, queries, status, error) VALUES (?,?,?,?,?,?,?,?,?)""",
        (source, started, None, 0, 0, 0, 0, "running", None),
    )
    return cur.lastrowid


def _update_run(con, run_id: int, stats: dict, status: str, error: str | None,
                finished: bool = False) -> None:
    con.execute(
        """UPDATE dealer_ad_runs SET finished_at=?, ads_seen=?, ads_new=?, ads_updated=?,
               queries=?, status=?, error=? WHERE id=?""",
        (_now() if finished else None, stats["seen"], stats["new"], stats["updated"],
         stats["queries"], status, error, run_id),
    )


def collect_once(queries: list[dict] | None = None, max_ads: int | None = None,
                 dry_run: bool = False, client: ApifyClient | None = None) -> dict:
    """One sweep over the watchlist. Returns the run stats plus the run id.

    A query that fails (actor error, bad keyword) is recorded in
    failed_queries and the sweep continues; the run is "error" only when
    no query succeeded. The APIFY_TOKEN check happens up front, before
    any run starts, so a missing token costs nothing.

    Each query commits in its own session (like listings per family): a
    killed sweep keeps the queries already done instead of losing the
    whole sweep, and it never holds the SQLite write lock for ~65 minutes.
    """
    source = "apify-meta-ad-library"
    started = _now()
    stats = {"seen": 0, "new": 0, "updated": 0, "queries": 0}
    failed: list[dict] = []
    max_ads = max_ads if max_ads is not None else config.DEALER_ADS_MAX_ADS
    run_id = None
    try:
        with db.session() as con:
            run_id = _start_run(con, source, started)
    except Exception:
        # run tracking failed (DB locked/unreachable): the sweep still runs,
        # it just has no run row to update.
        log.exception("dealer ads: could not record the run start")
    # Default if the sweep dies mid-run (killed process, KeyboardInterrupt):
    # the run row stays as evidence instead of vanishing.
    status, error = "error", "interrupted: sweep did not finish"
    try:
        # Built inside the try on purpose: a missing APIFY_TOKEN becomes a
        # recorded "error" run instead of a traceback (same as listings).
        client = client or ApifyClient()
        for q in (queries if queries is not None else DEFAULT_QUERIES):
            label = f"{q['brand']} {q['model']}"
            try:
                raw_rows = client.run_search(q["terms"], country=config.DEALER_ADS_COUNTRY,
                                             max_ads=max_ads)
                rows = [r for raw in raw_rows
                        if (r := normalize_ad(raw, label, q["brand"], q["model"])) is not None
                        and is_instagram(r)]
                # F6: re-attribute by the ad's own text before storing; a
                # row can move to a sibling model, so store per attributed
                # (brand, model) group under the original query label.
                rows = [attribute_row(r, q["brand"], q["model"]) for r in rows]
                stats["seen"] += len(rows)
                stats["queries"] += 1
                if not dry_run:
                    groups: dict[tuple[str, str], list[dict]] = {}
                    for r in rows:
                        groups.setdefault((r["brand"], r["model"]), []).append(r)
                    with db.session() as con:
                        for (b, m), grows in groups.items():
                            n, u = store_ads(con, grows, label, b, m)
                            stats["new"] += n
                            stats["updated"] += u
                log.info("dealer ads %s: %d ads (%d new)", label, len(rows), stats["new"])
            except Exception as e:  # one bad query must not kill the sweep
                failed.append({"query": label, "error": f"{type(e).__name__}: {e}"})
                log.exception("dealer ads %s failed", label)
            if run_id is not None:
                with db.session() as con:
                    _update_run(con, run_id, stats, "running",
                                None if not failed else "failed queries: " + "; ".join(
                                    f"{f['query']}: {f['error']}" for f in failed))
        status = "ok" if stats["queries"] else "error"
        error = ("failed queries: " + "; ".join(f"{f['query']}: {f['error']}" for f in failed)
                 if failed else None)
    except Exception as e:  # a failed run is recorded, never hidden, and writes nothing partial
        status, error = "error", f"{type(e).__name__}: {e}"
        log.exception("dealer ads collection failed")
    finally:
        if run_id is not None:
            with db.session() as con:
                _update_run(con, run_id, stats, status, error, finished=True)
    if not dry_run and stats["queries"]:
        # Round 24 (C1): every finished sweep recomputes the qualified
        # offers registry from the fresh base. A qualification failure
        # must not fail the sweep — the ads are already stored.
        try:
            from . import qualify as qualify_mod
            with db.session() as con:
                qualify_mod.qualify_all(con)
        except Exception:
            log.exception("dealer ads: offer qualification failed")
        # Round 28 (item 2): with the registry recomputed, price/offer
        # alerts are evaluated against it. Same isolation rule: an
        # alert failure never fails the sweep.
        try:
            from .. import alerts
            with db.session() as con:
                alerts.evaluate_and_notify(con)
        except Exception:
            log.exception("dealer ads: price-alert evaluation failed")
    out = {"run_id": run_id, "status": status, **stats}
    if failed:
        out["failed_queries"] = failed
    if error:
        out["error"] = error
    return out


def summary(con, brand: str | None = None, model: str | None = None,
            limit: int = 50) -> dict:
    """Review snapshot for GET /api/admin/dealer-ads: counts by model + recent ads."""
    where, args = [], []
    if brand:
        where.append("brand=?")
        args.append(brand)
    if model:
        where.append("model=?")
        args.append(model)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    by_model = [dict(r) for r in con.execute(
        f"""SELECT brand, model, COUNT(*) AS ads, COUNT(DISTINCT page_name) AS advertisers,
               MAX(last_seen) AS last_seen FROM dealer_ads {clause}
               GROUP BY brand, model ORDER BY ads DESC""", args)]
    recent = [dict(r) for r in con.execute(
        f"""SELECT ad_archive_id, query, brand, model, platform, page_name, page_id,
               ad_text, title, cta_text, link_url, ad_library_url, creative_type,
               started_on, is_active, first_seen, last_seen,
               preco_anunciado, preco_de, parcela_anunciada, prazo_parcelas,
               taxa_zero, bonus_rs, ipva_gratis, emplac_gratis,
               preco_confianca, valores_extraidos, local_inferido,
               provavel_usado, canal_direto FROM dealer_ads {clause}
               ORDER BY last_seen DESC, started_on DESC LIMIT ?""", [*args, limit])]
    last_run = con.execute(
        "SELECT id, started_at, finished_at, ads_seen, ads_new, queries, status, error "
        "FROM dealer_ad_runs ORDER BY id DESC LIMIT 1").fetchone()
    out = {"by_model": by_model, "ads": recent,
           "last_run": dict(last_run) if last_run else None}
    # Round 24 (C2): the qualified offers registry + the quarantine counts
    # by reason, so what was excluded — and why — is auditable here.
    from . import qualify as qualify_mod
    out["ofertas"] = qualify_mod.registry_rows(con)
    out["quarentena"] = qualify_mod.quarantine_counts(con)
    fresh, sweep_at = qualify_mod.sweep_freshness(con)
    out["ofertas_frescas"] = fresh
    out["varredura_em"] = sweep_at
    return out
