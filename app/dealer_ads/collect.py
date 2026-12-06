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

import logging
from datetime import datetime, timezone

from app import config, db
from . import apify as apify_mod
from .apify import ApifyClient, is_instagram, normalize_ad
from .queries import DEFAULT_QUERIES

log = logging.getLogger("carrocerto.dealer_ads")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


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
        con.execute(
            """INSERT INTO dealer_ads (source, ad_archive_id, query, brand, model, platform,
                 page_name, page_id, ad_text, title, cta_text, link_url, ad_library_url,
                 creative_type, media_urls, started_on, ended_on, is_active,
                 first_seen, last_seen, raw_json)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(source, ad_archive_id, query) DO UPDATE SET
                 platform=excluded.platform, page_name=excluded.page_name,
                 page_id=excluded.page_id, ad_text=excluded.ad_text, title=excluded.title,
                 cta_text=excluded.cta_text, link_url=excluded.link_url,
                 ad_library_url=excluded.ad_library_url, creative_type=excluded.creative_type,
                 media_urls=excluded.media_urls, started_on=excluded.started_on,
                 ended_on=excluded.ended_on, is_active=excluded.is_active,
                 last_seen=excluded.last_seen, raw_json=excluded.raw_json""",
            (r["source"], r["ad_archive_id"], query, brand, model, r["platform"],
             r["page_name"], r["page_id"], r["ad_text"], r["title"], r["cta_text"],
             r["link_url"], r["ad_library_url"], r["creative_type"], r["media_urls"],
             r["started_on"], r["ended_on"], r["is_active"], now, now, r["raw_json"]),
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
                stats["seen"] += len(rows)
                stats["queries"] += 1
                if not dry_run:
                    with db.session() as con:
                        n, u = store_ads(con, rows, label, q["brand"], q["model"])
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
               started_on, is_active, first_seen, last_seen FROM dealer_ads {clause}
               ORDER BY last_seen DESC, started_on DESC LIMIT ?""", [*args, limit])]
    last_run = con.execute(
        "SELECT id, started_at, finished_at, ads_seen, ads_new, queries, status, error "
        "FROM dealer_ad_runs ORDER BY id DESC LIMIT 1").fetchone()
    return {"by_model": by_model, "ads": recent,
            "last_run": dict(last_run) if last_run else None}
