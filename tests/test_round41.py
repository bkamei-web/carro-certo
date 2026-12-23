"""Round 41 — plan anchored on the trade-in value (D1) + private-sale
realization factor x0.95 (D2). Breno's decisions, 2026-12-23.

D2 lives in the median path (app/valuation/median.py): the private-sale
channel is the median asking price times 0.95, a closing estimate with
ratio_source "prior" like the other channels; market_value / ads_median
stay the asking median. The median tests below seed the same fiat-toro
2022 real ads as tests/test_listings_valuation.py (insert-if-absent, so
the two modules can share the suite DB in any order) and assert
RELATIONS inside one response, never absolute medians.

D1 lives in app/main.py (_trade_channel) and is mode-independent: with no
deliberate channel choice, the plan credits the dealer trade-in net; the
private-sale scenario always rides along in finance.cenario_particular.
The simulate tests use the golden persona payloads and assert relations
inside the same response (anchor x channels x scenario), so they hold in
any canonical suite state.
"""
import copy
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.valuation import ingest, median

import test_golden_personas as G

TORO = "fiat-toro"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def toro_ads():
    """The fiat-toro 2022 real ads of test_listings_valuation.py, inserted
    only when absent (same external ids), so both modules see one sample."""
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            from app.valuation import synthetic
            synthetic.generate()
        n = con.execute("SELECT COUNT(*) FROM listings WHERE external_id LIKE 'WM-T%'").fetchone()[0]
        base = date.fromisoformat(con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0])
    if n == 0:
        day = (base - timedelta(days=5)).isoformat()
        toro = [
            ("WM-T1", "Freedom 1.8 AT", 40000, "MG", "dealer", 132000),
            ("WM-T2", "Freedom 1.8 AT", 45000, "SP", "private", 129000),
            ("WM-T3", "Freedom 1.8 AT", 50000, "RJ", "dealer", 126000),
            ("WM-T4", "Freedom 1.8 AT", 55000, "MG", "private", 123000),
            ("WM-T5", "Freedom 1.8 AT", 60000, "SP", "dealer", 120000),
            ("WM-T6", "Endurance 2.0 Diesel", 42000, "MG", "private", 118000),
            ("WM-T7", "Endurance 2.0 Diesel", 52000, "SP", "dealer", 113000),
            ("WM-T8", "Endurance 2.0 Diesel", 58000, "RJ", "private", 110000),
            ("WM-T9", "Freedom 1.8 AT", 50000, "MG", "private", 60000),
            ("WM-T10", "Freedom 1.8 AT", 45000, "SP", "dealer", 250000),
        ]
        rows = [{"source": "webmotors", "external_id": eid, "brand": "Fiat", "model": "Toro", "version": ver,
                 "model_year": 2022, "km": km, "uf": uf, "seller_type": st, "asking_price": p, "listed_on": day}
                for eid, ver, km, uf, st, p in toro]
        ingest.ingest_listings(rows, replace_synthetic=False)
    return True


def _assert_realization_relations(v):
    ch = v["channels"]
    priv, trade, inst = ch["private_sale"], ch["dealer_tradein"], ch["instant_buyer"]
    # the asking reference does not move: market value IS the median of ads
    assert v["market_value"] == v["ads_median"] == v["asking_private"]
    # D2: private channel = median x 0.95, a prior like the other channels
    assert priv["ratio_to_ask"] == 0.95 and priv["ratio_source"] == "prior"
    assert priv["value"] == pytest.approx(v["ads_median"] * 0.95, abs=2)
    assert priv["net"] == priv["value"] - priv["costs"]
    assert priv["low"] == pytest.approx(v["ads_low"] * 0.95, abs=2)
    assert priv["high"] == pytest.approx(v["ads_high"] * 0.95, abs=2)
    # trade-in and instant-buyer factors over the asking median are untouched
    assert trade["value"] == pytest.approx(v["ads_median"] * 0.82, abs=2)
    assert inst["value"] == pytest.approx(v["ads_median"] * 0.79, abs=2)
    # the gap follows the new private net
    assert v["gap_private_vs_dealer"] == priv["net"] - trade["net"]
    # the prior text states the applied factor (no silent contradiction)
    assert any("95%" in p and "fechamento" in p for p in v["priors_used"])


def test_d2_family_basis(toro_ads):
    v = median.value_used_median(TORO, 2022, 50000, "MG")
    _assert_realization_relations(v)


def test_d2_version_basis(toro_ads):
    v = median.value_used_median(TORO, 2022, 50000, "MG", version_level="intermediaria")
    assert not v["model"]["version_mixed"]  # the Freedom-only sample
    _assert_realization_relations(v)


def test_d2_endpoint_median_mode(client, toro_ads, monkeypatch):
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    monkeypatch.setattr("app.valuation.fipe_ref.get_reference", lambda b, m, y: None)
    r = client.post("/api/used/valuation",
                    json={"family_id": TORO, "model_year": 2022, "km": 50000, "uf": "MG"})
    assert r.status_code == 200
    _assert_realization_relations(r.json())


