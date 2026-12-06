"""Ingestion of market data feeds.

Each source is an adapter that yields normalized dicts. Production adapters should come from
licensed/partner feeds (classifieds partner APIs, dealer DMS stock exports, transaction indices,
auction results). Do not scrape sites whose terms forbid it.

Listing CSV columns:     source,external_id,brand,model,version,model_year,km,uf,seller_type,asking_price,listed_on,delisted_on
Transaction CSV columns: source,channel,brand,model,model_year,km,uf,price,closed_on
"""
from __future__ import annotations
import csv
import io
import re
import unicodedata
from datetime import date
from typing import Iterable, Protocol
from .. import db
from ..config import REGION


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9!]+", " ", s).strip()


class FamilyResolver:
    """Maps free-text brand/model (as written in listings) to a used-car family."""

    def __init__(self, con):
        self.index = []
        for f in con.execute("SELECT family_id, brand, aliases FROM used_families"):
            for a in f["aliases"].split("|"):
                self.index.append((norm(f["brand"]), norm(a), f["family_id"]))
        self.index.sort(key=lambda t: -len(t[1]))  # longest alias first: "onix plus" before "onix"

    def resolve(self, brand: str, model: str) -> str | None:
        b, m = norm(brand), f" {norm(model)} "
        for fb, alias, fid in self.index:
            if (fb in b or b in fb) and f" {alias} " in m:
                return fid
        return None


# Version level of a listing, from its free-text trim. Conservative on purpose: only strong
# keywords classify; anything else is None (the ad is kept, but it does not join a
# version-filtered median). Mixing entry and top trims in one median would move the value
# by 30% or more (e.g. Toro Endurance vs. Volcano), so the median prefers same-level ads.
_VERSION_TOP = ("volcano", "ultra", "ranch", "limited", "srx", "highline", "pro-4x", "z71",
                "high country", "ltz", "srv", "xlt", "wildtrak", "platinum", "titanium", "aventure",
                "cross", "premier", "hype", "iconic", "audace", "tech", "gt")
_VERSION_MID = ("freedom", "comfort", "lt", "xls", "lxs", "ex", "exl", "advance", "intense",
                "zen", "attraction")
_VERSION_ENTRY = ("endurance", "like", "drive", "work", "wt", "sr", "pro",
                  "attractive", "easy", "life", "standard", "base", "express", "cargo")


def classify_version(version_text: str | None) -> str | None:
    """'entrada' | 'intermediaria' | 'topo' | None, from the trim text of one ad."""
    v = f" {norm(version_text or '')} "
    if any(f" {k} " in v or v.startswith(f" {k} ") or f" {k}" in v for k in _VERSION_TOP):
        return "topo"
    if any(f" {k} " in v or f" {k}" in v for k in _VERSION_MID):
        return "intermediaria"
    if any(f" {k} " in v or f" {k}" in v for k in _VERSION_ENTRY):
        return "entrada"
    return None


class Source(Protocol):
    name: str
    def listings(self) -> Iterable[dict]: ...
    def transactions(self) -> Iterable[dict]: ...


def _valid_listing(r) -> bool:
    # listed_on must be a real ISO date: a bad date ("2026/11/01") ingests
    # fine and then breaks every valuation with ValueError in fromisoformat.
    try:
        date.fromisoformat(r["listed_on"])
    except (TypeError, ValueError):
        return False
    return (r["uf"] in REGION and r["seller_type"] in ("private", "dealer") and 1990 <= r["model_year"] <= 2027
            and 0 <= r["km"] < 600_000 and 8_000 <= r["asking_price"] < 3_000_000)


def purge_synthetic(con, table: str, families: set) -> int:
    """Real data replaces the simulated bootstrap: drops synthetic rows of the families a real feed now covers."""
    if not families:
        return 0
    q = ",".join("?" * len(families))
    return con.execute(f"DELETE FROM {table} WHERE synthetic = 1 AND family_id IN ({q})", sorted(families)).rowcount


def ingest_listings(rows: Iterable[dict], synthetic=False, replace_synthetic=False) -> dict:
    stats = {"inserted": 0, "unmatched": 0, "invalid": 0, "duplicates": 0}
    covered = set()
    with db.session() as con:
        res = FamilyResolver(con)
        for raw in rows:
            fid = raw.get("family_id") or res.resolve(raw.get("brand", ""), raw.get("model", ""))
            if not fid:
                stats["unmatched"] += 1
                continue
            try:
                r = {"source": raw["source"], "external_id": str(raw.get("external_id") or ""), "family_id": fid,
                     "version_text": raw.get("version", ""), "model_year": int(raw["model_year"]), "km": int(float(raw["km"])),
                     "uf": raw["uf"].upper(), "seller_type": raw["seller_type"], "asking_price": float(raw["asking_price"]),
                     "listed_on": raw["listed_on"], "delisted_on": raw.get("delisted_on") or None, "synthetic": int(synthetic),
                     # Feeds without a condition (CSV imports) are used-car feeds; the
                     # Webmotors client always sets "new"/"used" from the ad itself.
                     "condition": (raw.get("condition") or "used")}
            except (KeyError, ValueError, TypeError):
                # int(float(None)) is TypeError, not ValueError: one bad row
                # (e.g. km None) used to abort the whole family's batch.
                stats["invalid"] += 1
                continue
            if not _valid_listing(r):
                stats["invalid"] += 1
                continue
            cur = con.execute("""INSERT OR IGNORE INTO listings (source, external_id, family_id, version_text, model_year, km, uf,
                                 seller_type, asking_price, listed_on, delisted_on, synthetic, condition)
                                 VALUES (:source,:external_id,:family_id,:version_text,:model_year,:km,:uf,:seller_type,
                                 :asking_price,:listed_on,:delisted_on,:synthetic,:condition)""", r)
            stats["inserted" if cur.rowcount else "duplicates"] += 1
            covered.add(fid)
        if replace_synthetic and not synthetic:
            stats["simulated_removed"] = purge_synthetic(con, "listings", covered)
            stats["families"] = len(covered)
    return stats


