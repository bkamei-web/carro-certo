"""Live financing conditions.

1. Banco Central (public, no key):
   - weekly average rate per institution, "Aquisição de veículos - Prefixado", pessoa física (Olinda OData API)
   - SGS 20749: monthly market average for vehicle loans, PF (% a.a.)
   - SGS 432: Selic target (% a.a.)
   Cached in SQLite for 24 h; if the API is down the last good snapshot is used, then config defaults.
2. Automaker campaigns ("taxa zero" etc.): there is no structured public source, so they are curated in
   data/promotions.csv with a validity date and a source link, and expire automatically.

Averages are what each bank actually charged across all contracts that week (new and used cars, all profiles).
A given buyer's rate depends on credit score, down payment and term.
"""
from __future__ import annotations
import csv
import json
import os
import threading
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from . import db
from .config import DATA_DIR, DEFAULT_FINANCE

OLINDA = "https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/TaxasJurosDiariaPorInicioPeriodo"
SGS = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{}/dados/ultimos/{}?formato=json"
TTL = timedelta(hours=24)
SQL = "CREATE TABLE IF NOT EXISTS market_rates (key TEXT PRIMARY KEY, value TEXT NOT NULL, fetched_at TEXT NOT NULL)"

# Captive (automaker) banks as named by the Banco Central -> brands they finance
CAPTIVE = [("BCO GM", "Banco GM", ["Chevrolet"]), ("HYUNDAI CAPITAL", "Banco Hyundai", ["Hyundai"]),
           ("RCI", "Banco Renault (RCI)", ["Renault", "Nissan"]),
           ("STELLANTIS", "Banco Stellantis", ["Fiat", "Jeep", "Peugeot", "Citroën", "Ram"]),
           ("BCO VOLKSWAGEN", "Banco Volkswagen", ["Volkswagen"]), ("TOYOTA", "Banco Toyota", ["Toyota"]),
           ("BCO HONDA", "Banco Honda", ["Honda"]), ("MERCEDES-BENZ", "Banco Mercedes-Benz", ["Mercedes-Benz"]),
           ("BMW", "BMW Financeira", ["BMW"])]
RETAIL = {"CAIXA ECONOMICA FEDERAL": "Caixa", "BCO DO BRASIL S.A.": "Banco do Brasil", "BCO BRADESCO S.A.": "Bradesco",
          "BCO BRADESCO FINANC. S.A.": "Bradesco Financiamentos", "ITAÚ UNIBANCO HOLDING S.A.": "Itaú",
          "SANTANDER SCFI S.A.": "Santander", "BCO C6 S.A.": "C6", "BANCO INTER": "Inter", "BCO VOTORANTIM S.A.": "BV",
          "BANCO PAN": "Pan", "SAFRA SCFI S.A.": "Safra", "BCO DO ESTADO DO RS S.A.": "Banrisul", "PORTOSEG S.A. CFI": "Porto Bank",
          "BRB - CFI S/A": "BRB", "BCO DA AMAZONIA S.A.": "Banco da Amazônia", "BCO BANESTES S.A.": "Banestes",
          "BCO DO EST. DO PA S.A.": "Banpará"}
NOT_CARS = ("PACCAR", "TRATON", "SCANIA", "VOLVO", "CNH INDUSTRIAL", "YAMAHA", "RODOBENS")  # trucks, farm, motorcycles

_lock = threading.Lock()


