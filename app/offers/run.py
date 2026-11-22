"""Weekly offer crawl: official sites first (screenshots + text read by Claude), web search when a site blocks
automated access or has no verified URL. Run with `python -m scripts.crawl_offers` (cron) or the in-app scheduler."""
from __future__ import annotations
import json
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from .. import db
from ..config import DATA_DIR
from . import capture, extract, store

log = logging.getLogger("carrocerto.offers")
try:
    BRT = ZoneInfo("America/Sao_Paulo")
except ZoneInfoNotFoundError:  # Windows without the tzdata package; Brazil has had no daylight saving time since 2019
    BRT = timezone(timedelta(hours=-3), "BRT")


def sources(ids=None):
    srcs = json.loads((DATA_DIR / "offer_sources.json").read_text(encoding="utf-8"))
    return [s for s in srcs if not ids or s["id"] in ids]


def crawl_source(src, client=None, capture_fn=None, now=None):
    """Returns a summary dict; never raises (errors are recorded in crawl_runs)."""
    store.init()
    started = (now or datetime.now()).isoformat(timespec="seconds")
    summary = {"source_id": src["id"], "method": "site", "pages": 0, "blocked": 0, "offers": 0, "auto_approved": 0, "needs_review": 0, "error": None}
    try:
        caps = (capture_fn or capture.capture_source)(src) if src.get("start_urls") else []
        usable = [c for c in caps if not c.blocked and not c.robots_disallowed and not c.error and c.images]
        summary["pages"], summary["blocked"] = len(usable), sum(c.blocked for c in caps)
        items, rates = [], []
        if usable:
            for cap in usable:
                data = extract.extract_page(cap, src, client)
                for o in data["offers"]:
                    o.setdefault("source_url", cap.url)
                    o["source_url"] = o["source_url"] or cap.url
                    v, status, reasons = store.validate_offer(o, src, cap.text)
                    if v:
                        items.append((v, status, reasons))
                rates += data["bank_rates"]
            seen = store.save_offers(src, items, via="site")
            store.end_missing(src["id"], seen)
            store.save_bank_rates(src, rates, via="site")
        else:
            summary["method"] = "search"
            data, _ = extract.search_source(src, client)
            for o in data["offers"]:
                v, status, reasons = store.validate_offer(o, src, None)
                if v:
                    items.append((v, status, reasons))
            store.save_offers(src, items, via="search")
            store.save_bank_rates(src, data["bank_rates"], via="search")
        summary["offers"] = len(items)
        summary["auto_approved"] = sum(s == "auto_approved" for _, s, _ in items)
        summary["needs_review"] = sum(s == "needs_review" for _, s, _ in items)
    except Exception as e:
        log.exception("crawl failed for %s", src["id"])
        summary["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    with db.session() as con:
        con.execute("""INSERT INTO crawl_runs (started_at, finished_at, source_id, method, pages, blocked, offers, auto_approved, needs_review, error)
                       VALUES (?,?,?,?,?,?,?,?,?,?)""", (started, datetime.now().isoformat(timespec="seconds"), src["id"], summary["method"],
                                                         summary["pages"], summary["blocked"], summary["offers"], summary["auto_approved"],
                                                         summary["needs_review"], summary["error"]))
    return summary


def crawl_all(ids=None, client=None):
    return [crawl_source(s, client) for s in sources(ids)]


def last_run():
    store.init()
    with db.session() as con:
        r = con.execute("SELECT MAX(started_at) FROM crawl_runs").fetchone()[0]
    return datetime.fromisoformat(r) if r else None


def _due(now_brt: datetime, last: datetime | None) -> bool:
    """Mondays from 06:00 (Brasília), once a week; also on first start if it never ran."""
    if last is None:
        return True
    return now_brt.weekday() == 0 and now_brt.hour >= 6 and datetime.now() - last > timedelta(days=6)


def start_scheduler():
    """In-process weekly scheduler, enabled with CARROCERTO_OFFER_CRAWL=weekly (use cron instead if you run several workers)."""
    if os.environ.get("CARROCERTO_OFFER_CRAWL") != "weekly":
        return None

    def loop():
        import time
        while True:
            try:
                if _due(datetime.now(BRT), last_run()):
                    log.info("weekly offer crawl starting")
                    crawl_all()
            except Exception:
                log.exception("scheduler iteration failed")
            time.sleep(3600)

    t = threading.Thread(target=loop, daemon=True, name="offer-crawl")
    t.start()
    return t
