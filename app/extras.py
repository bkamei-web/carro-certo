"""Researched reference data shown to the buyer, each row with its source: maker warranty, fixed-price revisions, typical
direct-sale discounts, crash tests of twin platforms, measured resale and pickup payload."""
from __future__ import annotations

import csv
import math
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
               ("JAC", "Hunter"): 8, ("Fiat", "Strada"): 5,
               # GM extended to 5 years only Onix, Onix Plus and Tracker; Spin, Montana and Equinox were 3 years (NSC, abr/2025)
               ("Chevrolet", "Spin"): 3, ("Chevrolet", "Montana"): 3, ("Chevrolet", "Equinox"): 3}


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
            "bateria_anos": 8 if car["fuel"] in ("hev", "phev", "ev") else None,
            "bateria_km": int(_num(r.get("km_battery"))) if car["fuel"] in ("hev", "phev", "ev") and _num(r.get("km_battery")) else None,  # product decision: 8 years for every brand
            "observacao": r.get("conditions") or None, "fonte": r["source_url"], "data": r["source_date"],
            **_commercial(r.get("conditions") or "")}


def _commercial(txt):
    """Commercial-use terms written in the maker's conditions ("uso comercial 5 anos/100.000 km", "100.000 km comercial")."""
    import re
    t = txt.lower()
    m = re.search(r"comercial[^.;]{0,20}?(\d+)\s*(anos?|meses)\s*/\s*([\d.]+)\s*km", t)
    if m:
        anos = int(m.group(1)) / (12 if m.group(2) == "meses" else 1)
        return {"comercial_anos": anos, "comercial_km": int(m.group(3).replace(".", ""))}
    m = re.search(r"(\d+)\s*(anos?|meses)\s*/\s*([\d.]+)\s*km\s*comercial", t)
    if m:
        anos = int(m.group(1)) / (12 if m.group(2) == "meses" else 1)
        return {"comercial_anos": anos, "comercial_km": int(m.group(3).replace(".", ""))}
    return {}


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


def _vd_rows(car, buyer, strict_buyer=True):
    """Published direct-sale rows for this model, most specific first.
    strict_buyer=True keeps only rows for this buyer type (or 'any', or 'cnpj' for MEI) — the set vd_documented
    prices from. strict_buyer=False keeps every buyer type — the set vd_reference draws from."""
    import re
    out = []
    ver = set(re.split(r"[\s/()-]+", car.get("version", "").lower()))
    for r in _rows("vd_discount_ranges.csv"):
        if r["brand"].lower() != car["brand"].lower():
            continue
        if r["model"] and not car["model"].lower() in r["model"].lower():
            continue
        if strict_buyer and r["buyer_type"] not in (buyer, "any", "cnpj" if buyer == "mei" else buyer):
            continue
        lo, hi = _num(r["min_pct"]), _num(r["max_pct"])
        if not hi:
            continue
        rest = set(re.split(r"[\s/()-]+", r["model"].lower())) - set(car["model"].lower().split()) - {""} if r["model"] else set()
        trim = rest - {"4x4", "4x2", "diesel", "flex", "at", "mt", "cabine", "dupla", "simples", "plus", "turbo"}
        outra = bool(trim) and not (trim & ver)  # "Hilux (Chassi/CS/Power Pack)" for a Hilux SRV; "Ranger XL 4x4" for a Ranger XLT
        out.append({"modelo": r["model"] or None, "min": lo, "max": hi, "fonte": r["source_url"], "data": r["source_date"],
                    "tipo": r["buyer_type"], "exato": r["buyer_type"] == buyer, "outra_versao": outra})
    # one line: same model before brand-wide, same version before another version, this buyer type before the generic one, newest
    out.sort(key=lambda x: (x["modelo"] is not None, not x["outra_versao"], x["exato"], x["data"]), reverse=True)
    return out


def vd_range(car, buyer):
    """Discount ranges the press reported for this model (or brand) and buyer type: the most specific one first."""
    out = _vd_rows(car, buyer, strict_buyer=True)
    return out[:1] or None


