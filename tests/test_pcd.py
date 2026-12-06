"""PcD buyer path (Dec 2026): IPI/ICMS exemption in the wizard and pricing.
Rules in docs/pcd-isencao.md (Lei 8.989/1995, Convênio ICMS 38/2012, MG IPVA)."""
import pytest
from fastapi.testclient import TestClient
from app import orders, pricing
from app.main import app, DEFAULT_STATE, simulate

CAR = lambda price: {"id": "teste", "brand": "Teste", "model": "Teste", "version": "1.0",
                     "price": price, "fuel": "ice", "flex": True, "hp": 80}
ST = lambda pcd=True, uf="MG": {"p": {"pcd": pcd, "uf": uf, "comprador": "pf"}, "f": {"desc": None}, "c": {}}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_pcd_math_bands():
    # full ICMS (list <= R$ 70 mil): price x (1 - 7% IPI) x (1 - 12% ICMS)
    ex = pricing.pcd_exemption(CAR(60000), ST(), 60000)
    assert ex["elegivel"] and ex["icms"] == "integral"
    assert ex["preco_isento"] == pytest.approx(60000 * .93 * .88)
    assert ex["ipi_economia"] == pytest.approx(4200) and ex["icms_economia"] == pytest.approx(55800 * .12)
    # partial ICMS (R$ 70 mil < list <= R$ 120 mil): IPI off, then ICMS only on the R$ 70 mil portion
    ex = pricing.pcd_exemption(CAR(100000), ST(), 100000)
    assert ex["elegivel"] and ex["icms"] == "parcial"
    assert ex["preco_isento"] == pytest.approx(100000 * .93 - 8400)
    assert ex["icms_economia"] == pytest.approx(8400)
    # IPI only (R$ 120 mil < list <= R$ 200 mil)
    ex = pricing.pcd_exemption(CAR(150000), ST(), 150000)
    assert ex["elegivel"] and ex["icms"] == "nao" and ex["icms_economia"] == 0
    assert ex["preco_isento"] == pytest.approx(150000 * .93)
    # above the IPI ceiling: no exemption at all
    ex = pricing.pcd_exemption(CAR(210000), ST(), 210000)
    assert not ex["elegivel"] and ex["preco_isento"] is None and "200 mil" in ex["motivo"]
    # not a PcD buyer: no exemption object
    assert pricing.pcd_exemption(CAR(100000), ST(pcd=False), 100000) is None


def test_pcd_ceiling_boundaries():
    for price, icms in ((70000, "integral"), (70001, "parcial"), (120000, "parcial"),
                        (120001, "nao"), (200000, "nao")):
        ex = pricing.pcd_exemption(CAR(price), ST(), price)
        assert ex["icms"] == icms, price
        assert ex["elegivel"] or price > 200000
    assert not pricing.pcd_exemption(CAR(200001), ST(), 200001)["elegivel"]


def test_pcd_ceiling_uses_list_price_not_discount():
    # Virtus Sense AT, list R$ 135.690: a 20% discount takes the price below R$ 120 mil,
    # but the ceiling uses the suggested price, so there is still no ICMS exemption.
    car = pricing.car_by_id("vw-virtus-sense-at")
    st = {"p": {"pcd": True, "uf": "MG", "comprador": "pf"}, "f": {"desc": 20}, "c": {}}
    assert pricing.neg_price(car, st) == pytest.approx(135690 * .8 * .93)
    ex = pricing.pcd_exemption(car, st)
    assert ex["elegivel"] and ex["icms"] == "nao"


def test_pcd_real_catalog_prices():
    tcross = pricing.pcd_exemption(pricing.car_by_id("vw-tcross-sense"),
                                   ST(), 119990)
    assert tcross["elegivel"] and tcross["icms"] == "parcial"  # R$ 119.990, R$ 10 under the ceiling
    assert tcross["preco_isento"] == pytest.approx(119990 * .93 - 8400)
    assert tcross["ipva_isento"]  # MG, under the R$ 120 mil IPVA ceiling
    virtus = pricing.pcd_exemption(pricing.car_by_id("vw-virtus-sense-at"), ST(), 135690)
    assert virtus["elegivel"] and virtus["icms"] == "nao"
    assert virtus["preco_isento"] == pytest.approx(135690 * .93) and not virtus["ipva_isento"]


def test_pcd_ipva_only_mg_and_under_ceiling():
    hb20 = pricing.car_by_id("hy-hb20-comfort")
    assert pricing.ipva_rate({"p": {"uf": "MG", "pcd": True}, "c": {"ipva": None}, "car": None}, hb20) == 0
    assert pricing.ipva_year({"p": {"uf": "MG", "pcd": True}, "c": {"ipva": None}, "car": None}, hb20, 3) == 0
    virtus = pricing.car_by_id("vw-virtus-sense-at")  # list above the R$ 120 mil ceiling: normal IPVA
    assert pricing.ipva_rate({"p": {"uf": "MG", "pcd": True}, "c": {"ipva": None}, "car": None}, virtus) == 4
    assert pricing.ipva_rate({"p": {"uf": "SP", "pcd": True}, "c": {"ipva": None}, "car": None}, hb20) == 4
    assert pricing.ipva_rate({"p": {"uf": "MG"}, "c": {"ipva": None}, "car": None}, hb20) == 4


