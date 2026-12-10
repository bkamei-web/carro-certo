"""Daily collection of real Webmotors listings (Railway Cron, never per click).

Runs once a day as `python -m scripts.collect_listings` (see scripts/collect_listings.py).
Reads the scope from data/market_scope.json — v1 is the whole of Brazil, every model in
the catalog — fetches each family from the ReefAPI Webmotors engine and ingests the ads
with replace_synthetic=True, so real ads replace the simulated bootstrap family by
family. Every run is recorded in feed_runs, success or failure; a failed run never
writes a valuation and never falls back to synthetic data.

0 km mode (`condition="new"`, years 2026-2027, `python -m scripts.collect_listings
--condition new`): the same search with the ReefAPI `condition` filter, stored in the
same listings table with condition='new' (source 'webmotors-0km' in feed_runs). A 0 km
run never purges synthetic rows — those are the used-car bootstrap — and the used-car
medians exclude condition='new', so the two markets never mix.

Year bands (used runs only): the scope's `year_bands` (default [[2016, 2020],
[2021, 2026]]) split each family's search in two, so the thin old-year cells deepen —
a single 2016-2026 search returns the newest ads first and each family only gets
max_pages_per_family pages. An explicit year_min/year_max (CLI or admin endpoint)
collapses to a single band; 0 km runs always use their own single band.
"""
from __future__ import annotations
import json
import logging
from datetime import datetime, timezone
from .. import db
from ..config import DATA_DIR, REF_YEAR
from . import ingest
from .webmotors import WebmotorsClient, ReefAPIError, normalize_model

log = logging.getLogger("carrocerto.collect")


def load_scope() -> dict:
    path = DATA_DIR / "market_scope.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"families": "all", "year_min": REF_YEAR - 5, "page_size": 100, "max_pages_per_family": 3}