def _get_json(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.load(r)


def _monthly(annual_pct):
    return ((1 + annual_pct / 100) ** (1 / 12) - 1) * 100


def classify(name: str) -> dict:
    cap = next(((lab, b) for key, lab, b in CAPTIVE if key in name), None)
    brands = cap[1] if cap else []
    return {"label": cap[0] if cap else RETAIL.get(name, name.title()), "brands": brands,
            "kind": "montadora" if brands else "varejo" if name in RETAIL else "financeira"}


def fetch_bcb(timeout=20) -> dict:
    q = {"$format": "json", "$top": "200", "$orderby": "InicioPeriodo desc,Posicao asc",
         "$filter": "Segmento eq 'PESSOA FÍSICA' and Modalidade eq 'Aquisição de veículos - Prefixado'"}
    rows = _get_json(OLINDA + "?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote), timeout)["value"]
    if not rows:
        raise ValueError("BCB returned no rows")
    week = rows[0]["InicioPeriodo"]
    banks = []
    for r in rows:
        name = r["InstituicaoFinanceira"]
        if r["InicioPeriodo"] != week or r["TaxaJurosAoMes"] <= 0 or any(x in name for x in NOT_CARS):
            continue
        banks.append({"bank": name, **classify(name), "month_pct": r["TaxaJurosAoMes"], "year_pct": r["TaxaJurosAoAno"]})
    avg = _get_json(SGS.format(20749, 1), timeout)[-1]
    today = date.today()
    selic = [s for s in _get_json(SGS.format(432, 10), timeout)
             if datetime.strptime(s["data"], "%d/%m/%Y").date() <= today] or _get_json(SGS.format(432, 1), timeout)
    selic_v = float(selic[-1]["valor"])
    return {"week": [week, rows[0]["FimPeriodo"]], "banks": banks,
            "market_avg": {"ref": avg["data"][3:], "year_pct": float(avg["valor"]), "month_pct": round(_monthly(float(avg["valor"])), 2)},
            "selic_pct": selic_v, "cdi_est_pct": round(selic_v - 0.10, 2), "source": "Banco Central do Brasil"}


def _stored():
    with db.session() as con:
        con.execute(SQL)
        row = con.execute("SELECT value, fetched_at FROM market_rates WHERE key='bcb'").fetchone()
    return (json.loads(row["value"]), datetime.fromisoformat(row["fetched_at"])) if row else (None, None)


def refresh(timeout=20) -> dict:
    snap = fetch_bcb(timeout)
    with db.session() as con:
        con.execute(SQL)
        con.execute("INSERT INTO market_rates (key, value, fetched_at) VALUES ('bcb', ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value=excluded.value, fetched_at=excluded.fetched_at",
                    (json.dumps(snap, ensure_ascii=False), datetime.now().isoformat(timespec="seconds")))
    return snap


def fallback() -> dict:
    return {"week": None, "banks": [], "source": "taxa média de referência do mercado (a sua sai na análise de crédito)",
            "market_avg": {"ref": None, "year_pct": round(((1 + DEFAULT_FINANCE["cdc_rate"] / 100) ** 12 - 1) * 100, 2),
                           "month_pct": DEFAULT_FINANCE["cdc_rate"]},
            "selic_pct": None, "cdi_est_pct": DEFAULT_FINANCE["cdi"]}


def snapshot() -> dict:
    """Latest stored snapshot; refreshed when older than 24 h (unless CARROCERTO_OFFLINE=1)."""
    snap, at = _stored()
    if os.environ.get("CARROCERTO_OFFLINE") != "1" and (snap is None or datetime.now() - at > TTL):
        if _lock.acquire(blocking=False):
            try:
                snap = refresh(timeout=8)
                at = datetime.now()
            except Exception:
                pass
            finally:
                _lock.release()
        elif snap is None and _lock.acquire(timeout=12):  # another request is fetching: wait for it instead of falling back
            _lock.release()
            snap, at = _stored()
    if snap is None:
        return fallback()
    snap["banks"] = [{**b, **classify(b["bank"])} for b in snap["banks"]]  # labels/brand map may change after storage
    return {**snap, "fetched_at": at.isoformat(timespec="minutes")}


def captive_label(brand: str):
    """The automaker's own bank, known even when today's rates could not be read."""
    return next((label for _, label, brands in CAPTIVE if brand in brands), None)


def captive_for(brand: str, snap: dict | None = None):
    snap = snap or snapshot()
    return next((b for b in snap["banks"] if brand in b["brands"]), None)


def best_retail(snap: dict | None = None, n=5):
    snap = snap or snapshot()
    return sorted([b for b in snap["banks"] if b["kind"] == "varejo"], key=lambda b: b["month_pct"])[:n]


# ---------------- curated automaker campaigns ----------------
def promotions(today: date | None = None) -> list[dict]:
    today = today or date.today()
    path = DATA_DIR / "promotions.csv"
    if not path.exists():
        return []
    out = []
    with open(path, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if date.fromisoformat(r["valid_until"]) < today:
                continue
            out.append({"brand": r["brand"], "model": r["model"], "title": r["title"], "rate_month_pct": float(r["rate_month_pct"]),
                        "down_min_pct": float(r["down_min_pct"]), "term_max": int(r["term_max"]), "valid_until": r["valid_until"],
                        "on_list_price": r["on_list_price"] == "1", "source_url": r["source_url"], "notes": r["notes"], "origin": "manual"})
    from .offers.store import live_offers  # approved results of the weekly crawl of official sites
    for o in live_offers(offer_type="taxa_financiamento", today=today):
        out.append({"brand": o["brand"], "model": o["model"] or "", "model_ids": o["model_ids"],
                    "title": f"{o['brand']}{' ' + o['model'] if o['model'] else ''}: taxa de {o['rate_month_pct']:g}% a.m.".replace(".", ","),
                    "rate_month_pct": o["rate_month_pct"], "down_min_pct": o["down_min_pct"] if o["down_min_pct"] is not None else 0,
                    "term_max": o["term_max"], "valid_until": o["valid_until"] or "", "on_list_price": True, "source_url": o["source_url"],
                    "notes": (o["conditions"] or "") + ("" if o["down_min_pct"] is not None else " Entrada mínima não informada pela montadora."),
                    "origin": "site oficial" if o["via"] == "site" else "busca na web, revisada"})
    return out


def promotion_for(car: dict, today: date | None = None):
    """Most specific active campaign: model-level beats brand-wide; among equals, the lowest rate."""
    def applies(p):
        if p["brand"] != car["brand"]:
            return False
        if p.get("model_ids"):
            return car["id"] in p["model_ids"]
        return not p["model"] or p["model"].lower() in car["model"].lower()
    ps = [p for p in promotions(today) if applies(p)]
    return sorted(ps, key=lambda p: (not p["model"], p["rate_month_pct"]))[0] if ps else None


# ---------------- effective assumptions for a simulation ----------------
def base_rate(st: dict) -> float:
    """The bank rate the plan uses when the buyer set none, before any brand campaign: the same for every car, so the
    installment on a car's card is the one the plan shows."""
    if st["f"].get("taxa") is not None:
        return st["f"]["taxa"]
    pre = st.get("pre_best")
    if pre and pre.get("valid_until", "") >= date.today().isoformat():
        return pre["rate_month_pct"]
    from .offers.store import retail_0km_reference
    ref0 = retail_0km_reference()
    return ref0["month_pct"] if ref0 else snapshot()["market_avg"]["month_pct"]


def apply_effective(st: dict, car: dict) -> dict:
    """Fill the finance assumptions the buyer did not set with live data. Mutates st['f']; returns what was used."""
    f, snap = st["f"], snapshot()
    used = {}
    from .offers.store import retail_0km_reference
    ref0 = retail_0km_reference()
    pre = st.get("pre_best")
    if f.get("taxa") is None and pre and pre.get("valid_until", "") >= date.today().isoformat():
        f["taxa"] = pre["rate_month_pct"]
        used["taxa"] = f"pré-análise do {pre['bank']} para este cliente (válida até {pre['valid_until']})"
    elif f.get("taxa") is None and ref0:
        f["taxa"] = ref0["month_pct"]
        used["taxa"] = f"taxa de exemplo para 0 km publicada por {len(ref0['banks'])} bancos de varejo (mediana)"
    elif f.get("taxa") is None:
        f["taxa"] = snap["market_avg"]["month_pct"]
        used["taxa"] = (f"média do mercado ({'Banco Central, ' + snap['market_avg']['ref'] if snap['market_avg']['ref'] else 'referência recente'}); inclui financiamentos de usados, "
                        "que costumam ter taxa maior, então tende a superestimar a taxa de um 0 km")
    else:
        used["taxa"] = "informada"
    if f.get("cdi") is None:
        f["cdi"] = snap["cdi_est_pct"]
        used["cdi"] = f"Selic {snap['selic_pct']}% − 0,10" if snap["selic_pct"] else "CDI de referência"
    else:
        used["cdi"] = "informado"
    promo = promotion_for(car)
    cap = captive_for(car["brand"], snap)
    if f.get("promo") is not None:
        f["promoEnt"] = 50 if f.get("promoEnt") is None else f["promoEnt"]
        f["promoPrazo"] = f.get("promoPrazo") or 36
        f["_promo"] = {"name": "Condição da montadora (informada)", "on_list_price": True, "source": "informada pelo cliente"}
    elif promo:
        f["promo"], f["promoEnt"], f["promoPrazo"] = promo["rate_month_pct"], promo["down_min_pct"], promo["term_max"] or int(f.get("prazo") or 48)
        f["_promo"] = {"name": promo["title"], "on_list_price": promo["on_list_price"], "valid_until": promo["valid_until"],
                       "source": promo["source_url"], "notes": promo["notes"]}
    elif cap:
        f["promo"], f["promoEnt"], f["promoPrazo"] = cap["month_pct"], 0, int(f.get("prazo") or 48)
        f["_promo"] = {"name": f"{cap['label']} (banco da montadora, taxa média)", "on_list_price": False,
                       "source": f"Banco Central, semana de {snap['week'][0]}" if snap["week"] else "Banco Central"}
    else:
        f["_promo"] = None
    # the brand's own bank is offered too when a campaign (or the buyer's own terms) took the promo slot
    f["_captive"] = ({"name": f"{cap['label']} (banco da montadora, taxa média)", "rate": cap["month_pct"],
                      "source": f"Banco Central, semana de {snap['week'][0]}" if snap["week"] else "Banco Central"}
                     if cap and f["_promo"] and "banco da montadora" not in f["_promo"]["name"] else None)
    used["montadora"] = f["_promo"]["name"] if f["_promo"] else "sem banco próprio nem campanha ativa"
    return {"used": used, "market_avg": snap["market_avg"], "selic_pct": snap["selic_pct"], "cdi_pct": f["cdi"],
            "week": snap["week"], "source": snap["source"], "fetched_at": snap.get("fetched_at"),
            "captive": cap, "captive_label": captive_label(car["brand"]), "campaign": promo, "best_retail": best_retail(snap), "retail_0km": ref0}