def _simulate(client, slug, trade_mut=None, prof_mut=None):
    prof = copy.deepcopy(next(p for s, _, p, _ in G.PERSONAS if s == slug))
    trade = copy.deepcopy(next(t for s, _, _, t in G.PERSONAS if s == slug))
    if trade_mut:
        trade_mut(trade)
    if slug == "eduardo":
        prof = dict(prof, comb="eletrificado")
    if prof_mut:
        prof_mut(prof)
    r = client.post("/api/simulate", json={"p": prof, "car": None, "u": trade,
                                           "f": G.F, "c": G.C, "q": None, "comparar": []})
    assert r.status_code == 200, r.text[:300]
    return r.json()


def test_d1_plan_anchors_on_tradein_by_default(client):
    j = _simulate(client, "bianca")
    u, f = j["used"], j["finance"]
    assert u["chosen"] == "dealer_tradein"
    assert f["trade_net"] == u["channels"]["dealer_tradein"]["net"]
    # the private scenario always rides along, at the plan's own term
    cp = f["cenario_particular"]
    assert cp is not None
    assert cp["liquido"] == u["channels"]["private_sale"]["net"]
    assert cp["diferenca_vs_troca"] == cp["liquido"] - f["trade_net"]
    chosen = next(o for o in f["options"] if o["id"] == f["chosen"])
    assert cp["prazo"] == chosen["n"] and cp["modalidade"] == chosen["id"]
    if chosen["n"]:
        assert cp["parcela"] is not None and cp["parcela"] < chosen["parc"]
        assert cp["fecha_a_vista"] is False
    else:
        assert cp["fecha_a_vista"] is True


def test_d1_cash_plan_scenario_names_the_surplus(client):
    # Constructed cash case (persona outcomes are state-sensitive; the
    # relations are not): enough cash that the plan closes a vista under
    # the trade-in anchor, with Bianca's valued trade-in.
    def rich(prof):
        prof["cash"] = 500000
    j = _simulate(client, "bianca", prof_mut=rich)
    f = j["finance"]
    assert f["chosen"] == "vista"
    cp = f["cenario_particular"]
    assert cp is not None and cp["fecha_a_vista"] is True and cp["parcela"] is None
    # selling privately leaves MORE cash left over than the trade-in plan,
    # by exactly the private x trade-in net difference
    assert cp["sobra_a_vista"] > f["sobra"]
    assert cp["sobra_a_vista"] - f["sobra"] == pytest.approx(cp["diferenca_vs_troca"], abs=2)


def test_d1_debt_case_anchors_on_net_tradein(client):
    j = _simulate(client, "anderson")  # saldo devedor de R$ 15.000 no usado
    u, f = j["used"], j["finance"]
    trade = u["channels"]["dealer_tradein"]
    assert trade["net"] == trade["value"] - 15000  # bruto -> saldo nomeado -> liquido
    assert u["chosen"] == "dealer_tradein"
    assert f["trade_net"] == trade["net"]
    cp = f["cenario_particular"]
    assert cp is not None and cp["liquido"] == u["channels"]["private_sale"]["net"]


def test_d1_no_tradein_no_scenario(client):
    j = _simulate(client, "rafael")
    assert j["finance"]["cenario_particular"] is None
    assert j["finance"]["trade_net"] == 0


def test_d1_deliberate_private_choice_still_rules(client):
    def choose_private(t):
        t["canal"] = "private_sale"
    j = _simulate(client, "bianca", choose_private)
    u, f = j["used"], j["finance"]
    assert u["chosen"] == "private_sale"
    assert f["trade_net"] == u["channels"]["private_sale"]["net"]
    # the plan already IS the private scenario: no duplicate line
    assert f["cenario_particular"] is None


def test_d1_agent_uses_the_same_anchor(client):
    from app import agent
    from app.main import DEFAULT_STATE, _used_from_state
    st = copy.deepcopy(DEFAULT_STATE)
    prof = next(p for s, _, p, _ in G.PERSONAS if s == "bianca")
    trade = copy.deepcopy(next(t for s, _, _, t in G.PERSONAS if s == "bianca"))
    st["p"].update(prof)
    st["u"].update(trade)
    st["f"].update(G.F)
    st["c"].update(G.C)
    used = _used_from_state(copy.deepcopy(st))
    assert agent._with_trade(st)["_trade_net"] == used["channels"]["dealer_tradein"]["net"]
    out = agent.t_simular(st, {})
    assert out["usado_entra_no_plano_como"] == "dealer_tradein"
    assert out["usado_no_bolso"] == used["channels"]["dealer_tradein"]["net"]
    scen = out["vender_por_conta_propria"]
    assert scen is not None
    assert scen["liquido_no_bolso"] == used["channels"]["private_sale"]["net"]
    assert scen["parcela_cairia_para"] is not None