_BUYER_LABEL = {"cnpj": "CNPJ", "mei": "MEI", "produtor": "produtor rural", "any": "empresas"}


def vd_reference(car, buyer):
    """The nearest PUBLISHED direct-sale range to show as a reference when this version + buyer has no documented range
    (round 17, item 6) — never a price, only information on the card. The same version for another buyer type wins
    over a neighbor version for this buyer type: the SRV's own published CNPJ figure (9,6%) is a better reference for
    a rural producer than the SR's producer figure (22,6%), because the versions genuinely differ (CNPJ: SR 23,5%,
    SRV 9,6%). A brand-wide row is not a reference (it names no version). None when nothing published is close
    (Compass, Song Plus) and None when the version + buyer already has its own documented range."""
    rows = _vd_rows(car, buyer, strict_buyer=False)
    strict = _vd_rows(car, buyer, strict_buyer=True)
    if strict and strict[0]["modelo"] and not strict[0]["outra_versao"]:
        return None  # a documented range exists: vd_documented prices from it, no reference needed
    ref = next((r for r in rows if r["modelo"]), None)
    if not ref:
        return None  # only a brand-wide row: it names no version, so it is not a reference for this car
    fmt = lambda x: f"{x:g}".replace(".", ",")
    pct = f"{fmt(ref['max'])}%" if ref["min"] in (None, ref["max"]) else f"{fmt(ref['min'])}% a {fmt(ref['max'])}%"
    data = (ref["data"] or "")[:7].replace("-", "/")
    if not ref["outra_versao"]:
        rotulo = (f"Referência: a mesma versão tem {pct} publicado para {_BUYER_LABEL.get(ref['tipo'], ref['tipo'])}"
                  + (f" ({data})" if data else "")
                  + f" — sem faixa publicada para {_BUYER_LABEL.get(buyer, buyer)}.")
    else:
        rotulo = (f"Referência: a versão {ref['modelo']} tem {pct} publicado para {_BUYER_LABEL.get(buyer, buyer)}"
                  + (f" ({data})" if data else "")
                  + " — sem faixa publicada para esta versão.")
    return {**ref, "rotulo": rotulo}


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
    ver = set(car.get("version", "").lower().split())
    extra = lambda r: set(r["model"].split(" (")[0].lower().split()) - set(car["model"].lower().split())  # noqa: E731
    same = lambda r: not extra(r) or extra(r) <= ver  # noqa: E731  study of this version (or of the model as a whole)
    if any(same(r) for r in rows):
        rows = [r for r in rows if same(r)]
    r = max(rows, key=lambda r: (bool(_num(r["new_price"])), _num(r["months"]) or 0))
    return {"retencao_pct": _num(r["retention_pct"]), "meses": int(_num(r["months"]) or 0) or None, "ano_modelo": r["model_year"] or None,
            "sobre_novo": bool(_num(r["new_price"])),
            "fonte": r["source_url"], "data": r["source_date"], "nota": r.get("notes")}


def equipment(car_id):
    """Standard equipment the press listed for this exact version (data/equipment.csv); None when not researched."""
    for r in _rows("equipment.csv"):
        if r["id"] == car_id:
            b = lambda k: None if r[k] == "" else r[k] == "1"  # noqa: E731
            return {"airbags": int(r["airbags"]) if r["airbags"] else None, "aeb": b("aeb"), "acc": b("acc"), "ponto_cego": b("blind_spot"),
                    "ar": r["ac"] or None, "sem_fio": b("wireless"), "rodas": r["wheels"] or None,
                    "outros": [x for x in r["extras"].split("|") if x], "fonte": r["source_url"], "data": r["source_date"]}
    return None


