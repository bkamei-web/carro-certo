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


_CACHE = {"at": 0.0, "prices": {}}
CACHE_SECONDS = 300


def _official_prices() -> dict:
    """Lowest approved, unexpired official promotional price per catalog version, cached for a few minutes
    (the ranking prices every version on each simulation)."""
    import time
    if time.time() - _CACHE["at"] < CACHE_SECONDS:
        return _CACHE["prices"]
    prices = {}
    try:
        from ..offers import store as offers
        for o in offers.live_offers(offer_type="preco_promocional"):
            if not o.get("offer_price"):
                continue
            for cid in o.get("model_ids") or []:
                if cid not in prices or o["offer_price"] < prices[cid]["preco"]:
                    prices[cid] = {"preco": o["offer_price"], "valido_ate": o.get("valid_until"), "fonte": o.get("source_url")}
    except Exception:
        prices = {}
    _CACHE.update(at=time.time(), prices=prices)
    return prices


def clear_cache():
    _CACHE["at"] = 0.0


def official_price(car: dict):
    return _official_prices().get(car["id"])


def national_price(car: dict) -> dict:
    """The price Carro Certo sells at: the automaker's official national offer for the version when one is live and
    below the list price, otherwise the list price. No haggling: the partner dealer only accepts it."""
    o = official_price(car)
    if o and o["preco"] < car["price"]:
        return {"preco": o["preco"], "origem": "oferta_oficial", "valido_ate": o.get("valido_ate"), "fonte": o.get("fonte")}
    est = (car.get("price_source") or "estimate") == "estimate"
    return {"preco": car["price"], "origem": "estimativa" if est else "tabela", "valido_ate": None, "fonte": car.get("price_source")}


def options(car: dict) -> dict:
    out = []
    for s in stores():
        if s["brand"].lower() != car["brand"].lower():
            continue
        url = (s.get("modelos") or {}).get(car["model"], s["url"])
        out.append({"canal": s["nome"], "tipo": s["tipo"], "rotulo": LABEL.get(s["tipo"], s["tipo"]), "url": url,
                    "como": s.get("como"), "fonte": s.get("fonte")})
    out.sort(key=lambda o: ORDER.get(o["tipo"], 9))
    return {"opcoes": out, "preco_oficial": official_price(car), "preco_nacional": national_price(car),
            "aviso": None if out else "Esta marca ainda não tem canal oficial de compra online confirmado; use as propostas das concessionárias."}
