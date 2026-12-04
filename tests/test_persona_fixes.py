"""Fixes found by the persona test (Dec 2026)."""
import pytest
from fastapi.testclient import TestClient
from app import orders
from app.main import app, simulate

CARUARU = {"p": {"uf": "PE", "reg": "interior", "orc": 90000, "parcMax": 1400, "renda": 6500, "cash": 8000, "corp": ["hatch"],
                 "cambio": "manual", "comb": "flex"},
           "u": {"tem": True, "family_id": "vw-gol", "ano": 2014, "km": 145000, "estado": "regular"}, "f": {"prazo": 60}}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_installment_limit_counts_in_the_ranking(client):
    r = simulate(CARUARU)
    top = r["recs"][0]
    assert top["parc_est"] <= 1400 and top["dentro_do_perfil"]
    over = [x for x in r["recs"][:10] if x["parc_est"] > 1400]
    assert over and all(any("passa" in w and "limite de R$ 1.400" in w for w in x["warn"]) for x in over)
    assert all(x["bolso_mes"] > x["parc_est"] for x in r["recs"][:5])


def test_order_with_trade_in_recomputes_payment(client):
    st = {"car": "hy-hb20-comfort", "u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000, "estado": "bom"}}
    plan = simulate(st)
    assert plan["used"]["chosen"] != "dealer_tradein"
    orders.add_dealer({"nome": "Hyundai Teste", "marcas": "Hyundai", "uf": "SP", "cidade": "Campinas"})
    base = {"state": st, "nome": "Ana", "contato": "11988887777", "cidade": "Campinas", "consent": True}
    with_trade = client.post("/api/orders", json=base).json()
    private = simulate(st)["finance"]
    p_private = next(o for o in private["options"] if o["id"] == private["chosen"])
    # the trade-in is worth less than the private sale: the order's down payment drops (or its installment rises)
    assert with_trade["troca"] and with_trade["pagamento"]["entrada"] < p_private["down"]
    no_trade = client.post("/api/orders", json={**base, "com_troca": False}).json()
    assert no_trade["troca"] is None and no_trade["pagamento"]["entrada"] == pytest.approx(p_private["down"], rel=1e-6)


def test_subscription_verdict_needs_a_real_fee(client):
    st = {"car": "tyt-ccross-xre", "u": {"tem": False}, "p": {"cash": 2_000_000}}
    est = simulate(st)["subscribe"]
    assert est["origem"] == "estimativa" and est["veredito"] == "sem_cotacao" and not est["recomenda_assinar"]
    lo, hi = est["faixa_mercado"]
    assert lo < est["mensalidade"] < hi
    L = est["limite_mensal"]
    assert simulate({**st, "c": {"assinatura": round(L * 1.02)}})["subscribe"]["veredito"] == "empate"
    assert simulate({**st, "c": {"assinatura": round(L * .7)}})["subscribe"]["veredito"] == "assinar"
    assert simulate({**st, "c": {"assinatura": round(L * 1.3)}})["subscribe"]["veredito"] == "comprar"


def test_price_origin_labels(client):
    r = simulate({"car": "tyt-ccross-xre"})
    assert r["buy"]["preco_nacional"]["origem"] in ("estimativa", "tabela", "oferta_oficial")
    orders.add_dealer({"nome": "Toyota Teste", "marcas": "Toyota", "uf": "SP", "cidade": "Campinas"})
    o = client.post("/api/orders", json={"state": {"car": "tyt-ccross-xre", "u": {"tem": False},
                                                   "p": {"comprador": "cnpj", "regime": "simples", "vd": 10}},
                                         "nome": "Fe", "contato": "fe@exemplo.com.br", "cidade": "Campinas", "consent": True}).json()
    assert o["preco_origem"] == "venda_direta_informada"


def test_ipva_follows_fuel_and_state():
    from app import pricing
    ev, hev, ice = (pricing.car_by_id(i) for i in ("byd-dolphinmini-gs", "tyt-ccross-xrx-hev", "tyt-corolla-xei"))
    st = lambda uf: {"p": {"uf": uf}, "c": {"ipva": None}, "car": None, "f": {}}
    assert pricing.ipva_rate(st("RJ"), ev) == .5 and pricing.ipva_rate(st("RJ"), hev) == 1.5 and pricing.ipva_rate(st("RJ"), ice) == 4
    assert pricing.ipva_rate(st("DF"), ev) == 0
    assert pricing.ipva_rate(st("MG"), ev) == 4  # exemption only for cars made in MG
    assert pricing.ipva_rate({**st("RJ"), "c": {"ipva": 2}, "car": ev["id"]}, ev) == 2  # the buyer's own rate wins


def test_km_above_the_average_lowers_resale():
    from app import pricing
    low = {"p": {"kmMes": 500}}
    high = {"p": {"kmMes": 3000}}
    assert pricing.km_resale_factor(low, 4) > 1 > pricing.km_resale_factor(high, 4) >= .55


def test_subscription_quote_with_km_allowance(client, monkeypatch):
    import io
    import app.main
    monkeypatch.setattr(app.main, "ADMIN_TOKEN", "test-token")
    ADMIN_TOKEN = "test-token"
    csv = ("programa,marca,modelo,versao,mensalidade,prazo_meses,km_mes,km_excedente,uf,inclui,fonte_url\n"
           "localiza_assinatura,BYD,Dolphin Mini,GS,\"2.820,00\",24,1000,\"0,80\",SP,seguro e revisões,https://www.localiza.com/\n"
           "nao_existe,BYD,Dolphin Mini,,2900,24,1000,,,,\n")
    r = client.post("/api/admin/subscriptions/import", files={"file": ("q.csv", io.BytesIO(csv.encode()), "text/csv")},
                     headers={"x-admin-token": ADMIN_TOKEN}).json()
    assert r["importadas"] == 1 and len(r["erros"]) == 1
    s = simulate({"car": "byd-dolphinmini-gs", "u": {"tem": False}, "p": {"kmMes": 1500}})["subscribe"]
    assert s["origem"] == "oficial" and s["franquia"]["km_mes"] == 1000
    assert s["mensalidade"] == pytest.approx(s["franquia"]["mensalidade_base"] + 500 * .8)


def test_rural_producer_gets_direct_sale():
    pf = simulate({"car": "gm-s10-ltz", "u": {"tem": False}})
    rural = simulate({"car": "gm-s10-ltz", "u": {"tem": False}, "p": {"comprador": "rural", "vd": 12}})
    assert rural["cnpj"]["rural"] and rural["finance"]["P"] == pytest.approx(pf["finance"]["P"] * .88)
    assert any("inscrição estadual" in a for a in rural["cnpj"]["avisos"])


def test_first_buyer_has_no_insurance_bonus():
    a = simulate({"car": "tyt-corolla-xei", "u": {"tem": False}})
    b = simulate({"car": "tyt-corolla-xei", "u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000}})
    assert a["costs"]["insurance"]["annual"] > b["costs"]["insurance"]["annual"]


def test_app_driver_sees_rental_comparison():
    assert simulate({"car": "gm-onix-turbo-at", "u": {"tem": False}})["aluguel_app"] is None
    r = simulate({"car": "gm-onix-turbo-at", "u": {"tem": False}, "p": {"app": True, "kmMes": 5500}})["aluguel_app"]
    b = next(p for p in r["planos"] if p["id"] == "unidas99_b")
    assert b["mensal"] == pytest.approx(929.90 * 52 / 12) and b["passa_km"]
    assert r["carro_mes_sem_combustivel"] > 0 and r["combustivel_mes"] > 0
