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
    # Round 41 (2026-12-23): the plan itself now anchors on the trade-in
    # value by default (D1) — before, the plan defaulted to the valuation's
    # recommended channel (the private-sale net here) and only the order
    # recomputed with the trade-in. The order's forced recompute stays, and
    # now confirms the plan's anchor instead of changing it.
    assert plan["used"]["chosen"] == "dealer_tradein"
    orders.add_dealer({"nome": "Hyundai Teste", "marcas": "Hyundai", "uf": "SP", "cidade": "Campinas"})
    base = {"state": st, "nome": "Ana", "contato": "11988887777", "cidade": "Campinas", "consent": True}
    with_trade = client.post("/api/orders", json=base).json()
    p_plan = next(o for o in plan["finance"]["options"] if o["id"] == plan["finance"]["chosen"])
    # the order prices the trade-in at the dealer value (never the private
    # net) and lands on the same down payment the plan showed
    assert with_trade["troca"] and with_trade["troca"]["valor_liquido"] == plan["used"]["channels"]["dealer_tradein"]["net"]
    assert with_trade["pagamento"]["entrada"] == pytest.approx(p_plan["down"], rel=1e-6)
    no_trade = client.post("/api/orders", json={**base, "com_troca": False}).json()
    assert no_trade["troca"] is None and no_trade["pagamento"]["entrada"] == pytest.approx(p_plan["down"], rel=1e-6)


def test_subscription_verdict_needs_a_real_fee(client):
    st = {"car": "tyt-ccross-xre", "u": {"tem": False}, "p": {"cash": 2_000_000}}
    est = simulate(st)["subscribe"]
    assert est["origem"] == "estimativa" and est["veredito"] == "sem_cotacao" and not est["recomenda_assinar"]
    lo, hi = est["faixa_mercado"]
    assert lo < est["mensalidade"] < hi
    L = est["limite_mensal"]
    assert simulate({**st, "c": {"assinatura": round(L * 1.005)}})["subscribe"]["veredito"] == "empate"
    assert simulate({**st, "c": {"assinatura": round(L * .7)}})["subscribe"]["veredito"] == "assinar"
    assert simulate({**st, "c": {"assinatura": round(L * 1.3)}})["subscribe"]["veredito"] == "comprar"


def test_price_origin_labels(client):
    r = simulate({"car": "tyt-ccross-xre"})
    assert r["buy"]["preco_nacional"]["origem"] in ("estimativa", "tabela", "oferta_oficial")
    orders.add_dealer({"nome": "Toyota Teste", "marcas": "Toyota", "uf": "SP", "cidade": "Campinas"})
    o = client.post("/api/orders", json={"state": {"car": "tyt-ccross-xre", "u": {"tem": False},
                                                   "p": {"comprador": "cnpj", "regime": "simples", "vd": 10}},
                                         "nome": "Fe", "contato": "fe@exemplo.com.br", "cidade": "Campinas", "consent": True,
                                         "documento": "11.222.333/0001-81", "razao_social": "Clinica Fe Ltda"}).json()
    assert o["preco_origem"] == "venda_direta_informada"
    assert o["comprador"]["tipo"] == "Venda direta ao CNPJ" and o["comprador"]["documento"] == "11222333000181"
    assert any("Contrato social" in d for d in o["comprador"]["documentos"])
    bad = client.post("/api/orders", json={"state": {"car": "tyt-ccross-xre", "u": {"tem": False}, "p": {"comprador": "cnpj", "vd": 10}},
                                           "nome": "Fe", "contato": "fe@exemplo.com.br", "cidade": "Campinas", "consent": True,
                                           "documento": "11.222.333/0001-82", "razao_social": "X"})
    assert bad.status_code == 422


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
    pf = simulate({"car": "ford-ranger-xls", "u": {"tem": False}})
    rural = simulate({"car": "ford-ranger-xls", "u": {"tem": False}, "p": {"comprador": "rural", "vd": 23}})
    # Ranger documents 16,1% for a rural producer: the typed 23% is capped there
    assert rural["cnpj"]["rural"] and rural["finance"]["P"] == pytest.approx(pf["finance"]["P"] * (1 - .161))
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



