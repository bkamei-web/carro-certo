"""Round-14 push A: sub-family aggregation + unvalued message (1), direct-sale
discount circuit (2), effective ranking score (4), Lucro Real (5), empty seminovo (7)."""
import os
import tempfile

# Like tests/test_core.py: the suite's shared test DB is set when test_core is imported,
# but this file must also be safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import config, pricing
from app import db
from app.main import app, simulate
from app.valuation import engine, ingest, median
from app.valuation import fipe_ref


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def city_listings():
    """Real City ads for 2019, split across the sedan/hatchback sub-families and
    none in the parent honda-city — the shape the re-attribution left in production."""
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            from app.valuation import synthetic
            synthetic.generate()
        base = date.fromisoformat(con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0])
    day = (base - timedelta(days=5)).isoformat()
    rows = []
    for i, (uf, price) in enumerate([("SP", 88000), ("MG", 90000), ("RJ", 86000), ("SP", 92000), ("MG", 89000)]):
        rows.append({"source": "webmotors", "external_id": f"WM-CS{i}", "family_id": "auto-honda-city-sedan",
                     "brand": "Honda", "model": "City", "version": "EXL", "model_year": 2019,
                     "km": 45000, "uf": uf, "seller_type": "dealer", "asking_price": price, "listed_on": day})
    for i, (uf, price) in enumerate([("SP", 84000), ("MG", 86000), ("RJ", 83000), ("SP", 87000), ("MG", 85000)]):
        rows.append({"source": "webmotors", "external_id": f"WM-CH{i}", "family_id": "auto-honda-city-hatchback",
                     "brand": "Honda", "model": "City", "version": "EXL Hatch", "model_year": 2019,
                     "km": 48000, "uf": uf, "seller_type": "private", "asking_price": price, "listed_on": day})
    res = ingest.ingest_listings(rows, replace_synthetic=False)
    assert res["inserted"] == len(rows), res
    return {"day": day}


# ---------- item 1: sub-family aggregation ----------

def test_city_valuation_aggregates_subfamilies(city_listings):
    v = median.value_used_median("honda-city", 2019, 45000, "SP")
    assert v["market_value"] > 0
    assert set(v["model"]["familias_agregadas"]) == {"auto-honda-city-sedan", "auto-honda-city-hatchback"}
    assert v["model"]["n_listings"] == 10
    assert any("City Sedan" in p and "City Hatchback" in p for p in v["priors_used"])
    stats = engine.market_stats("honda-city")
    y2019 = next(y for y in stats["by_year"] if y["model_year"] == 2019)
    assert y2019["n"] >= 10  # market_stats counts the synthetic bootstrap too
    assert stats["familias_agregadas"] == ["auto-honda-city-sedan", "auto-honda-city-hatchback"]
    with db.session() as con:  # the 10 real ads are the ones the valuation uses
        n_real = con.execute("SELECT COUNT(*) FROM listings WHERE family_id IN "
                             "('honda-city','auto-honda-city-sedan','auto-honda-city-hatchback') "
                             "AND synthetic=0 AND model_year=2019").fetchone()[0]
    assert n_real == 10


def test_onix_and_onixplus_are_not_aggregated():
    # gm-onix kept its hatch rows and gm-onixplus its sedan rows: each values on its own.
    assert engine.subfamilies("gm-onix") == [] and engine.subfamilies("gm-onixplus") == []


def test_unvalued_tradein_returns_message_not_null(client, monkeypatch):
    """Irene's case in miniature: a Strada 2016 with no real ads (4 in production)
    must come back as an explained unvalued trade-in, not a silent null / R$ 0."""
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    # Round 36: reference_for_family gained an optional version_text third
    # argument; the stub accepts (and ignores) it — assertions unchanged.
    monkeypatch.setattr(fipe_ref, "reference_for_family",
                        lambda fid, y, v=None: {"value": 50000, "month": "dez/2026", "code_fipe": "1",
                                        "label": "FIPE (média nacional)"})
    st = {"p": {"uf": "PR", "reg": "interior", "orc": 150000, "parcMax": 3000, "renda": 8000,
               "cash": 10000, "kmMes": 1200},
          "u": {"tem": True, "family_id": "fiat-strada", "ano": 2016, "km": 80000, "estado": "bom"},
          "f": {"prazo": 48}}
    r = simulate(st)
    u = r["used"]
    assert u["unvalued"] is True
    assert "não há anúncios suficientes" in u["mensagem"].lower()
    assert u["fipe_reference"]["value"] == 50000
    assert r["finance"]["trade_net"] == 0
    assert r["recs"] and all(x["score"] > 0 for x in r["recs"][:3])


