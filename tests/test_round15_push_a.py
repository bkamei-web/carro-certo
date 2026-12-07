"""Round-15 push A (phase 1): one discount % everywhere (1), RS IPVA + PcD guide in the
/api/simulate payload (2), sub-family aggregation in the seminovo path (3)."""
import os
import tempfile

# Like tests/test_round14_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import pricing
from app.main import app, simulate
from app.valuation import engine


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _car(cid):
    return pricing.car_by_id(cid)


# ---------- item 1: one discount % across the whole response ----------

def _valdir(car=None):
    st = {"p": {"comprador": "rural", "vd": 23, "cidade": "Sorriso", "uf": "MT", "reg": "interior",
                "uso": "terra", "kmMes": 4000, "corp": ["picapem"], "comb": "diesel",
                "orc": 330000, "parcMax": 6000, "renda": 45000, "cash": 100000, "idade": 51},
          "u": {"tem": True, "family_id": "tyt-hilux", "ano": 2019, "km": 165000, "estado": "bom"},
          "f": {"prazo": 48}}
    if car:
        st["car"] = car
    return st


def test_vd_one_pct_ranking_card_financing_cnpj(client):
    """Valdir: typed 23% on the Ranger, documented max 16,1% — card, financing and
    CNPJ block must all show 16,1% and the same effective price (round 14 showed
    10,6% / R$ 245.761 on the card vs 16,1% / R$ 230.641 in the CNPJ block)."""
    r = simulate(_valdir("ford-ranger-xls"))
    assert r["cnpj"]["desconto_pct"] == pytest.approx(16.1)
    assert r["cnpj"]["desconto_aplicado"]["pct"] == pytest.approx(16.1)
    assert r["finance"]["P"] == pytest.approx(274900 * (1 - .161))
    rec = next(x for x in r["recs"] if x["id"] == "ford-ranger-xls")
    assert rec["vd"]["pct"] == pytest.approx(16.1)
    assert rec["preco_efetivo"] == pytest.approx(274900 * (1 - .161))
    assert rec["vd"]["aviso"] and "16,1%" in rec["vd"]["aviso"]
    # every ranking card uses its own vd_detail pct — the ranking no longer forces the midpoint
    for x in r["recs"]:
        d = pricing.vd_detail(_car(x["id"]), {"p": {"comprador": "rural", "vd": 23}})
        assert x["vd"]["pct"] == pytest.approx(d["pct"]), x["id"]
        assert x["preco_efetivo"] == pytest.approx(x["price"] * (1 - d["pct"] / 100)), x["id"]


def test_vd_one_pct_without_chosen_car(client):
    """Same Valdir payload with car=None (as in round 14): the Ranger card must still
    show 16,1%, not the 10,6% midpoint the old _vd_all path forced."""
    r = simulate(_valdir())
    rec = next(x for x in r["recs"] if x["id"] == "ford-ranger-xls")
    assert rec["vd"]["pct"] == pytest.approx(16.1)
    assert rec["preco_efetivo"] == pytest.approx(274900 * (1 - .161))
    assert rec["vd"]["aviso"] and "16,1%" in rec["vd"]["aviso"]


def test_vd_blank_still_uses_documented_midpoint_everywhere(client):
    """Cícero: MEI, Strada Endurance, no % typed — 22,8% everywhere, and the blank-%
    note is on the chosen car's card."""
    st = {"car": "fiat-strada-endurance",
          "p": {"comprador": "cnpj", "regime": "mei", "uf": "PE", "reg": "interior", "orc": 150000,
                "parcMax": 3000, "renda": 8000, "cash": 20000, "kmMes": 1200},
          "u": {"tem": True, "family_id": "fiat-uno", "ano": 2016, "km": 80000, "estado": "bom"},
          "f": {"prazo": 48}}
    r = simulate(st)
    rec = next(x for x in r["recs"] if x["id"] == "fiat-strada-endurance")
    assert rec["preco_efetivo"] == pytest.approx(116990 * (1 - .228))
    assert rec["vd"]["pct"] == pytest.approx(22.8)
    assert r["finance"]["P"] == pytest.approx(116990 * (1 - .228))
    assert r["cnpj"]["desconto_pct"] == pytest.approx(22.8)
    assert rec["vd"]["aviso"] and "não informou" in rec["vd"]["aviso"]


def test_vd_market_price_still_excludes_discount():
    """The one-% rule must not leak into the market value: resale, insurance and later
    IPVA follow the market price, not the discounted invoice."""
    st = {"p": {"comprador": "rural", "vd": 23}, "f": {"desc": 0}}
    car = _car("ford-ranger-xls")
    assert pricing.market_price(car, st) == pytest.approx(274900)
    assert pricing.neg_price(car, {**st, "_vd_all": True}) == pytest.approx(274900 * (1 - .161))
    assert pricing.neg_price(car, {**st, "_vd_car": "ford-ranger-xls"}) == pytest.approx(274900 * (1 - .161))