def test_small_balance_and_registration_in_payment():
    from app import pricing
    r = simulate({"car": "byd-songpro-gl", "u": {"tem": False}, "p": {"cash": 160000}})
    F = r["finance"]
    vista = next(o for o in F["options"] if o["id"] == "vista")
    assert vista["down"] == pytest.approx(F["P"] + F["emplacamento"])  # registration is paid with the car
    if vista.get("completar"):  # a gap up to 2% of the price is completed in cash, never financed
        assert vista["ok"] and F["chosen"] == "vista" and F["saldo_pequeno"] is None
    else:
        assert F["saldo_pequeno"] and F["saldo_pequeno"]["falta"] < 10000
    assert F["consorcio"] is None
    r2 = simulate({"car": "byd-songpro-gl", "u": {"tem": False}, "p": {"cash": 155000}})
    assert r2["finance"]["saldo_pequeno"] and r2["finance"]["chosen"] != "leasing"


def test_terms_unlock_used_and_versions():
    r = simulate({"car": "fiat-toro-freedom", "u": {"tem": False}, "p": {"parcMax": 1200, "cash": 15000}})
    assert [o["prazo"] for o in r["prazos"]["opcoes"]] == [24, 36, 48, 60, 72]
    assert r["destravar"] and r["destravar"]["opcoes"]
    assert r["seminovo"]["preco"] < r["finance"]["P"] and r["versoes"]["opcoes"]


def test_resale_and_insurance_follow_market_value_not_the_discount():
    base = {"car": "fiat-strada-endurance", "u": {"tem": False}, "p": {"cash": 200000}}
    pf = simulate(base)
    # Strada documents 22,8% for MEI: the typed 8% applies, so the purchase is cheaper
    pj = simulate({**base, "p": {**base["p"], "comprador": "cnpj", "regime": "mei", "vd": 8}})
    assert pj["costs"]["tco"]["resale"] == pytest.approx(pf["costs"]["tco"]["resale"])
    assert pj["costs"]["insurance"]["annual"] == pytest.approx(pf["costs"]["insurance"]["annual"])
    assert pj["costs"]["tco"]["total"] < pf["costs"]["tco"]["total"]


