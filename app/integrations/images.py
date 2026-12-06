"""Vehicle pictures, only from licensed sources.

1. data/car_images.csv: pictures the team has the right to use (a provider's licence, the automaker's written
   permission, a dealer's own photos). One row per catalog id or per brand+model, with the credit to show.
2. An image API under contract, chosen by CARROCERTO_IMAGE_PROVIDER. Only 'imagin' is written (IMAGIN.studio,
   needs IMAGIN_CUSTOMER, the customer key from the contract); the model name it expects can be set per row in
   the CSV (column imagin_model) when it differs from the catalog's.
Without either, nothing is returned and the app keeps the drawn silhouette. Pictures are never copied from
automaker or press sites: they are copyrighted.
"""
from __future__ import annotations

import csv
import functools
import os
import re
import unicodedata
from urllib.parse import urlencode

from ..config import ROOT

CSV = ROOT / "data" / "car_images.csv"


def _slug(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


@functools.lru_cache(maxsize=1)
def _rows() -> dict:
    if not CSV.exists():
        return {}
    with CSV.open(encoding="utf-8") as f:
        return {r["key"].strip().lower(): r for r in csv.DictReader(f) if r.get("key")}


def _imagin(car: dict, row: dict | None) -> dict | None:
    key = os.environ.get("IMAGIN_CUSTOMER")
    if os.environ.get("CARROCERTO_IMAGE_PROVIDER") != "imagin" or not key:
        return None
    model = (row or {}).get("imagin_model") or _slug(car["model"])
    q = {"customer": key, "make": _slug(car["brand"]), "modelFamily": model, "angle": "01", "width": "800",
         "zoomType": "fullscreen"}
    return {"url": "https://cdn.imagin.studio/getImage?" + urlencode(q), "credito": "Imagem: IMAGIN.studio", "ilustrativa": True}


def image(car: dict) -> dict | None:
    """Picture for a catalog car: {url, credito, ilustrativa} or None."""
    rows = _rows()
    row = rows.get(car["id"].lower()) or rows.get(f'{car["brand"]}|{car["model"]}'.lower())
    if row and row.get("url"):
        return {"url": row["url"], "credito": row.get("credit") or "", "ilustrativa": row.get("version_exact", "").strip() != "1"}
    return _imagin(car, row)
