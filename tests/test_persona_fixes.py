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
    st = {"car": "hy-hb20-sense", "u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000, "estado": "bom"}}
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
