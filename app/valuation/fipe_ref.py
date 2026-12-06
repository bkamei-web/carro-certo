"""FIPE as a display-only reference. NEVER imported by the valuation calculation.

The FIPE table is a monthly national average of asking prices; it does not see km,
version, region or condition, so it must never enter a valuation. It is shown on the
screen only because buyers know it. The lookup uses the free FipeAPI mirror
(Parallelum, no key, 500 calls/day); if it is down, slow or has no match, this module
returns None and the screen simply hides the FIPE line — the valuation is unaffected.
"""
from __future__ import annotations
import logging
import re
import unicodedata
from functools import lru_cache
import httpx

log = logging.getLogger("carrocerto.fipe_ref")

BASE_URL = "https://fipe.parallelum.com.br/api/v2"
TIMEOUT = 10.0


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _parse_price(text: str) -> float | None:
    try:
        return float(str(text).replace("R$", "").replace(".", "").replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _get(path: str):
    with httpx.Client(timeout=TIMEOUT) as client:
        r = client.get(BASE_URL + path)
        r.raise_for_status()
        return r.json()


@lru_cache(maxsize=64)
def _brands() -> list:
    return _get("/cars/brands")


@lru_cache(maxsize=256)
def _models(brand_code: str) -> list:
    return _get(f"/cars/brands/{brand_code}/models")


@lru_cache(maxsize=512)
def _years(brand_code: str, model_code: str) -> list:
    return _get(f"/cars/brands/{brand_code}/models/{model_code}/years")


def get_reference(brand: str, model: str, model_year: int) -> dict | None:
    """FIPE price for one model/year, or None. Best effort only — never raises."""
    try:
        return _lookup(brand, model, model_year)
    except Exception as e:  # FipeAPI down, no match, bad payload: hide the line, keep the valuation
        log.warning("FIPE indisponível para %s %s %s: %s", brand, model, model_year, e)
        return None


def _lookup(brand: str, model: str, model_year: int) -> dict | None:
    b = _norm(brand)
    brand_code = next((str(x["code"]) for x in _brands() if _norm(x["name"]) == b), None)
    if not brand_code:
        brand_code = next((str(x["code"]) for x in _brands() if b in _norm(x["name"]) or _norm(x["name"]) in b), None)
    if not brand_code:
        return None
    m = _norm(model)
    candidates = [x for x in _models(brand_code) if m in _norm(x["name"])]
    if not candidates:
        return None
    candidates.sort(key=lambda x: len(_norm(x["name"])))  # shortest name first: the base model, not a trim
    model_code = str(candidates[0]["code"])
    years = [y for y in _years(brand_code, model_code) if str(y.get("code", "")).startswith(f"{model_year}-")]
    if not years:
        return None
    years.sort(key=lambda y: str(y["code"]))  # "-1" (gasoline/flex) before "-2"/"-3"
    data = _get(f"/cars/brands/{brand_code}/models/{model_code}/years/{years[0]['code']}")
    value = _parse_price(data.get("price") or data.get("Valor") or "")
    if not value:
        return None
    return {"value": value, "month": data.get("referenceMonth") or data.get("MesReferencia"),
            "code_fipe": data.get("codeFipe") or data.get("CodigoFipe"),
            "label": "FIPE (média nacional)"}


def reference_for_family(family_id: str, model_year: int) -> dict | None:
    """FIPE reference for one used-car family/year, or None. Never raises."""
    try:
        from .. import db
        with db.session() as con:
            fam = con.execute("SELECT brand, model FROM used_families WHERE family_id=?", (family_id,)).fetchone()
        if not fam:
            return None
        return get_reference(fam["brand"], fam["model"], model_year)
    except Exception as e:
        log.warning("FIPE indisponível para %s %s: %s", family_id, model_year, e)
        return None
