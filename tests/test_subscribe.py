"""Subscribing and keeping the money in fixed income, against buying."""
import copy
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient
from app import pricing, rates, subscribe
from app.main import app, DEFAULT_STATE
from app.offers import store


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _state(car, cdi=10.0):
    st = copy.deepcopy(DEFAULT_STATE)
    st["car"] = car["id"]
    rates.apply_effective(st, car)
    st["f"]["cdi"] = cdi
    return st


def _fiat():
    return next(c for c in pricing.catalog() if c["brand"] == "Fiat")


def test_cheap_fee_favours_subscribing_and_expensive_fee_favours_buying(client):
    car = _fiat()
    st = _state(car)
    cheap = pricing.buy_vs_subscribe(car, st, 0, 100)
    dear = pricing.buy_vs_subscribe(car, st, 0, car["price"] / 10)
    assert cheap["ganho_assinando"] > 0 > dear["ganho_assinando"]
    assert cheap["kept_balance"] > cheap["kept_today"] > 0


def test_without_interest_the_gain_is_just_the_difference_in_spending(client):
    car = _fiat()
    st = _state(car, cdi=0.0)
    k = pricing.buy_vs_subscribe(car, st, 0, 2000)
    m = 12 * k["years"]
    assert k["kept_balance"] == pytest.approx(k["kept_today"])
    assert k["ganho_assinando"] == pytest.approx((k["own_month"] - k["fee"]) * m, rel=1e-6)


def _sub_offer(model, price, **kw):
    base = {"brand": "Fiat", "model": model, "version": None, "offer_type": "assinatura", "rate_month_pct": None, "down_min_pct": None,
            "term_max": 36, "list_price": None, "offer_price": price, "bonus_value": None, "valid_from": None, "valid_until": None,
            "audience": None, "conditions": "1.000 km/mês, São Paulo", "evidence": f"a partir de R$ {price:,.0f}/mês".replace(",", "."),
            "evidence_in": "ambos", "confidence": "alta", "source_url": "https://www.fiatporassinatura.com.br/"}
    base.update(kw)
    return base


def test_subscription_fee_is_validated_as_a_monthly_price_and_needs_no_end_date(client):
    src = {"id": "fiat_assinatura", "kind": "subscription", "brands": ["Fiat"]}
    car = _fiat()
    o, status, reasons = store.validate_offer(_sub_offer(car["model"], 1866.9), src, f"{car['model']} a partir de R$ 1.866,90/mês")
    assert o and status == "auto_approved" and car["id"] in o["model_ids"], reasons
    assert store.validate_offer(_sub_offer(car["model"], 15), src, "R$ 15")[0] is None  # not a monthly fee


def test_official_fee_replaces_the_estimate_and_stale_fees_are_ignored(client):
    car = _fiat()
    src = {"id": "fiat_assinatura", "kind": "subscription", "brands": ["Fiat"]}
    text = f"{car['model']} R$ 1.999/mês e R$ 1.799/mês"
    items = [store.validate_offer(_sub_offer(car["model"], p), src, text) for p in (1999, 1799)]
    store.save_offers(src, items, via="site")
    fees = subscribe.official_fees(car)
    assert fees and fees[0]["mensalidade"] == 1799 and fees[0]["programa"] == "fiat_assinatura"
    out = subscribe.options(car, _state(car), 0, car["price"])
    assert out["oficial"] and out["franquia"]["mensalidade_base"] == 1799 and out["programa_do_preco"] == "Fiat por Assinatura"
    assert out["mensalidade"] >= 1799  # no allowance published: the smallest plan plus the extra km
    assert out["programas"][0]["id"] == "fiat_assinatura" and out["programas"][0]["url"].startswith("https://")
    assert subscribe.official_fees(car, today=date.today() + timedelta(days=subscribe.FRESH_DAYS + 1)) == []


def test_programs_have_https_links_and_the_investment_step_is_a_simulation_only():
    d = subscribe._data()
    for p in d["programs"]:
        assert p["url"].startswith("https://") and p["fonte"].startswith("https://") and p["tipo"] in ("montadora", "locadora")
    inv = d["investimento"]
    assert inv["parceiro"] is None and "não é recomendação" in inv["aviso"]


def test_simulation_returns_the_comparison(client):
    car = next(c for c in pricing.catalog() if c["brand"] == "Renault")
    r = client.post("/api/simulate", json={"car": car["id"]}).json()
    s = r["subscribe"]
    assert s["comparacao"]["years"] == DEFAULT_STATE["c"]["anos"] and isinstance(s["recomenda_assinar"], bool)
    assert any(p["nome"] == "Renault On Demand" for p in s["programas"])
    assert r["costs"]["subscription_monthly"] == s["mensalidade"]