def _record_run(con, source: str, started: str, stats: dict, status: str, error: str | None = None) -> int:
    cur = con.execute(
        """INSERT INTO feed_runs (source, started_at, finished_at, listings_inserted, duplicates,
                                  unmatched, invalid, families, status, error)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (source, started, datetime.now(timezone.utc).isoformat(timespec="seconds"),
         stats.get("inserted", 0), stats.get("duplicates", 0), stats.get("unmatched", 0),
         stats.get("invalid", 0), stats.get("families", 0), status, error))
    return cur.lastrowid


def split_family_by_trim(brand: str, model: str, trim: str) -> str | None:
    """Sibling family for a row whose trim text disambiguates a shared model spelling.

    Webmotors returns some models in a form the free-text resolver cannot tell
    apart (probed 2026-12-06):
    - ONIX: hatch and sedan come back as model ONIX; the trim text separates
      them (\"PLUS\" in the trim -> Onix Plus sedan, gm-onixplus).
    - CITY: hatch and sedan come back as model CITY; \"HATCH\" in the trim ->
      City Hatchback, otherwise City Sedan.
    Returns None when the trim is empty (no guess from nothing) or the model
    has no sibling split.
    """
    brand = ingest.norm(brand)
    model = ingest.norm(model)
    trim = ingest.norm(trim or "")
    if not trim:
        return None
    if brand == "chevrolet" and model == "onix":
        return "gm-onixplus" if " plus " in f" {trim} " else "gm-onix"
    if brand == "honda" and model == "city":
        return "auto-honda-city-hatchback" if " hatch " in f" {trim} " else "auto-honda-city-sedan"
    return None


# Families whose real listings may belong to a sibling family because the
# aggregator returns them under one shared model spelling. The key is the
# family the row currently sits in; the value is the (brand, model) the
# trim split applies to. gm-onixplus is included so a hatch row that
# somehow landed in the sedan family moves back, too.
REATTRIBUTE_SOURCES: dict[str, tuple[str, str]] = {
    "gm-onix": ("chevrolet", "onix"),
    "gm-onixplus": ("chevrolet", "onix"),
    "honda-city": ("honda", "city"),
    "auto-honda-city-hatchback": ("honda", "city"),
    "auto-honda-city-sedan": ("honda", "city"),
}


def reattribute_listings(con) -> dict:
    """One-time re-attribution of existing real listings, in place, no API calls.

    Rows collected before the trim split existed (run 3, 2026-12-06) sit under
    the shared-model family: ONIX rows under gm-onix (hatch), CITY rows under
    honda-city. The targeted re-run could not move them because ingest dedups
    by (source, external_id). This moves each row to the sibling family its
    trim text names, using split_family_by_trim; rows with no trim text stay
    where they are. Only real rows (synthetic=0) are examined. Idempotent:
    a second run finds every row already in its target family and moves 0.
    """
    examined = 0
    moved: dict[str, int] = {}
    untouched = 0
    for family_id, (brand, model) in REATTRIBUTE_SOURCES.items():
        rows = con.execute(
            "SELECT id, version_text FROM listings WHERE family_id=? AND synthetic=0",
            (family_id,)).fetchall()
        for r in rows:
            examined += 1
            target = split_family_by_trim(brand, model, r["version_text"] or "")
            if target is None or target == family_id:
                untouched += 1
                continue
            con.execute("UPDATE listings SET family_id=? WHERE id=?", (target, r["id"]))
            moved[target] = moved.get(target, 0) + 1
    if moved:
        # an UPDATE must move the cache version too (round 23, F4): the
        # MAX(id)-based version stood still and the fitted caches kept
        # serving the pre-move families.
        db.bump_data_epoch(con)
    return {"examined": examined, "moved": moved,
            "moved_total": sum(moved.values()), "untouched": untouched}


def _attribute_row(resolver, fam, row):
    """Family id for one collected row, or None to let ingest_listings resolve it.

    Shared-model rows are split by trim via split_family_by_trim; Omoda/Jaecoo
    come back as bare numbers (\"5\"/\"7\"): the resolver has no alias for a bare
    number, but the search is make-scoped, so a row the resolver cannot place
    belongs to the family that was searched. Rows with no trim text are left
    to the resolver (no guess from nothing).
    """
    target = split_family_by_trim(row.get("brand") or "", row.get("model") or "",
                                  row.get("version") or "")
    if target is not None:
        return target
    brand = ingest.norm(row.get("brand") or "")
    model = ingest.norm(row.get("model") or "")
    if resolver.resolve(row.get("brand") or "", row.get("model") or "") is None:
        sent = normalize_model(fam["model"])
        if sent and brand == ingest.norm(fam["brand"]) and model == ingest.norm(sent):
            return fam["family_id"]
    return None


def year_bands_for(scope: dict, year_min: int | None, year_max: int | None) -> list[tuple[int, int]]:
    """Year bands for one used run.

    An explicit year_min/year_max (CLI --year-min/--year-max or the admin endpoint)
    is one band, exactly as requested. Otherwise the scope's `year_bands` win
    (default [[2016, 2020], [2021, 2026]]); a scope without bands falls back to the
    single (year_min, year_max) window. Malformed band entries are ignored; when
    nothing valid survives, the single window is used — a bad scope line must never
    stop a collection.
    """
    lo = int(scope.get("year_min", REF_YEAR - 5))
    hi = scope.get("year_max")
    hi = int(hi) if hi is not None else REF_YEAR
    if year_min is not None or year_max is not None:
        return [(int(year_min) if year_min is not None else lo,
                 int(year_max) if year_max is not None else hi)]
    bands = []
    for band in scope.get("year_bands") or []:
        try:
            blo, bhi = int(band[0]), int(band[1])
        except (TypeError, ValueError, IndexError):
            continue
        if blo <= bhi:
            bands.append((blo, bhi))
    return bands or [(lo, hi)]


def collect_once(families: list[str] | None = None, dry_run: bool = False,
                 client: WebmotorsClient | None = None, condition: str | None = None,
                 year_min: int | None = None, year_max: int | None = None) -> dict:
    """One collection pass. Returns the ingest stats plus the feed_runs id. Dry-run counts only.

    `condition`: None (default, the used run — no filter, behaviour unchanged) or
    "new" for the 0 km mode (years 2026-2027 by default, from scope["zero_km"]).
    A 0 km run is recorded under source 'webmotors-0km' and never purges synthetic
    rows. A used run searches each family in the scope's `year_bands` (two searches
    per family by default, ~1,400 credits for a full sweep); an explicit year_min /
    year_max collapses to a single band. One family failing (e.g. the aggregator
    rejecting its model name) no longer aborts the whole run: the failure is recorded
    and the remaining families still run. The run is 'error' only when no family
    succeeded, or when a fatal error happens outside the per-family loop."""
    if condition is not None and condition not in ("new", "used"):
        raise ValueError(f"condition inválido: {condition!r} (use 'new', 'used' ou None)")
    scope = load_scope()
    started = datetime.now(timezone.utc).isoformat(timespec="seconds")
    stats: dict = {"inserted": 0, "unmatched": 0, "invalid": 0, "duplicates": 0, "families": 0}
    failed_families: list[dict] = []
    failed_bands: list[dict] = []
    source = "webmotors-0km" if condition == "new" else "webmotors"
    try:
        client = client or WebmotorsClient()
        with db.session() as con:
            fams = [dict(r) for r in con.execute("SELECT family_id, brand, model FROM used_families")]
            resolver = ingest.FamilyResolver(con)
        if families:
            wanted = set(families)
            fams = [f for f in fams if f["family_id"] in wanted]
        if condition == "new":
            zk = scope.get("zero_km", {}) or {}
            bands = [(year_min if year_min is not None else int(zk.get("year_min", REF_YEAR)),
                      year_max if year_max is not None else int(zk.get("year_max", REF_YEAR + 1)))]
        else:
            bands = year_bands_for(scope, year_min, year_max)
        page_size = int(scope.get("page_size", 100))
        max_pages = int(scope.get("max_pages_per_family", 3))
        for fam in fams:
            rows: list[dict] = []
            band_errors = 0
            for blo, bhi in bands:
                try:
                    rows += client.search_all(fam["brand"], fam["model"], year_min=blo, year_max=bhi,
                                              max_pages=max_pages, page_size=page_size, condition=condition)
                except Exception as e:  # one bad band must not kill the other band or family
                    band_errors += 1
                    failed_bands.append({"family_id": fam["family_id"], "year_min": blo, "year_max": bhi,
                                         "error": f"{type(e).__name__}: {e}"})
                    log.warning("listings collection: family %s band %s-%s failed, continuing: %s",
                                fam["family_id"], blo, bhi, e)
            try:
                if band_errors == len(bands):
                    raise RuntimeError(f"todas as faixas de ano falharam ({len(bands)} faixas)")
                # One listing has one model year, so it belongs to exactly one band;
                # still dedupe by (source, external_id) so a band that repeats an ad
                # (or a fake client that ignores the year filter) never double-counts.
                seen: set[tuple] = set()
                unique_rows = []
                for row in rows:
                    key = (row.get("source"), row.get("external_id"))
                    if key not in seen:
                        seen.add(key)
                        unique_rows.append(row)
                rows = unique_rows
                if dry_run:
                    stats["inserted"] += len(rows)
                    stats["families"] += 1
                    continue
                for row in rows:
                    fid = _attribute_row(resolver, fam, row)
                    if fid is not None:
                        row["family_id"] = fid
                res = ingest.ingest_listings(rows, replace_synthetic=condition != "new")
                for k in ("inserted", "unmatched", "invalid", "duplicates"):
                    stats[k] += res.get(k, 0)
                stats["families"] += 1
            except Exception as e:  # one bad family must not kill the other 76
                failed_families.append({"family_id": fam["family_id"],
                                        "error": f"{type(e).__name__}: {e}"})
                log.warning("listings collection: family %s failed, continuing: %s",
                            fam["family_id"], e)
        error_parts: list[str] = []
        if failed_families:
            failed = ", ".join(f"{f['family_id']}: {f['error']}" for f in failed_families)
            error_parts.append(f"failed families: {failed}")
            status = "error" if stats["families"] == 0 else "ok"
        else:
            status = "ok"
        if failed_bands:
            band_txt = ", ".join(
                f"{b['family_id']} {b['year_min']}-{b['year_max']}: {b['error']}" for b in failed_bands)
            error_parts.append(f"failed bands: {band_txt}")
        error = "; ".join(error_parts) if error_parts else None
    except Exception as e:  # a failed run is recorded, never hidden, and writes nothing partial
        status, error = "error", f"{type(e).__name__}: {e}"
        log.exception("listings collection failed")
    with db.session() as con:
        run_id = _record_run(con, source, started, stats, status, error)
    if condition == "new" and not dry_run and status == "ok":
        # Round 28 (item 2): a finished 0 km collection is an alert
        # evaluation point — the model's lowest price in the 0 km base
        # is one of the alert facts. Isolated like the sweep hook: an
        # alert failure never fails the collection.
        try:
            from .. import alerts
            with db.session() as con:
                alerts.evaluate_and_notify(con)
        except Exception:
            log.exception("listings collection: price-alert evaluation failed")
    out = {"run_id": run_id, "status": status, "condition": condition or "used", **stats}
    if error:
        out["error"] = error
    if failed_families:
        out["failed_families"] = failed_families
    if failed_bands:
        out["failed_bands"] = failed_bands
    return out
