"""Dealer ratings from Google (Places API, official). Needs GOOGLE_PLACES_API_KEY; without it everything here returns None
and the app simply shows no ratings.

Google's terms: show the data with Google attribution, keep only place IDs long term. Results are cached for 24 hours,
only to avoid repeating the same paid search while a buyer moves through the steps."""
from __future__ import annotations

import json
import logging
import math
import os
from datetime import datetime, timedelta

from .. import db

log = logging.getLogger(__name__)
URL = "https://places.googleapis.com/v1/places:searchText"
FIELDS = "places.id,places.displayName,places.formattedAddress,places.rating,places.userRatingCount,places.location,places.googleMapsUri"
TTL = timedelta(hours=24)
SQL = "CREATE TABLE IF NOT EXISTS places_cache (q TEXT PRIMARY KEY, body TEXT NOT NULL, fetched_at TEXT NOT NULL)"


def enabled() -> bool:
    return bool(os.environ.get("GOOGLE_PLACES_API_KEY"))


def _search(q: str, n: int = 5) -> list[dict] | None:
    if not enabled():
        return None
    now = datetime.now()
    with db.session() as con:
        con.execute(SQL)
        row = con.execute("SELECT body, fetched_at FROM places_cache WHERE q=?", (q,)).fetchone()
    if row and now - datetime.fromisoformat(row["fetched_at"]) < TTL:
        return json.loads(row["body"])
    import httpx
    try:
        r = httpx.post(URL, timeout=10, headers={"X-Goog-Api-Key": os.environ["GOOGLE_PLACES_API_KEY"], "X-Goog-FieldMask": FIELDS},
                       json={"textQuery": q, "languageCode": "pt-BR", "regionCode": "BR", "maxResultCount": n})
        r.raise_for_status()
        places = r.json().get("places", [])
    except Exception as e:  # a failed lookup never breaks a simulation
        log.warning("google places %s: %s", q, e)
        return None
    with db.session() as con:
        con.execute("INSERT OR REPLACE INTO places_cache (q, body, fetched_at) VALUES (?,?,?)",
                    (q, json.dumps(places, ensure_ascii=False), now.isoformat(timespec="seconds")))
    return places


def _km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def dealers_near(brand: str, cidade: str, uf: str, n: int = 3) -> dict | None:
    """Authorised dealers of the brand around the buyer's city, with Google rating, number of reviews and distance."""
    if not enabled() or not brand or not cidade:
        return None
    center = _search(f"{cidade}, {uf}, Brasil", 1)
    found = _search(f"concessionária {brand} perto de {cidade} {uf}", 8) or []
    brand_l = brand.lower().replace("caoa ", "")
    out = []
    for p in found:
        name = (p.get("displayName") or {}).get("text", "")
        if brand_l not in name.lower():  # Google also returns other brands and repair shops
            continue
        d = _km(center[0]["location"], p["location"]) if center and p.get("location") and center[0].get("location") else None
        out.append({"nome": name, "endereco": p.get("formattedAddress"), "nota": p.get("rating"), "avaliacoes": p.get("userRatingCount"),
                    "distancia_km": round(d) if d is not None else None, "mapa": p.get("googleMapsUri"), "place_id": p.get("id")})
    out.sort(key=lambda x: (x["distancia_km"] if x["distancia_km"] is not None else 9999))
    return {"marca": brand, "cidade": cidade, "uf": uf, "concessionarias": out[:n], "fonte": "Google",
            "aviso": None if out else f"Nenhuma concessionária {brand} encontrada no Google perto de {cidade}."}


def rating_for(name: str, cidade: str, uf: str) -> dict | None:
    """Google rating of one partner dealer, found by name and city."""
    res = _search(f"{name} {cidade} {uf}", 1)
    if not res:
        return None
    p = res[0]
    return {"nota": p.get("rating"), "avaliacoes": p.get("userRatingCount"), "mapa": p.get("googleMapsUri"), "place_id": p.get("id")}