def test_pcd_market_price_ignores_exemption():
    car = pricing.car_by_id("vw-tcross-sense")
    st = {"p": {"pcd": True, "uf": "MG", "comprador": "pf", "kmMes": 1200}, "f": {"desc": None},
          "c": {"gas": 6.25, "eta": 4.19, "die": 6.05, "emplac": 950, "anos": 4, "ipva": None, "seg": 0},
          "car": car["id"]}
    assert pricing.neg_price(car, st) < car["price"]  # the purchase price has the exemption
    # resale/insurance keep the market value: the same with and without PcD
    st_off = {**st, "p": {**st["p"], "pcd": False}}
    assert pricing.market_price(car, st) == pricing.market_price(car, st_off)
    assert pricing.market_price(car, st) > pricing.neg_price(car, st)


SONIA = {"p": {"uf": "MG", "reg": "capital", "cidade": "Belo Horizonte", "pcd": True, "orc": 120000,
              "parcMax": 2500, "renda": 9000, "cash": 20000, "corp": ["suv", "sedan", "hatch"],
              "cambio": "auto", "comb": "indif"},
         "u": {"tem": False}, "f": {"prazo": 48, "desc": 0}}  # desc 0 pins the base price to the list price


def test_pcd_sonia_ranking_uses_exempt_price():
    r = simulate(SONIA)
    assert all(x["pcd"] is not None for x in r["recs"])  # every card carries the PcD breakdown
    tcross = next(x for x in r["recs"] if x["id"] == "vw-tcross-sense")
    assert tcross["pcd"]["elegivel"] and tcross["pcd"]["icms"] == "parcial"
    assert tcross["preco_efetivo"] == pytest.approx(119990 * .93 - 8400)
    assert tcross["preco_efetivo"] == pytest.approx(tcross["pcd"]["preco_isento"])
    assert any("Isenção PcD" in s for s in tcross["selos"])
    # Onix Plus Premier, list R$ 125.290: only the exemption brings it inside the R$ 120 mil budget
    premier = next(x for x in r["recs"] if x["id"] == "gm-onixplus-premier")
    assert premier["preco_efetivo"] == pytest.approx(125290 * .93)
    assert premier["preco_efetivo"] < 120000
    assert not any("a mais que o seu limite" in a["motivo"]
                   for a in premier["explain"]["adjustments"])
    # above the R$ 200 mil IPI ceiling: no exemption, and the card says why
    over = next(x for x in r["recs"] if x["price"] > 200000)
    assert over["pcd"]["elegivel"] is False
    assert any("teto de isenção PcD" in w for w in over["warn"])
    assert r["car"]["pcd"] is not None  # the chosen car also carries it
    assert r["recs"][0]["dentro_do_perfil"]  # Sônia has at least one car that fits


def test_no_pcd_no_exemption():
    r = simulate({**SONIA, "p": {**SONIA["p"], "pcd": False}})
    assert all(x["pcd"] is None for x in r["recs"])
    tcross = next(x for x in r["recs"] if x["id"] == "vw-tcross-sense")
    assert tcross["preco_efetivo"] == pytest.approx(119990)


def test_pcd_order_uses_exempt_price(client):
    orders.add_dealer({"nome": "VW Teste", "marcas": "Volkswagen", "uf": "MG", "cidade": "Belo Horizonte"})
    o = client.post("/api/orders", json={"state": {"car": "vw-tcross-sense", "u": {"tem": False},
                                                 "p": {"pcd": True, "uf": "MG", "cidade": "Belo Horizonte"}},
                                         "nome": "Sônia", "contato": "sonia@exemplo.com.br",
                                         "cidade": "Belo Horizonte", "consent": True}).json()
    assert o["preco_origem"] == "isencao_pcd"
    assert o["preco"] == pytest.approx(119990 * .93 - 8400)


def test_pcd_wizard_flag_and_docs():
    assert DEFAULT_STATE["p"]["pcd"] is False
    html = open("web/index.html", encoding="utf-8").read()
    assert "Vou comprar com isenção PcD (pessoa com deficiência)" in html
    assert "Isenção PcD (estimativa)" in html and "31/12/2026" in html
    assert "pcd:false" in html
    doc = open("docs/pcd-isencao.md", encoding="utf-8").read()
    assert "8.989/1995" in doc and "38/2012" in doc and "14.937/2003" in doc