def test_hilux_srv_srx_cnpj_documented_and_produtor_gap():
    """Hilux research (round 15, item 1): SRV/SRX have a published CNPJ range (9,6%,
    Mundo do Automóvel para PcD, nov/2026) and SR has 23,5% (CNPJ) / 22,6%
    (produtor, UOL). No published range exists for SRV/SRX for a rural producer —
    vd_documented stays None there (honest 'no published range', never invented)."""
    for cid, pct in (("tyt-hilux-srv", 9.6), ("tyt-hilux-srx", 9.6)):
        st = {"p": {"comprador": "cnpj", "vd": 0}, "f": {"desc": 0}, "_vd_car": cid}
        car = _car(cid)
        d = pricing.vd_detail(car, st)
        assert d["pct"] == pytest.approx(pct) and d["documentado_min"] == pytest.approx(pct)
        assert d["documentado_max"] == pytest.approx(pct) and "mundodoautomovelparapcd" in (d["fonte"] or "")
    st = {"p": {"comprador": "cnpj", "vd": 0}, "f": {"desc": 0}, "_vd_car": "tyt-hilux-sr"}
    assert pricing.vd_detail(_car("tyt-hilux-sr"), st)["pct"] == pytest.approx(23.5)
    st = {"p": {"comprador": "rural", "vd": 0}, "f": {"desc": 0}, "_vd_car": "tyt-hilux-sr"}
    assert pricing.vd_detail(_car("tyt-hilux-sr"), st)["pct"] == pytest.approx(22.6)
    # Valdir's case: rural producer buying an SRV — no published range
    st = {"p": {"comprador": "rural", "vd": 0}, "f": {"desc": 0}, "_vd_car": "tyt-hilux-srv"}
    assert pricing.vd_documented(_car("tyt-hilux-srv"), st) is None
    assert pricing.vd_documented(_car("tyt-hilux-srx"), st) is None


# ---------- item 2: RS IPVA and PcD guide in the payload ----------

def _eduardo(**extra_p):
    p = {"uf": "RS", "reg": "interior", "orc": 175000, "parcMax": 3000, "renda": 18000,
         "cash": 35000, "kmMes": 1500, "cidade": "Caxias do Sul"}
    p.update(extra_p)
    return {"p": p, "u": {"tem": True, "family_id": "gm-onix", "ano": 2019, "km": 60000,
                          "estado": "bom"},
            "f": {"prazo": 48}}


def test_ipva_rs_block_with_declaration(client):
    """Eduardo with bom_motorista_anos=3 and nfg_notas=150: IPVA drops 3% -> 2,4%
    and the response names Bom Motorista / Bom Cidadão (round 14: zero mentions)."""
    r = simulate(_eduardo(bom_motorista_anos=3, nfg_notas=150))
    assert r["costs"]["ipva_rate"] == pytest.approx(2.4)
    assert "Bom Motorista" in r["costs"]["ipva_regra"] and "Bom Cidadão" in r["costs"]["ipva_regra"]
    b = r["ipva_rs"]
    assert b is not None and b["desconto_pct"] == pytest.approx(20.0)
    assert b["aliquota_cheia"] == pytest.approx(3.0) and b["aliquota_aplicada"] == pytest.approx(2.4)
    assert "Bom Motorista 15%" in (b["detalhe"] or "")


def test_ipva_rs_block_without_declaration_explains(client):
    """Eduardo without declaring anything: full 3% still applies, but the response now
    says he may qualify for up to 20% off and what to declare."""
    r = simulate(_eduardo())
    assert r["costs"]["ipva_rate"] == pytest.approx(3.0)
    b = r["ipva_rs"]
    assert b is not None and b["desconto_pct"] == 0 and b["aliquota_aplicada"] == pytest.approx(3.0)
    assert b["pode_ter_direito"] and "20%" in b["pode_ter_direito"] and "Bom Motorista" in b["pode_ter_direito"]
    # outside RS there is no block
    r2 = simulate({"p": {"uf": "SP"}, "u": {"tem": False}, "f": {"prazo": 48}})
    assert r2["ipva_rs"] is None


def test_ipva_rs_desconto_coercion():
    """'3 ou mais anos' counts as 3, and string values from the wizard do not break it."""
    st = {"p": {"uf": "RS", "bom_motorista_anos": 4, "nfg_notas": 0}, "c": {}}
    assert pricing._ipva_rs_desconto(st)[0] == pytest.approx(.15)
    st = {"p": {"uf": "RS", "bom_motorista_anos": "3", "nfg_notas": "150"}, "c": {}}
    assert pricing._ipva_rs_desconto(st)[0] == pytest.approx(.20)
    st = {"p": {"uf": "RS", "bom_motorista_anos": 0, "nfg_notas": 0}, "c": {}}
    assert pricing._ipva_rs_desconto(st) == (0.0, None)