def test_break_even_fee_and_customer_quote():
    import copy
    from app import pricing, rates, subscribe
    from app.main import DEFAULT_STATE, _merge, simulate
    car = next(c for c in pricing.catalog() if c["id"] == "tyt-ccross-xre")
    st = _merge(copy.deepcopy(DEFAULT_STATE), {"car": car["id"], "u": {"tem": False}, "p": {"cash": 2_000_000}})
    rates.apply_effective(st, car)
    L = pricing.subscribe_break_even(car, st, 0)
    assert .015 < L / car["price"] < .035
    assert abs(pricing.buy_vs_subscribe(car, st, 0, L)["ganho_assinando"]) < 1
    assert pricing.buy_vs_subscribe(car, st, 0, L - 100)["ganho_assinando"] > 0 > pricing.buy_vs_subscribe(car, st, 0, L + 100)["ganho_assinando"]
    r = simulate({"car": car["id"], "u": {"tem": False}, "p": {"cash": 2_000_000}, "c": {"assinatura": 5186}})
    s = r["subscribe"]
    assert s["origem"] == "cotacao" and s["mensalidade"] == 5186 and s["recomenda_assinar"] == (5186 < s["limite_mensal"])
    assert r["limite_assinatura"][car["id"]] == s["limite_mensal"] and len(r["limite_assinatura"]) >= 6


def test_company_purchase_direct_sale_and_lucro_real():
    from app.main import simulate
    base = {"car": "tyt-ccross-xre", "u": {"tem": False}, "p": {"cash": 2_000_000}}
    pf = simulate(base)
    assert pf["cnpj"] is None
    simples = simulate({**base, "p": {**base["p"], "comprador": "cnpj", "regime": "simples", "vd": 10}})
    assert simples["finance"]["P"] == pytest.approx(pf["finance"]["P"] * .9)
    assert simples["cnpj"]["impostos"] is None and simples["cnpj"]["desconto_valor"] == pytest.approx(pf["finance"]["P"] * .1)
    # in the ranking each car gets the one % (round 15, item 1): the typed % capped at its
    # own documented max, or the documented midpoint when blank — a model with no documented
    # range gets 0% (round 16, item 1), so a company sees what actually fits
    own_pf = {r["id"]: r["own_month"] for r in pf["recs"]}
    assert all(r["own_month"] <= own_pf[r["id"]] for r in simples["recs"])
    by_id = {r["id"]: r for r in simples["recs"]}
    assert by_id["fiat-strada-endurance"]["own_month"] < own_pf["fiat-strada-endurance"]  # 21,5% documented for CNPJ
    # Corolla Cross has a documented range since round 15, phase 3 (6–16%): the typed 10% is inside it, so it applies with no warning
    assert by_id["tyt-ccross-xrx-hev"]["own_month"] < own_pf["tyt-ccross-xrx-hev"]
    assert by_id["tyt-ccross-xrx-hev"]["vd"]["documentado_min"] == 6.0
    assert by_id["tyt-ccross-xrx-hev"]["vd"]["documentado_max"] == 16.0
    assert by_id["tyt-ccross-xrx-hev"]["vd"]["aviso"] is None
    # the Compass still has no documented range: the typed 10% is NOT applied (round 16,
    # item 1), so it costs the same as for a PF buyer — with the warning that no discount
    # is applied
    assert by_id["jeep-compass-sport"]["own_month"] == pytest.approx(own_pf["jeep-compass-sport"])
    assert by_id["jeep-compass-sport"]["vd"]["pct"] == 0.0
    assert "não aplica desconto" in (by_id["jeep-compass-sport"]["vd"] or {}).get("aviso") or ""
    # the car the buyer is looking at uses the % they typed in the list too, so its card matches its own screen
    assert by_id["tyt-ccross-xre"]["own_month"] < own_pf["tyt-ccross-xre"]
    real = simulate({**base, "p": {**base["p"], "comprador": "cnpj", "regime": "real", "vd": 10}})
    t = real["cnpj"]["impostos"]
    assert t and t["economia_compra"] > 0 and t["economia_assinatura"] > 0 and t["imposto_ganho_venda"] >= 0
    # in Lucro Real the fee is deductible, so subscribing tolerates a higher fee relative to the price.
    # Compared with Simples at the same typed % (10%): the old PF comparison no longer isolates the
    # tax effect, because a blank % now applies the documented 11% midpoint to the Corolla Cross
    # (round 15, phase 3), which lowers the break-even by making the purchase cheaper.
    assert real["subscribe"]["limite_pct"] > simples["subscribe"]["limite_pct"]
