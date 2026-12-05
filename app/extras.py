"""Researched reference data shown to the buyer, each row with its source: maker warranty, fixed-price revisions, typical
direct-sale discounts, crash tests of twin platforms, measured resale and pickup payload."""
from __future__ import annotations

import csv
from functools import lru_cache

from .pricing import DATA_DIR


def _rows(name):
    p = DATA_DIR / name
    return list(csv.DictReader(open(p, encoding="utf-8"))) if p.exists() else []


def _num(x):
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return None


MODEL_YEARS = {("Ford", "Ranger"): 5, ("Volkswagen", "Amarok"): 5, ("Nissan", "Frontier"): 6, ("Renault", "Boreal"): 5,
               ("JAC", "Hunter"): 8, ("Fiat", "Strada"): 5}


@lru_cache(maxsize=1)
def _warranty():
    return {r["brand"].lower(): r for r in _rows("warranty_by_brand.csv")}


def warranty(car):
    r = _warranty().get(car["brand"].lower())
    if not r or not _num(r["years_car"]):
        return None
    km = r["km_car"]
    anos = MODEL_YEARS.get((car["brand"], car["model"]), int(_num(r["years_car"])))  # model exceptions noted in the same sources
    return {"anos": anos, "km": None if not km or km == "ilimitado" else int(_num(km)),
            "sem_limite_km": km == "ilimitado", "transferivel": r.get("transferable") or None,
            "bateria_anos": 8 if car["fuel"] in ("hev", "phev", "ev") else None,  # product decision: 8 years for every brand
            "observacao": r.get("conditions") or None, "fonte": r["source_url"], "data": r["source_date"]}


BODY_SUFFIX = ("sedan", "sedã", "hatchback", "hatch")


def _match(model, name):
    """Same model: exact, or one name adds only an engine (\"Tera 170 TSI\") or a body word (\"City Sedan\"). \"Corolla Cross\" is
    another model than \"Corolla\"."""
    a, b = model.lower().strip(), name.lower().strip()
    if a == b:
        return True
    lo, hi = (a, b) if len(a) < len(b) else (b, a)
    if not hi.startswith(lo + " "):
        return False
    rest = hi[len(lo) + 1:]
    return rest.split()[0] in BODY_SUFFIX or any(ch.isdigit() for ch in rest.split()[0]) or rest.split()[0] in ("dm-i", "(flex)")


def revisions(car):
    best = None
    for r in _rows("revision_prices.csv"):
        if r["brand"].lower() != car["brand"].lower() or not _match(car["model"], r["model"].split(" (")[0]):
            continue
        vals = [_num(r[k]) for k in ("rev1", "rev2", "rev3")]
        info = {"precos": vals if all(vals) else None, "intervalo_km": _num(r["interval_km"]), "fonte": r["source_url"],
                "data": r["source_date"], "nota": r.get("notes") or None, "linha": r["model"]}
        # prefer the row whose name shares a word with the version (e.g. "Ranger 3.0 V6" for a V6)
        if best is None or any(w in car["version"] for w in r["model"].replace("(", " ").replace(")", " ").split()[1:]):
            best = info
    return best


def vd_range(car, buyer):
    """Discount ranges the press reported for this model (or brand) and buyer type."""
    out = []
    for r in _rows("vd_discount_ranges.csv"):
        if r["brand"].lower() != car["brand"].lower():
            continue
        if r["model"] and not car["model"].lower() in r["model"].lower():
            continue
        if r["buyer_type"] not in (buyer, "any", "cnpj" if buyer == "mei" else buyer):
            continue
        lo, hi = _num(r["min_pct"]), _num(r["max_pct"])
        if hi:
            out.append({"modelo": r["model"] or None, "min": lo, "max": hi, "fonte": r["source_url"], "data": r["source_date"]})
    out.sort(key=lambda x: (x["modelo"] is None, x["data"]), reverse=False)
    return out[:2] or None


@lru_cache(maxsize=1)
def _twins():
    return {(r["brand"].lower(), r["model"].lower()): r for r in _rows("safety_twins.csv")}


def safety_twin(car):
    r = _twins().get((car["brand"].lower(), car["model"].lower())) or next(
        (v for (b, m), v in _twins().items() if b == car["brand"].lower() and _match(car["model"], m)), None)
    if not r:
        return None
    return {"gemeo": r["twin_tested"], "programa": r["program"], "estrelas": int(_num(r["stars"]) or 0), "ano": r["year"],
            "nota": r["applies_note"], "fonte": r["source_url"]}


def resale(car):
    """Measured value retention of this model from press studies (FIPE or ad prices), longest period first."""
    rows = [r for r in _rows("resale_measured.csv") if r["brand"].lower() == car["brand"].lower()
            and _match(car["model"], r["model"].split(" (")[0])]
    rows = [r for r in rows if _num(r["retention_pct"])]
    if not rows:
        return None
    r = max(rows, key=lambda r: (bool(_num(r["new_price"])), _num(r["months"]) or 0))
    return {"retencao_pct": _num(r["retention_pct"]), "meses": int(_num(r["months"]) or 0) or None, "ano_modelo": r["model_year"] or None,
            "sobre_novo": bool(_num(r["new_price"])),
            "fonte": r["source_url"], "data": r["source_date"], "nota": r.get("notes")}


@lru_cache(maxsize=1)
def _payload():
    return _rows("payload.csv")


def payload(car):
    if car["body"] not in ("picape", "picapem"):
        return None
    cands = [r for r in _payload() if r["brand"].lower() == car["brand"].lower() and r["model"].lower() == car["model"].lower()]
    if not cands:
        return None
    diesel = car["fuel"] == "diesel"
    # never borrow the payload of another engine: a diesel 4x4 and a flex 4x2 carry very different loads
    cands = [r for r in cands if ("diesel" in r["version"].lower() or "2.8" in r["version"] or "3.0" in r["version"] or "2.3" in r["version"]
                                  or car["body"] == "picapem") == diesel]
    if not cands:
        return None
    words = set(car["version"].lower().replace("-", " ").split())
    r = max(cands, key=lambda r: len(words & set(r["version"].lower().split())))
    return {"kg": int(_num(r["payload_kg"])), "fonte": r["source_url"]}