def equipment_diff(a, b):
    """What version b has that version a lacks, in plain words."""
    if not a or not b:
        return []
    out = []
    for k, t in (("aeb", "frenagem automática de emergência"), ("acc", "piloto automático adaptativo"), ("ponto_cego", "alerta de ponto cego"),
                 ("sem_fio", "espelhamento do celular sem fio")):
        if b[k] and a[k] is False:
            out.append(t)
    if a["airbags"] and b["airbags"] and b["airbags"] > a["airbags"]:
        out.append(f"{b['airbags']} airbags (contra {a['airbags']})")
    if a["ar"] == "manual" and b["ar"] == "digital":
        out.append("ar-condicionado digital")
    if a["rodas"] and b["rodas"] and "aço" in a["rodas"] and "liga" in b["rodas"]:
        out.append(f"rodas de {b['rodas']} (contra {a['rodas']})")
    have = {x.strip().lower() for x in (a.get("outros") or [])}
    return out + [x for x in (b.get("outros") or []) if x.strip().lower() not in have]


def brand_resale(car):
    """Without a study of this model, what the press measured for other models of the brand (annualised value change)."""
    out = []
    for r in _rows("resale_measured.csv"):
        if r["brand"].lower() != car["brand"].lower():
            continue
        ret, m = _num(r["retention_pct"]), _num(r["months"])
        if not ret or not m or m < 12:  # short windows annualise into noise
            continue
        out.append({"modelo": r["model"], "anual": (1 - (ret / 100) ** (12 / m)) * 100, "fonte": r["source_url"], "data": r["source_date"]})
    if not out:
        return None
    lo, hi = min(o["anual"] for o in out), max(o["anual"] for o in out)
    pontas = [min(out, key=lambda o: o["anual"])["modelo"], max(out, key=lambda o: o["anual"])["modelo"]]
    return {"marca": True, "faixa_anual": [lo, hi], "pontas": pontas, "modelos": sorted({o["modelo"] for o in out})[:5], "fonte": out[0]["fonte"],
            "data": out[0]["data"]}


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


BIG_NETWORK = {"Fiat", "Volkswagen", "Chevrolet", "Renault"}
MID_NETWORK = {"Hyundai", "Toyota", "Honda", "Jeep", "Nissan", "Ford", "Peugeot", "Citroën"}


def _plain(s):
    import unicodedata
    return "".join(ch for ch in unicodedata.normalize("NFD", (s or "").lower().strip()) if unicodedata.category(ch) != "Mn")


def network(brand, uf=None, cidade=None, places=False):
    """Dealer network of a brand: national size (press or manufacturer figure, dated) and, when a list by state
    exists, how many dealers the buyer's state has and whether the buyer's city is on the list.
    places=True (round 20, item 3) lets the nearest-dealer block fall back to
    Google Places for a brand whose store base is incomplete — the caller
    passes it only for brands in the buyer's result set, never for all."""
    row = next((r for r in _rows("dealer_network.csv") if r["brand"].lower() == brand.lower()), None)
    pts = int(_num(row["points"])) if row and _num(row["points"]) else None
    if pts is not None:
        nivel = "ampla" if pts >= 400 else "media" if pts >= 200 else "menor"
    else:
        nivel = "ampla" if brand in BIG_NETWORK else "media" if brand in MID_NETWORK else "menor"
    mp = nearest_dealer(brand, uf, cidade)
    if places and mp["sem_dados"] and mp["motivo"] in ("base incompleta", "sem base de lojas"):
        g = nearest_dealer_google(brand, uf, cidade)
        if not g["sem_dados"]:
            mp = g
    out = {"marca": brand, "nivel": nivel, "pontos": pts, "estados": int(_num(row["states"])) if row and _num(row["states"]) else None,
           "data": (row or {}).get("date") or None, "fonte": (row or {}).get("source_url") or None,
           "nota": (row or {}).get("note") or None, "uf": None,
           "mais_proxima": mp}
    rows_uf = [r for r in _rows("dealer_network_uf.csv") if r["brand"].lower() == brand.lower()]
    if rows_uf and uf:
        r = next((x for x in rows_uf if x["uf"] == uf.upper()), None)
        cities = [c.strip() for c in (r["cities"] if r else "").split(";") if c.strip()]
        out["uf"] = {"uf": uf.upper(), "pontos": int(_num(r["points"])) if r else 0, "cidades": cities,
                     "na_cidade": (_plain(cidade) in {_plain(c) for c in cities}) if cidade else None,
                     "data": rows_uf[0]["date"], "fonte": rows_uf[0]["source_url"]}
    # Round 20, item 4 — reconcile the per-UF display with the store base
    # (data/dealer_stores.csv), the base the nearest-dealership rule reads.
    # The legacy list above is a patchwork of dated brand releases: for a
    # brand with no row for the buyer's UF it read "0 pontos" — Camila's
    # card said "Fiat 0 pontos em MG" while the base has 55 Fiat stores in
    # MG. Two sources telling different stories on the same card. For
    # brands whose base is COMPLETE (completa=sim) the per-UF count is now
    # derived from the base itself — which also supersedes, with the
    # locator data, the older release counts (Fiat AM 3->4, Citroën PE
    # 2->5, VW PE 6->16, Renault PE 12->11). For incomplete brands the
    # legacy count stands (BYD's rows ARE the verified locator count and
    # its base is partial) — except a legacy ZERO with stores present in
    # the base: the false zero is suppressed (no uf block at all) instead
    # of reading as "no store in the state".
    if uf:
        cov = _dealer_coverage().get(_plain(brand))
        stores_uf = [r for r in _dealer_stores()
                     if _plain(r["brand"]) == _plain(brand) and r["tipo"] == "vendas"
                     and r["uf"] == uf.upper()]
        if cov and cov["completa"] == "sim":
            cities = sorted({r["cidade"] for r in stores_uf})
            out["uf"] = {"uf": uf.upper(), "pontos": len(stores_uf), "cidades": cities,
                         "na_cidade": (_plain(cidade) in {_plain(c) for c in cities}) if cidade else None,
                         "data": cov.get("data"), "fonte": cov.get("fonte"), "origem": "lojas"}
        elif stores_uf and out.get("uf") and not out["uf"]["pontos"]:
            out["uf"] = None
    return out


