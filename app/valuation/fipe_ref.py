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


def _brand_code(brand: str) -> str | None:
    b = _norm(brand)
    code = next((str(x["code"]) for x in _brands() if _norm(x["name"]) == b), None)
    if not code:
        code = next((str(x["code"]) for x in _brands() if b in _norm(x["name"]) or _norm(x["name"]) in b), None)
    return code


def _fetch_year(brand_code: str, model_code: str, model_year: int):
    """(value, month, code_fipe) for one FIPE model/year, or None."""
    years = [y for y in _years(brand_code, model_code) if str(y.get("code", "")).startswith(f"{model_year}-")]
    if not years:
        return None
    years.sort(key=lambda y: str(y["code"]))  # "-1" (gasoline/flex) before "-2"/"-3"
    data = _get(f"/cars/brands/{brand_code}/models/{model_code}/years/{years[0]['code']}")
    value = _parse_price(data.get("price") or data.get("Valor") or "")
    if not value:
        return None
    return value, data.get("referenceMonth") or data.get("MesReferencia"), \
        data.get("codeFipe") or data.get("CodigoFipe")


def _lookup(brand: str, model: str, model_year: int) -> dict | None:
    brand_code = _brand_code(brand)
    if not brand_code:
        return None
    m = _norm(model)
    candidates = [x for x in _models(brand_code) if m in _norm(x["name"])]
    if not candidates:
        return None
    candidates.sort(key=lambda x: len(_norm(x["name"])))  # shortest name first: the base model, not a trim
    got = _fetch_year(brand_code, str(candidates[0]["code"]), model_year)
    if not got:
        return None
    value, month, code_fipe = got
    return {"value": value, "month": month, "code_fipe": code_fipe,
            "label": "FIPE (média nacional)"}


# --- Round 36: the FIPE reference matched to the buyer's declared version ---
#
# The base lookup above deliberately picks the family's base model. Shown
# next to a valuation of a declared trim, that compares two different cars
# (the round-35 simulation's "R$ 10k above FIPE" was exactly this artifact:
# a family median against the base trim's FIPE). When the version is known,
# the honest reference is that version's own FIPE model. Matching is
# conservative by design: the declared displacement must match exactly when
# present, at least one discriminating trim token must be shared with the
# FIPE model name, and the winner must be unique (ties broken only by the
# fewest extra tokens beyond what the buyer declared — the same
# least-specified bias as the base lookup's shortest name). Any ambiguity
# returns None and the caller falls back to the base reference, declared
# as such (matched_version False). Display only, like everything here.

_DISP_RE = re.compile(r"(\d)\s*[.,]\s*(\d)")
_GENERIC_TRIM = {"flex", "gasolina", "alcool", "etanol", "diesel", "eletrico", "hibrido"}


def _displacement(text) -> str | None:
    m = _DISP_RE.search(str(text or ""))
    return f"{m.group(1)}.{m.group(2)}" if m else None


def _trim_tokens(text, model_norm: str) -> set:
    out = set()
    for t in _norm(text).split():
        if t in model_norm.split() or t in _GENERIC_TRIM:
            continue
        if t.isdigit() or re.fullmatch(r"\d+p", t):  # displacement digits, door counts
            continue
        out.add(t)
    return out


def _lookup_version(brand: str, model: str, model_year: int, version_text: str) -> dict | None:
    brand_code = _brand_code(brand)
    if not brand_code:
        return None
    m = _norm(model)
    # The model must appear as a whole token ("argo" must not match "Doblo Cargo").
    candidates = [x for x in _models(brand_code) if m in _norm(x["name"]).split()]
    vdisp = _displacement(version_text)
    vtoks = _trim_tokens(version_text, m)
    if not vtoks:
        return None
    scored = []
    for x in candidates:
        name = x["name"]
        if vdisp and _displacement(name) != vdisp:
            continue
        ctoks = _trim_tokens(name, m)
        overlap = len(vtoks & ctoks)
        if overlap >= 1:
            scored.append((overlap, len(ctoks - vtoks), x))
    if not scored:
        return None
    best = max(s[0] for s in scored)
    winners = [s for s in scored if s[0] == best]
    fewest = min(s[1] for s in winners)
    winners = [s for s in winners if s[1] == fewest]
    if len(winners) != 1:
        return None
    winner = winners[0][2]
    got = _fetch_year(brand_code, str(winner["code"]), model_year)
    if not got:
        return None
    value, month, code_fipe = got
    return {"value": value, "month": month, "code_fipe": code_fipe,
            "label": "FIPE (média nacional)", "model": winner["name"], "matched_version": True}


def get_reference_version(brand: str, model: str, model_year: int, version_text: str) -> dict | None:
    """FIPE price for the declared version's own FIPE model, or None. Best effort only."""
    try:
        return _lookup_version(brand, model, model_year, version_text)
    except Exception as e:  # mirror down, no match, bad payload: caller falls back to the base reference
        log.warning("FIPE por versão indisponível para %s %s %s (%s): %s", brand, model, model_year, version_text, e)
        return None


def reference_for_family(family_id: str, model_year: int, version_text: str | None = None) -> dict | None:
    """FIPE reference for one used-car family/year, or None. Never raises.

    Round 36: with a declared version, the reference is that version's own
    FIPE model when it matches unambiguously (the dict then carries
    "model" and matched_version=True); when it does not match, the base
    reference comes back declared (matched_version=False) so the screen
    can say it is the family's base model. With no version, the dict is
    exactly what it has always been — no new keys."""
    try:
        from .. import db
        with db.session() as con:
            fam = con.execute("SELECT brand, model FROM used_families WHERE family_id=?", (family_id,)).fetchone()
        if not fam:
            return None
        if version_text and str(version_text).strip():
            got = get_reference_version(fam["brand"], fam["model"], model_year, str(version_text))
            if got:
                return got
            base = get_reference(fam["brand"], fam["model"], model_year)
            if base is None:
                return None
            out = dict(base)
            out["matched_version"] = False
            return out
        return get_reference(fam["brand"], fam["model"], model_year)
    except Exception as e:
        log.warning("FIPE indisponível para %s %s: %s", family_id, model_year, e)
        return None