# ---------- item 2: direct-sale discount circuit ----------

def _car(cid):
    return pricing.car_by_id(cid)


def test_vd_blank_uses_documented_range():
    """Cícero: MEI, Strada Endurance, no % typed — the documented 22,8% must reach the price."""
    st = {"p": {"comprador": "cnpj", "regime": "mei", "vd": 0}, "f": {"desc": 0}, "_vd_car": "fiat-strada-endurance"}
    car = _car("fiat-strada-endurance")
    assert pricing.vd_pct(car, st) == pytest.approx(22.8)
    d = pricing.vd_detail(car, st)
    assert d["pct"] == pytest.approx(22.8) and d["documentado_min"] == 22.8 and d["documentado_max"] == 22.8
    assert "não informou" in (d["aviso"] or "")
    assert pricing.neg_price(car, st) == pytest.approx(116990 * (1 - .228))


def test_vd_typed_above_max_is_capped_with_warning():
    """Valdir: typed 23% on the Ranger, documented max 16,1% — the plan uses 16,1% and says so."""
    st = {"p": {"comprador": "rural", "vd": 23}, "f": {"desc": 0}, "_vd_car": "ford-ranger-xls"}
    car = _car("ford-ranger-xls")
    assert pricing.vd_pct(car, st) == pytest.approx(16.1)
    d = pricing.vd_detail(car, st)
    assert d["pct"] == pytest.approx(16.1) and d["digitado"] == 23
    assert d["aviso"] and "16,1%" in d["aviso"]


def test_vd_typed_without_documented_range_applies_zero_and_warns(client):
    """Irene (round 16, item 1 — the round-14 rule restored): typed 21,5% on a Montana,
    no documented range — the plan applies 0% and says so; the typed % is kept only
    as 'digitado', never as an applied discount."""
    st = {"p": {"comprador": "rural", "vd": 21.5}, "f": {"desc": 0}, "_vd_car": "gm-montana-premier"}
    car = _car("gm-montana-premier")
    assert pricing.vd_pct(car, st) == 0.0
    d = pricing.vd_detail(car, st)
    assert d["digitado"] == pytest.approx(21.5)
    assert d["documentado_max"] is None and d["aviso"] and "não há faixa" in d["aviso"]
    assert "não aplica desconto" in d["aviso"]


def test_vd_applied_pct_visible_in_response(client):
    st = {"car": "ford-ranger-xls",
          "p": {"comprador": "rural", "vd": 23, "uf": "MG", "reg": "interior", "orc": 400000,
                "parcMax": 9000, "renda": 40000, "cash": 50000, "kmMes": 2000},
          "u": {"tem": False}, "f": {"prazo": 48}}
    r = simulate(st)
    assert r["cnpj"]["desconto_pct"] == pytest.approx(16.1)
    assert r["cnpj"]["desconto_aplicado"]["pct"] == pytest.approx(16.1)
    assert r["cnpj"]["desconto_aplicado"]["aviso"] and "16,1%" in r["cnpj"]["desconto_aplicado"]["aviso"]
    rec = next(x for x in r["recs"] if x["id"] == "ford-ranger-xls")
    assert rec["vd"]["pct"] == pytest.approx(16.1)
    assert rec["preco_efetivo"] == pytest.approx(274900 * (1 - .161))


def test_cicero_strada_price_with_documented_discount(client):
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
    # the same buyer as a PF (no direct sale) pays the full price and a higher installment
    pf = simulate({**st, "p": {**st["p"], "comprador": "pf"}})
    assert pf["finance"]["P"] == pytest.approx(116990)
    parc = lambda resp: next(o for o in resp["finance"]["options"] if o["n"] == 48)["parc"]
    assert parc(r) < parc(pf)