def network_all(brands, uf=None, cidade=None, places_brands=()):
    return {b: network(b, uf, cidade, places=b in places_brands) for b in brands}


# ---------------- nearest dealership (regra-rede-mais-proxima) ----------------

def _km(a, b):
    """Haversine distance in km between two {"latitude", "longitude"} points.
    Moved here from integrations/google_places.py (nearest-dealership rule):
    one implementation, shared by the Google section and the static store base."""
    la1, lo1, la2, lo2 = map(math.radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


@lru_cache(maxsize=1)
def _dealer_stores():
    return _rows("dealer_stores.csv")


@lru_cache(maxsize=1)
def _dealer_coverage():
    return {_plain(r["brand"]): r for r in _rows("dealer_stores_coverage.csv")}


@lru_cache(maxsize=1)
def _municipios_coord():
    out = {}
    for r in _rows("municipios_coord.csv"):
        lat, lng = _num(r["lat"]), _num(r["lng"])
        if lat is not None and lng is not None:
            out[(r["uf"].upper(), _plain(r["cidade"]))] = {"latitude": lat, "longitude": lng}
    return out


def dealer_distance_factor(km):
    """Score multiplier for the distance to the nearest dealership
    (regra-rede-mais-proxima §2): up to 50 km no cut; over 50 to 100 km .95;
    over 100 to 200 km .90; over 200 km .85. The band limits are inclusive at
    the top: exactly 100 km is .95, exactly 200 km is .90."""
    if km is None or km <= 50:
        return 1.0
    if km <= 100:
        return .95
    if km <= 200:
        return .90
    return .85


def nearest_dealer(brand, uf=None, cidade=None):
    """The brand's nearest SALES store to the buyer's municipality, from the static
    store base (data/dealer_stores.csv), distance in a straight line from the
    municipality seat (data/municipios_coord.csv). Returns sem_dados with a
    motivo whenever the distance cannot be stated honestly — no buyer city, no
    store base for the brand, or an INCOMPLETE base: a partial base lies about
    which store is nearest, so the distance (and the demerit) only exists for
    brands marked completa=sim in data/dealer_stores_coverage.csv."""
    out = {"loja": None, "cidade": None, "uf": None, "distancia_km": None,
           "fonte": None, "data": None, "sem_dados": True, "motivo": None}
    if not cidade or not uf:
        out["motivo"] = "sem cidade informada"
        return out
    stores = [r for r in _dealer_stores() if _plain(r["brand"]) == _plain(brand) and r["tipo"] == "vendas"]
    if not stores:
        out["motivo"] = "sem base de lojas"
        return out
    cov = _dealer_coverage().get(_plain(brand))
    if not cov or cov["completa"] != "sim":
        out["motivo"] = "base incompleta"
        return out
    origin = _municipios_coord().get((uf.upper(), _plain(cidade)))
    if origin is None:
        out["motivo"] = "sem cidade informada"
        return out
    best = None
    for r in stores:
        lat, lng = _num(r["lat"]), _num(r["lng"])
        if lat is None or lng is None:
            continue
        d = _km(origin, {"latitude": lat, "longitude": lng})
        key = (int(round(d)), r["loja"].lower())  # a tie on the rounded km goes to the first name alphabetically (§5)
        if best is None or key < best[0]:
            best = (key, r)
    if best is None:
        out["motivo"] = "sem base de lojas"
        return out
    (km, _nome), r = best
    return {"loja": r["loja"], "cidade": r["cidade"], "uf": r["uf"], "distancia_km": km,
            "fonte": r["fonte"], "data": r["data"], "sem_dados": False, "motivo": None}


def nearest_dealer_google(brand, uf=None, cidade=None):
    """Round 20, item 3 — Google Places fallback for brands whose store base
    is NOT complete (dealer_stores_coverage completa=nao: Chevrolet, with
    zero stores in the base, and the partial BYD/GWM/Caoa Chery/Kia/
    Mitsubishi bases). The stored path above honestly returns sem_dados
    for them — a partial base lies about which store is nearest — so no
    distance (and no demerit) ever existed for the largest network in the
    country. This path asks Google Places LIVE, at simulation time, through
    the app's existing dealers_near() (24h cache in places_cache), and
    measures the distance with the same haversine, from the same origin
    (the municipality seat), as the stored path. Nothing from Places is
    written to any file or base of our own (Google's terms) — the answer
    lives only in the response and in the integration's own cache.
    Returns the nearest_dealer shape with fonte "Google" and
    via_google=True; sem_dados whenever the brand's base IS complete (the
    stored path owns it), there is no buyer city, the API key is missing,
    Places fails, or no dealer of the brand is found — the caller then
    keeps the stored behaviour, never an invented dealer or distance."""
    out = {"loja": None, "cidade": None, "uf": None, "distancia_km": None,
           "fonte": None, "data": None, "sem_dados": True, "motivo": None,
           "via_google": True}
    if not cidade or not uf:
        out["motivo"] = "sem cidade informada"
        return out
    cov = _dealer_coverage().get(_plain(brand))
    if cov and cov["completa"] == "sim":
        out["motivo"] = "base completa"
        return out
    origin = _municipios_coord().get((uf.upper(), _plain(cidade)))
    if origin is None:
        out["motivo"] = "sem cidade informada"
        return out
    from .integrations import google_places
    res = google_places.dealers_near(brand, cidade, uf, n=3)
    if not res or not res.get("concessionarias"):
        out["motivo"] = "sem dados no Google"
        return out
    d = res["concessionarias"][0]
    loc = d.get("location")
    if not loc:
        out["motivo"] = "sem dados no Google"
        return out
    km = int(round(_km(origin, {"latitude": loc["latitude"], "longitude": loc["longitude"]})))
    # the dealer's city/UF ride in the formatted address ("..., Belo
    # Horizonte - MG, 30130-002, Brasil"); without them the card cannot
    # name where the store is, so an unparseable address is no answer.
    import re
    m = re.search(r",\s*([^,]+?)\s*-\s*([A-Z]{2})(?:,|\s*$)", d.get("endereco") or "")
    if not m:
        out["motivo"] = "sem dados no Google"
        return out
    return {"loja": d["nome"], "cidade": m.group(1).strip(), "uf": m.group(2),
            "distancia_km": km, "fonte": "Google", "data": None,
            "sem_dados": False, "motivo": None, "via_google": True}
