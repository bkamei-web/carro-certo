"""Buying without haggling: official online channels of each brand (data/online_stores.json) plus the official
promotional price for the version, when an approved offer exists. No checkout of our own: the purchase happens on
the automaker's or its official store's channel."""
from __future__ import annotations
import json
from ..config import DATA_DIR

ORDER = {"compra_online": 0, "pedido_online": 1, "reserva_marketplace": 2}
LABEL = {"compra_online": "Compra 100% online", "pedido_online": "Pedido online", "reserva_marketplace": "Reserva online"}


def stores() -> list[dict]:
    p = DATA_DIR / "online_stores.json"
    return json.loads(p.read_text(encoding="utf-8")).get("stores", []) if p.exists() else []


def official_price(car: dict):
    try:
        from ..offers import store as offers
        best = None
        for o in offers.live_offers(brand=car["brand"], offer_type="preco_promocional"):
            if car["id"] in (o.get("model_ids") or []) and o.get("offer_price"):
                if best is None or o["offer_price"] < best["offer_price"]:
                    best = o
        return {"preco": best["offer_price"], "valido_ate": best.get("valid_until"), "fonte": best.get("source_url")} if best else None
    except Exception:
        return None


def options(car: dict) -> dict:
    out = []
    for s in stores():
        if s["brand"].lower() != car["brand"].lower():
            continue
        url = (s.get("modelos") or {}).get(car["model"], s["url"])
        out.append({"canal": s["nome"], "tipo": s["tipo"], "rotulo": LABEL.get(s["tipo"], s["tipo"]), "url": url,
                    "como": s.get("como"), "fonte": s.get("fonte")})
    out.sort(key=lambda o: ORDER.get(o["tipo"], 9))
    return {"opcoes": out, "preco_oficial": official_price(car),
            "aviso": None if out else "Esta marca ainda não tem canal oficial de compra online confirmado; use as propostas das concessionárias."}