def ingest_transactions(rows: Iterable[dict], synthetic=False, replace_synthetic=False) -> dict:
    stats = {"inserted": 0, "unmatched": 0, "invalid": 0}
    covered = set()
    with db.session() as con:
        res = FamilyResolver(con)
        for raw in rows:
            fid = raw.get("family_id") or res.resolve(raw.get("brand", ""), raw.get("model", ""))
            if not fid:
                stats["unmatched"] += 1
                continue
            try:
                r = (raw["source"], raw["channel"], fid, int(raw["model_year"]), int(float(raw.get("km") or 0)) or None,
                     (raw.get("uf") or "").upper() or None, float(raw["price"]), raw["closed_on"], int(synthetic))
            except (KeyError, ValueError, TypeError):
                # same as listings above: a None in a numeric field is TypeError.
                stats["invalid"] += 1
                continue
            if r[1] not in ("private_sale", "dealer_tradein", "instant_buyer", "auction") or r[6] < 5000:
                stats["invalid"] += 1
                continue
            con.execute("""INSERT INTO transactions (source, channel, family_id, model_year, km, uf, price, closed_on, synthetic)
                           VALUES (?,?,?,?,?,?,?,?,?)""", r)
            stats["inserted"] += 1
            covered.add(fid)
        if replace_synthetic and not synthetic:
            stats["simulated_removed"] = purge_synthetic(con, "transactions", covered)
            stats["families"] = len(covered)
    return stats


def market_coverage() -> dict:
    """How much of the market data is real (partner feeds, user reports) versus the simulated bootstrap.

    The listings counts are used cars only: 0 km rows (condition='new') are excluded
    and reported separately under "novos_0km", so a 0 km sweep never inflates the
    used-car coverage. Legacy rows (condition NULL) count as used, as before.
    """
    # Used-car rows only: NULL (legacy) or anything but 'new'.
    USED = "(condition IS NULL OR condition <> 'new')"
    with db.session() as con:
        out = {}
        for t in ("listings", "transactions"):
            if t == "listings":
                real, sim = con.execute(
                    f"SELECT COALESCE(SUM(synthetic=0),0), COALESCE(SUM(synthetic=1),0) FROM {t} WHERE {USED}").fetchone()
                fam = con.execute(f"SELECT COUNT(DISTINCT family_id) FROM {t} WHERE synthetic=0 AND {USED}").fetchone()[0]
                srcs = [dict(r) for r in con.execute(
                    f"SELECT source, COUNT(*) n FROM {t} WHERE synthetic=0 AND {USED} GROUP BY source ORDER BY n DESC")]
            else:
                real, sim = con.execute(f"SELECT COALESCE(SUM(synthetic=0),0), COALESCE(SUM(synthetic=1),0) FROM {t}").fetchone()
                fam = con.execute(f"SELECT COUNT(DISTINCT family_id) FROM {t} WHERE synthetic=0").fetchone()[0]
                srcs = [dict(r) for r in con.execute(f"SELECT source, COUNT(*) n FROM {t} WHERE synthetic=0 GROUP BY source ORDER BY n DESC")]
            out[t] = {"reais": real, "simulados": sim, "familias_com_dado_real": fam, "fontes": srcs}
        out["familias"] = con.execute("SELECT COUNT(*) FROM used_families").fetchone()[0]
        n0, f0 = con.execute(
            "SELECT COUNT(*), COUNT(DISTINCT family_id) FROM listings WHERE synthetic=0 AND condition='new'").fetchone()
        out["novos_0km"] = {"reais": n0, "familias_com_dado_real": f0}
        try:
            last = con.execute("SELECT * FROM feed_runs WHERE source='webmotors' ORDER BY id DESC LIMIT 1").fetchone()
            out["ultima_coleta"] = dict(last) if last else None
            last0 = con.execute("SELECT * FROM feed_runs WHERE source='webmotors-0km' ORDER BY id DESC LIMIT 1").fetchone()
            out["ultima_coleta_0km"] = dict(last0) if last0 else None
        except Exception:
            out["ultima_coleta"] = None
            out["ultima_coleta_0km"] = None
        names = {r["family_id"]: f"{r['brand']} {r['model']}" for r in con.execute("SELECT family_id, brand, model FROM used_families")}
    from .depreciation import measured
    out["depreciacao_medida"] = [{"modelo": names.get(k, k), "perda_ano": v["dep_rate"], "anuncios": v["n"]}
                                 for k, v in sorted(measured().items(), key=lambda kv: names.get(kv[0], kv[0]))]
    return out


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))