def test_used_condition_alias_and_invalid():
    from fastapi import HTTPException
    r = simulate({"u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000, "estado": "otimo"}})
    assert r["used"] is not None
    with pytest.raises(HTTPException):
        simulate({"u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000, "estado": "zzz"}})


def test_company_gets_leasing_option():
    r = simulate({"car": "honda-city-exl", "u": {"tem": False}, "p": {"comprador": "cnpj", "regime": "real", "vd": 8, "cash": 20000}})
    ids = [o["id"] for o in r["finance"]["options"]]
    assert "leasing" in ids
    le = next(o for o in r["finance"]["options"] if o["id"] == "leasing")
    cdc = next(o for o in r["finance"]["options"] if o["id"] == "cdc")
    assert le["parc"] < cdc["parc"] and le["iof"] == 0


def test_round5_reviews_trip_and_soft_notes(client):
    from app import insights, pricing
    r = simulate({"car": "vw-tera-high"})
    assert any(x["reputation"] for x in r["recs"][:10])  # curated press data feeds the "Avaliações" priority
    car = pricing.car_by_id("vw-tera-high")
    t = insights.trip(car, {"p": {"pessoas": 4, "uso": "misto"}, "c": {"gas": 6.5, "eta": 4.3, "die": 7.2}})
    assert "Ida e volta" in t["texto"] and ",." not in t["texto"] and t["texto"].count("R$") == 1
    caru = simulate(CARUARU)
    weak_only = [x for x in caru["recs"] if all(a["pontos"] >= 0 or "nível fraco" in a["motivo"] for a in x["explain"]["adjustments"])]
    assert all(x["dentro_do_perfil"] for x in weak_only)


def test_reference_data_and_twin_safety(client):
    from app import extras, pricing
    # Round 42: the old twin example (Kwid E-Tech, 1 star) left the catalog
    # — Renault discontinued it in May/2026. The twin mechanism is now
    # exercised on the Dolphin Mini (twin: Dolphin Surf, Euro NCAP 5 stars).
    dmini = pricing.car_by_id("byd-dolphinmini-gl")
    assert extras.safety_twin(dmini)["estrelas"] == 5
    r = simulate({"car": "byd-songpro-gl"})
    ref = r["referencias"]
    assert ref["garantia"]["anos"] >= 5 and ref["garantia"]["bateria_anos"] == 8  # battery: 8 years for every brand
    assert ref["revisoes"]["precos"] and all(ref["revisoes"]["precos"])
    assert extras.payload(pricing.car_by_id("fiat-strada-endurance"))["kg"] > 500


# ---------- personas fixes (Dec 2026): 7 seats, per-model discounts, step-7 form ----------

def test_seven_seats_buyer_ranks_seven_seat_cars_first():
    """Renata's case: a family of 5 that needs 7 seats was shown a 5-seat Fastback first. With
    'preciso de 7 lugares' on, no 5-seat car may rank above a 7-seat one."""
    import copy
    from app.main import DEFAULT_STATE
    from app import pricing
    st = copy.deepcopy(DEFAULT_STATE)
    st["p"].update(pessoas=5, sete_lugares=True, orc=200000, corp=["suv", "minivan", "hatch"])
    recs = pricing.recommend(st)
    seats = {r["id"]: pricing.car_by_id(r["id"])["seats"] for r in recs}
    pos = {r["id"]: i for i, r in enumerate(recs)}
    best7 = next(r for r in recs if seats[r["id"]] >= 7)
    best5 = next(r for r in recs if seats[r["id"]] < 7)
    assert pos[best7["id"]] < pos[best5["id"]]
    five = [r for r in recs if seats[r["id"]] < 7]
    assert five and all(any("7 lugares" in w for w in r["warn"]) for r in five)
    # control: the same buyer without the toggle is not cut for seats (5 people fit a 5-seat car)
    st["p"]["sete_lugares"] = False
    recs2 = {r["id"]: r for r in pricing.recommend(st)}
    assert not any("7 lugares" in w for w in recs2["fiat-fastback-t200"]["warn"])


def test_ranking_discount_uses_only_each_models_own_documented_range():
    """Round 16, item 1 — the round-14 rule restored: the ranking uses the same
    vd_detail pct as the financing and the CNPJ block (typed % capped at the model's
    own documented max, or the documented midpoint when blank). A model with no
    documented range gets 0% even when the buyer typed a % — the typed % is kept
    as 'digitado' and shown only as information; the generic brand-wide band stays
    only as a display range, never as a price."""
    from app import pricing
    strada = pricing.car_by_id("fiat-strada-endurance")
    tcross = pricing.car_by_id("vw-tcross-sense")
    toro = pricing.car_by_id("fiat-toro-freedom")
    st = {"p": {"comprador": "rural", "vd": 21.5}, "f": {"desc": 0}, "_vd_all": True}
    assert pricing.vd_pct(strada, st) == pytest.approx(21.5)  # typed, at the documented 21,5% max
    assert pricing.neg_price(strada, st) == pytest.approx(strada["price"] * (1 - .215))
    # VW has only a brand-wide band for this buyer: no documented range, so the typed %
    # is NOT applied — 0% with a warning that no range is published for the model
    assert pricing.vd_documented(tcross, st) is None
    assert pricing.vd_pct(tcross, st) == 0.0
    assert pricing.vd_detail(tcross, st)["digitado"] == pytest.approx(21.5)
    assert pricing.neg_price(tcross, st) == pytest.approx(tcross["price"])
    # the note lives in vd_detail and on the chosen car's card — not on every
    # ranking card (round 16: it repeated on 186 of 187 cards for Irene)
    assert "não aplica desconto" in pricing.vd_detail(tcross, st)["aviso"]
    assert pricing.vd_card(tcross, st)["aviso"] is None
    assert "não aplica desconto" in pricing.vd_card(tcross, {**st, "car": "vw-tcross-sense"})["aviso"]
    assert pricing.vd_pct(toro, st) == 0.0  # 18% is documented for the Volcano, another version
    assert "não aplica desconto" in (pricing.vd_detail(toro, st) or {}).get("aviso") or ""
    # blank % in the ranking: the documented midpoint (or exact value), none when undocumented
    # (for a rural buyer the Strada documents 21,5%; the 22,8% is the MEI row)
    st0 = {"p": {"comprador": "rural", "vd": 0}, "f": {"desc": 0}, "_vd_all": True}
    assert pricing.vd_pct(strada, st0) == pytest.approx(21.5)
    assert pricing.vd_pct(tcross, st0) == 0
    assert pricing.vd_pct(toro, st0) == 0
    # the chosen car gets no discount either when its model has no documented range:
    # the quote is information only, never an applied discount (round 16, item 1)
    st2 = {"p": {"comprador": "rural", "vd": 10}, "f": {"desc": 0}, "_vd_car": "vw-tcross-sense"}
    assert pricing.vd_pct(tcross, st2) == 0.0
    assert pricing.vd_detail(tcross, st2)["digitado"] == pytest.approx(10)
    assert pricing.neg_price(tcross, st2) == pytest.approx(tcross["price"])


def test_step7_form_is_a_real_form_with_autocomplete(client):
    """Step 7 (Fechar pedido) must be a real <form> with standard autocomplete tokens so Chrome
    and other browsers autofill it. CPF has no standard token: it is autocomplete="off" with
    inputmode="numeric" (see the comment in fPedido). No card fields: the app never charges a card."""
    html = client.get("/").text
    assert '<form id="pedido-form">' in html
    assert 'type="submit" form="pedido-form"' in html
    assert 'autocomplete="${o.ac}"' in html  # the txtIn helper emits the token
    for token in ("ac:'name'", "ac:'email'", "ac:'tel'", "ac:'street-address'", "ac:'postal-code'",
                  "ac:'address-level2'", "ac:'organization'", "ac:'off'"):
        assert token in html, token
    assert "cc-number" not in html and "cc-exp" not in html and "cc-name" not in html


def test_order_stores_step7_contact_and_address(client):
    """The step-7 form collects phone, e-mail, CPF, address and CEP separately; they are stored
    encrypted with the buyer (LGPD) and shown back on the customer's private order link."""
    orders.add_dealer({"nome": "Fiat Teste", "marcas": "Fiat", "uf": "SP", "cidade": "Campinas"})
    o = client.post("/api/orders", json={"state": {"car": "fiat-strada-endurance", "u": {"tem": False}},
                                          "nome": "Renata", "contato": "11999998888", "cidade": "Campinas", "consent": True,
                                          "telefone": "11999998888", "email": "renata@exemplo.com.br",
                                          "cpf": "111.444.777-35", "endereco": "Rua das Flores, 123", "cep": "13000-000"}).json()
    assert o["comprador"]["tipo"] == "Pessoa física"
    assert o["comprador"]["documento"] == "11144477735"
    assert o["comprador"]["email"] == "renata@exemplo.com.br"
    assert o["comprador"]["endereco"] == "Rua das Flores, 123"
    assert o["comprador"]["cep"] == "13000000"
    bad = client.post("/api/orders", json={"state": {"car": "fiat-strada-endurance", "u": {"tem": False}},
                                            "nome": "Renata", "contato": "11999998888", "cidade": "Campinas", "consent": True,
                                            "cpf": "111.444.777-36"})
    assert bad.status_code == 422