def _sonia():
    return {"p": {"uf": "MG", "reg": "capital", "orc": 120000, "parcMax": 2500, "renda": 9000,
                 "cash": 20000, "kmMes": 1000, "pessoas": 1, "pcd": True},
            "u": {"tem": False}, "f": {"prazo": 48}}


def test_pcd_guia_in_response(client):
    """Sônia (PcD): the process guide is in the payload now — Sisen, the 3-year
    no-resale rule, the R$ 120 mil ceiling and the IPI deadline (round 14: zero
    mentions of 'Sisen' in the whole response)."""
    r = simulate(_sonia())
    g = r["pcd_guia"]
    assert g is not None
    text = " ".join(s["lead"] + " " + s["texto"] for s in g["passos"])
    assert "Sisen" in text and "3 anos sem vender" in text and "120 mil" in text
    assert "31/12/2026" in text
    assert any("SIARE" in s["texto"] for s in g["passos"])  # MG step, Sônia is in MG
    assert g["nota"] and "orientação" in g["nota"]
    # the PcD price path still works end-to-end
    assert r["car"]["pcd"]["elegivel"] is True
    # a non-PcD buyer gets no guide
    r2 = simulate({**_sonia(), "p": {**_sonia()["p"], "pcd": False}})
    assert r2["pcd_guia"] is None


def test_pcd_guia_single_source_of_truth():
    """The API guide and the frontend guide are the same texts (pricing.PCD_GUIA_PASSOS
    is the source; web/index.html renders it) — guard the wording here."""
    steps = [(s["lead"], s["texto"]) for s in pricing.PCD_GUIA_PASSOS]
    assert steps[0][0] == "Laudo médico" and "CID" in steps[0][1]
    assert steps[1][0] == "Pedido no Sisen" and "antes de comprar" in steps[1][1]
    assert "3 anos sem vender:" in steps[3][0]
    assert pricing.PCD_GUIA_PASSOS[-1].get("so_uf") == "MG"  # the SIARE step is MG-only
    mg = [s for s in pricing.PCD_GUIA_PASSOS if s.get("so_uf") == "MG"]
    assert len(mg) == 1 and "SIARE" in mg[0]["texto"]


def test_cdi_tax_alias_lucro_real():
    """cdi_tax read the raw regime string, so 'lucro_real' got the individual's 15%
    while 'real' got 34%+PIS/Cofins — the same alias bug round 14 fixed in
    lucro_real(). The Hilux SRV's new 9,6% discount exposed it: with a discount the
    vs-CPF comparison no longer cancelled the difference out."""
    st = {"p": {"comprador": "cnpj", "regime": "lucro_real"}, "f": {}}
    assert pricing.cdi_tax(st) == pytest.approx(pricing.cdi_tax(
        {"p": {"comprador": "cnpj", "regime": "real"}, "f": {}}))
    assert pricing.cdi_tax({"p": {"comprador": "cnpj", "regime": "lucro_presumido"}, "f": {}}) == pytest.approx(
        pricing.cdi_tax({"p": {"comprador": "cnpj", "regime": "presumido"}, "f": {}}))


# ---------- item 3: sub-family aggregation in the seminovo path ----------

def test_seminovo_city_sedan_aggregates_subfamilies(client):
    """Fernanda's case: the City Sedan seminovo must be available — the valuation of
    the same model works, so the 'model not in the used table' message was wrong."""
    r = simulate({"car": "honda-city-ex", "u": {"tem": False}, "p": {"cash": 40000}})
    s = r["seminovo"]
    assert s["disponivel"] is True and s["preco"] > 0
    assert "City" in s["modelo"]
    r2 = simulate({"car": "honda-city-hatch-ex", "u": {"tem": False}, "p": {"cash": 40000}})
    assert r2["seminovo"]["disponivel"] is True
    # the helper is the same one the valuation uses — no duplicated mapping
    assert engine.subfamilies("honda-city") == ["auto-honda-city-sedan", "auto-honda-city-hatchback"]


def test_seminovo_new_model_still_explains(client):
    """Marcos's King (launched 2025): still no two-year-old car — explain, don't fake one."""
    r = simulate({"car": "byd-king-gl", "u": {"tem": False}, "p": {"cash": 100000}})
    s = r["seminovo"]
    assert s["disponivel"] is False
    assert "2025" in s["motivo"] and "seminovos" in s["motivo"]
    # a model with no row at all keeps the honest 'not in the table' message
    from app import insights
    s2 = insights.used_instead({"brand": "Marca", "model": "Inexistente", "dep_rate": 0.1},
                               {"p": {"cash": 0, "kmMes": 1200}, "c": {"anos": 4},
                                "f": {"prazo": 48, "taxa": None, "tarifas": 1200}})
    assert s2["disponivel"] is False and "não está na tabela de usados" in s2["motivo"]
