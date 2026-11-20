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


class Source(Protocol):
    name: str
    def listings(self) -> Iterable[dict]: ...
    def transactions(self) -> Iterable[dict]: ...


def _valid_listing(r) -> bool:
    return (r["uf"] in REGION and r["seller_type"] in ("private", "dealer") and 1990 <= r["model_year"] <= 2027
            and 0 <= r["km"] < 600_000 and 8_000 <= r["asking_price"] < 3_000_000)


def ingest_listings(rows: Iterable[dict], synthetic=False) -> dict:
    stats = {"inserted": 0, "unmatched": 0, "invalid": 0, "duplicates": 0}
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
                     "listed_on": raw["listed_on"], "delisted_on": raw.get("delisted_on") or None, "synthetic": int(synthetic)}
            except (KeyError, ValueError):
                stats["invalid"] += 1
                continue
            if not _valid_listing(r):
                stats["invalid"] += 1
                continue
            cur = con.execute("""INSERT OR IGNORE INTO listings (source, external_id, family_id, version_text, model_year, km, uf,
                                 seller_type, asking_price, listed_on, delisted_on, synthetic)
                                 VALUES (:source,:external_id,:family_id,:version_text,:model_year,:km,:uf,:seller_type,
                                 :asking_price,:listed_on,:delisted_on,:synthetic)""", r)
            stats["inserted" if cur.rowcount else "duplicates"] += 1
    return stats


def ingest_transactions(rows: Iterable[dict], synthetic=False) -> dict:
    stats = {"inserted": 0, "unmatched": 0, "invalid": 0}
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
            except (KeyError, ValueError):
                stats["invalid"] += 1
                continue
            if r[1] not in ("private_sale", "dealer_tradein", "instant_buyer", "auction") or r[6] < 5000:
                stats["invalid"] += 1
                continue
            con.execute("""INSERT INTO transactions (source, channel, family_id, model_year, km, uf, price, closed_on, synthetic)
                           VALUES (?,?,?,?,?,?,?,?,?)""", r)
            stats["inserted"] += 1
    return stats


def read_csv(text: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(text)))