# ---------- item 4: effective ranking score ----------

def test_displayed_score_orders_the_list():
    st = {"p": {"uf": "MG", "reg": "capital", "orc": 200000, "parcMax": 4000, "renda": 15000,
                "cash": 30000, "kmMes": 1200, "pessoas": 4},
          "u": {"tem": False}, "f": {"prazo": 48}}
    r = simulate(st)
    recs = r["recs"]
    scores = [x["score"] for x in recs]
    # Round 19, item 6 (Breno's tier rule): this buyer declared R$ 200 mil
    # and his top-scorer costs R$ 119.990 (60% of the tier) — a large tier
    # gap, so the best car of the budget band leads BY DESIGN and the list
    # is not score-ordered at the very top. The invariant below therefore
    # holds from position 2 on when the rule fires (and in full when it
    # does not); the promoted car and the Super oferta are pinned instead.
    if r.get("faixa_orcamento"):
        assert scores[1:] == sorted(scores[1:], reverse=True)
        assert recs[0]["id"] == r["faixa_orcamento"]["promovido"]
        assert any(x.get("super_oferta") for x in recs)
    else:
        assert scores == sorted(scores, reverse=True)
    assert all(0 < s <= 100 for s in scores)
    # the +5 "fits everything" bonus is a visible adjustment, and the arithmetic is exact
    for x in recs[:10]:
        if x["dentro_do_perfil"]:
            adj = x["explain"]["adjustments"]
            assert any("Cabe em tudo" in a["motivo"] and a["pontos"] > 0 for a in adj), x["id"]
            assert x["explain"]["priority_score"] + sum(a["pontos"] for a in adj) == x["score"], x["id"]


# ---------- item 5: Lucro Real ----------

def _ricardo(regime):
    return {"car": "tyt-hilux-srv",
            "p": {"comprador": "cnpj", "regime": regime, "uf": "SP", "reg": "capital", "orc": 400000,
                  "parcMax": 9000, "renda": 50000, "cash": 100000, "kmMes": 2000},
            "u": {"tem": False}, "f": {"prazo": 48}, "c": {"anos": 4}}


def test_lucro_real_alias_quantifies_tax():
    """Ricardo's case: regime 'lucro_real' used to lose the whole tax treatment (impostos null,
    CNPJ R$ 121/mês more expensive than CPF). Now it is the same as 'real' and quantified."""
    r = simulate(_ricardo("lucro_real"))
    j = r["cnpj"]
    assert j["lucro_real"] is True and j["regime"] == "real" and j["regime_nome"] == "Lucro Real"
    assert j["impostos"] is not None and j["impostos"]["economia_compra"] > 0
    assert j["economia_imposto_mes"] > 500
    assert j["vs_cpf"]["economia_mes"] > 0  # the CNPJ is now cheaper than the CPF, not dearer
    assert any("deixa de pagar" in a for a in j["avisos"])
    # the Hilux SRV now has a documented 9,6% CNPJ range (round 15, item 1), so the
    # CNPJ price carries that discount — and the alias must still match "real" exactly
    assert j["desconto_pct"] == pytest.approx(9.6)
    real = simulate(_ricardo("real"))
    assert real["cnpj"]["impostos"] == j["impostos"]
    assert real["cnpj"]["vs_cpf"]["economia_mes"] == pytest.approx(j["vs_cpf"]["economia_mes"])


# ---------- item 7: empty seminovo ----------

def test_seminovo_unavailable_explains_why():
    """Marcos's King (launched 2025): no two-year-old car exists yet — say so, don't return null."""
    r = simulate({"car": "byd-king-gl", "u": {"tem": False}, "p": {"cash": 100000}})
    s = r["seminovo"]
    assert s["disponivel"] is False
    assert "2025" in s["motivo"] and "seminovos" in s["motivo"]
    r2 = simulate({"car": "fiat-toro-freedom", "u": {"tem": False}, "p": {"parcMax": 1200, "cash": 15000}})
    assert r2["seminovo"]["disponivel"] is True and r2["seminovo"]["preco"] < r2["finance"]["P"]
