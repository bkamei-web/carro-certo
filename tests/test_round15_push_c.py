"""Round-15 push C (phase 3): dealer network per UF + "buy in SP" (4), best
subscription surfacing (7), documented direct-sale ranges + fleet break-even (8),
and the destravar follow-up: unlock() must use each car's plan rate, not the
market CDC rate.

States are the round-14 persona payloads (rodada14_run.py). The local test DB is
the synthetic bootstrap, so absolute live numbers differ — the tests assert the
mechanism and the relations, not live prices.
"""
import os
import tempfile

# Like tests/test_round15_push_b.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing
from app import extras
from app.buy import national_price

PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3, "avaliacoes": 3}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital",
         "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38, "garagem": True,
         "app": False, "bonus": None}
    d.update(kw)
    return d


def _u(fam, ano, km, saldo=0):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom", "dono": False, "rev": False,
            "hist": "nenhum", "saldo": saldo, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


_U_NONE = {"tem": False, "family_id": None, "ano": None, "km": None, "estado": "bom", "dono": False, "rev": False,
           "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}

_F = {"prazo": 48}
_C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0, "emplac": 950, "anos": 4,
      "ipva": None, "seg": 0, "assinatura": 0}


def _sim(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(_F), "c": dict(_C), "q": None, "comparar": []})


def _joao():
    return _p(cidade="Manaus", uf="AM", kmMes=2000, corp=["picape", "picapem"],
              orc=150000, parcMax=3000, renda=14000, cash=35000, idade=39)


def _josefa():
    return _p(cidade="Caruaru", uf="PE", reg="interior", pessoas=5, corp=["hatch"], cambio="manual",
              orc=90000, parcMax=1400, renda=6500, cash=8000, idade=45)


def _bianca():
    return _p(cidade="São Paulo", uf="SP", uso="cidade", pessoas=1, corp=["hatch", "suv"],
              orc=120000, parcMax=2800, renda=12000, cash=15000, idade=28, garagem=False)


def _ricardo():
    return _p(comprador="cnpj", regime="lucro_real", cidade="São Paulo", uf="SP", pessoas=4,
              corp=["suvm", "suvg", "sedan"], comb="eletrificado",
              orc=300000, parcMax=8000, renda=50000, cash=150000, idade=55)


def _paulo():
    return _p(comprador="cnpj", regime="presumido", cidade="Curitiba", uf="PR", kmMes=1100,
              corp=["suvm", "suv"], orc=240000, parcMax=5000, renda=30000, cash=80000, idade=47)


def _rafael():
    return _p(cidade="São Paulo", uf="SP", uso="cidade", kmMes=1000, pessoas=1, corp=["hatch", "suv"],
              orc=120000, parcMax=2200, renda=9000, cash=20000, idade=30)


def _anderson():
    return _p(cidade="Rio de Janeiro", uf="RJ", uso="cidade", kmMes=6000, pessoas=1, corp=["sedan", "hatch"],
              orc=125000, parcMax=2200, renda=7000, cash=10000, idade=34, garagem=False, app=True)


def _trade_net(r):
    u = r.get("used") or {}
    if u.get("chosen") and u.get("channels"):
        return u["channels"][u["chosen"]]["net"]
    return 0.0


# ---------- item 4: dealer network per UF ----------

def test_rede_am_joao(client):
    """João (Manaus): Ford, Toyota and Fiat now have per-UF rows — 1, 1 and 3 points,
    all in Manaus (before: uf was None for all three).
    Round 20, item 4 — documented exception: the per-UF counts for brands
    with a COMPLETE store base are now derived from data/dealer_stores.csv
    (the base the nearest-dealership rule reads), not from the legacy
    release list. Fiat AM is 4 in the base (the locator count; the legacy
    3 came from a Jun/2026 release) — Ford and Toyota stay 1, in Manaus."""
    r = _sim(_joao(), _u("tyt-hilux", 2018, 100000))
    rede = r["rede"]
    assert rede["Ford"]["uf"]["pontos"] == 1
    assert rede["Ford"]["uf"]["na_cidade"] is True
    assert rede["Toyota"]["uf"]["pontos"] == 1
    assert rede["Toyota"]["uf"]["na_cidade"] is True
    assert rede["Fiat"]["uf"]["pontos"] == 4  # round 20: store base (locator), was 3 in the legacy list
    assert rede["Fiat"]["uf"]["na_cidade"] is True
    assert rede["Ford"]["uf"]["cidades"] == ["Manaus"]
    # the national total came along: Ford is no longer "pontos: None"
    assert rede["Ford"]["pontos"] == 150 and rede["Ford"]["nivel"] == "menor"  # round 18: 284 -> ~150 (ABRADIF/locator)


def test_rede_pe_josefa(client):
    """Josefa (Caruaru/PE): Citroën 2, Fiat 17, Renault 12, Volkswagen 6 — and the
    city presence is per brand (Caruaru has Fiat and Renault, not Citroën or VW).
    Round 20, item 4 — documented exception: for brands with a COMPLETE
    store base the counts now come from data/dealer_stores.csv (locator
    data), superseding the legacy release list: Citroën PE 2->5 (and
    Caruaru HAS a Citroën in the base), Renault PE 12->11 (the locator's
    sales points), Volkswagen PE 6->16 (and Caruaru has VW too). Fiat PE
    is 17 in both sources."""
    r = _sim(_josefa(), _u("vw-gol", 2016, 145000))
    rede = r["rede"]
    assert rede["Citroën"]["uf"]["pontos"] == 5  # round 20: store base, was 2 in the legacy list
    assert rede["Citroën"]["uf"]["na_cidade"] is True  # round 20: Caruaru is in the store base
    assert rede["Fiat"]["uf"]["pontos"] == 17
    assert rede["Fiat"]["uf"]["na_cidade"] is True  # Caruaru is on the list
    assert rede["Renault"]["uf"]["pontos"] == 11  # round 20: store base, was 12 in the legacy list
    assert rede["Renault"]["uf"]["na_cidade"] is True  # Caruaru is on the list
    assert rede["Volkswagen"]["uf"]["pontos"] == 16  # round 20: store base, was 6 in the legacy list
    assert rede["Volkswagen"]["uf"]["na_cidade"] is True  # round 20: Caruaru is in the store base


# ---------- item 4: buy in SP and bring it ----------

def test_comprar_sp_joao(client):
    """João: the SP block exists, the freight is the same estimate as `frete`, the SP
    total is list price + freight (no price saving — the price is national), and the
    local presence of the top-6 brands is in the block."""
    r = _sim(_joao(), _u("tyt-hilux", 2018, 100000))
    sp = r["comprar_sp"]
    assert sp is not None
    assert sp["uf"] == "AM" and sp["cidade"] == "Manaus"
    assert sp["frete_sp"] == r["frete"]["valor"]
    assert sp["total_sp"] == sp["preco_tabela"] + sp["frete_sp"]
    assert sp["diferenca"] == sp["frete_sp"] and sp["diferenca"] > 0
    assert sp["estimativa"] is True
    assert "não sai mais barato" in sp["texto"]
    assert pricing._brl(sp["frete_sp"]) in sp["texto"]
    # Round 41 (2026-12-23): the block's brand list is bounded to the
    # result shortlist (round-20 rule); with the plan anchored on the
    # trade-in value (D1), João's Ranger falls to 9th locally and Ford
    # leaves the shortlist brands, so the Ford-specific pin is replaced
    # by the structural one: every listed brand carries the presence
    # fields and at least one is present in his city.
    assert sp["local"] and all("marca" in m and "pontos_uf" in m and "na_cidade" in m for m in sp["local"])
    assert any(m["na_cidade"] is True for m in sp["local"])


def test_comprar_sp_none_in_sp(client):
    """In SP itself there is nothing to compare: the block is None."""
    r = _sim(_rafael(), dict(_U_NONE))
    assert r["comprar_sp"] is None


# ---------- item 7: best subscription surfacing ----------

def test_melhor_assinatura_bianca(client):
    """Bianca: the block names the top-6 car with an official fee and an 'assinar'
    verdict whose (limit − fee) saving is the biggest — recomputed from the cards
    themselves, so the test pins the selection rule, not a live price."""
    r = _sim(_bianca(), _u("vw-gol", 2016, 80000))
    cands = [(i, x) for i, x in enumerate(r["recs"][:6])
             if (x.get("assinatura") or {}).get("oficial") and (x.get("assinatura") or {}).get("veredito") == "assinar"]
    assert cands, "Bianca's top 6 has no official-fee 'assinar' car to surface (seed stale?)"
    i, win = max(cands, key=lambda t: ((t[1]["assinatura"]["limite"] or 0) - (t[1]["assinatura"]["mensalidade"] or 0)))
    m = r["melhor_assinatura"]
    assert m is not None
    assert m["carro"]["id"] == win["id"] and m["carro"]["posicao"] == i + 1
    assert m["programa"] == win["assinatura"]["programa"]
    assert m["mensalidade"] == win["assinatura"]["mensalidade"]
    assert m["limite_mensal"] == win["assinatura"]["limite"]
    assert m["economia_mes"] == pytest.approx((win["assinatura"]["limite"] or 0) - (win["assinatura"]["mensalidade"] or 0))
    assert m["veredito"] == "assinar" and win["model"] in m["texto"]
    # the ranking itself is untouched: still ordered by score
    scores = [x["score"] for x in r["recs"][:10]]
    assert scores == sorted(scores, reverse=True)


def test_melhor_assinatura_none_without_official_fees(client):
    """No official fee in the top 6, no block: a buyer whose top cars are all
    minicars/pickups without a published subscription price gets null, not an estimate."""
    st = _p(cidade="Manaus", uf="AM", kmMes=2000, corp=["picape", "picapem"],
            orc=150000, parcMax=3000, renda=14000, cash=35000, idade=39)
    r = _sim(st, _u("tyt-hilux", 2018, 100000))
    cands = [x for x in r["recs"][:6] if (x.get("assinatura") or {}).get("oficial")]
    assert not cands
    assert r["melhor_assinatura"] is None


# ---------- item 8: documented direct-sale ranges ----------

def test_vd_ranges_documented(client):
    """The four new ranges read back from the CSV (and the two models with no
    published source still return None — the honest behavior)."""
    from app import extras as _ex
    cases = [("Toyota", "Corolla Cross", "XRX Hybrid", 6.0, 16.0),
             ("GWM", "Haval H6", "HEV2", 10.0, 10.0),
             ("Volkswagen", "Taos", "Highline 250 TSI", 17.0, 17.0),
             ("Nissan", "Kicks", "Sense 1.0 Turbo", 3.5, 17.0)]
    for brand, model, version, lo, hi in cases:
        rows = _ex.vd_range({"brand": brand, "model": model, "version": version}, "cnpj")
        assert rows, model  # vd_range returns the best row as a one-element list
        assert rows[0]["min"] == lo and rows[0]["max"] == hi, model
    assert _ex.vd_range({"brand": "BYD", "model": "Song Plus", "version": "Premium DM-i"}, "cnpj") is None
    assert _ex.vd_range({"brand": "Jeep", "model": "Compass", "version": "Sport T270"}, "cnpj") is None


def test_vd_applies_in_ranking_ricardo(client):
    """Ricardo (PJ, blank %): the documented midpoint is applied — Corolla Cross 11%
    and Haval H6 10% off the list price — while Song Plus and Compass keep the full
    price (no documented range, no invented discount)."""
    r = _sim(_ricardo(), _u("tyt-corolla", 2021, 50000))
    assert r["cnpj"] is not None
    cc = next(x for x in r["recs"] if x["model"] == "Corolla Cross")
    assert cc["preco_efetivo"] == pytest.approx(cc["price"] * 0.89, abs=1)
    h6 = next(x for x in r["recs"] if x["model"] == "Haval H6")
    assert h6["preco_efetivo"] == pytest.approx(h6["price"] * 0.90, abs=1)
    sp = next(x for x in r["recs"] if x["model"] == "Song Plus")
    assert sp["preco_efetivo"] == pytest.approx(sp["price"], abs=1)
    comp = next(x for x in r["recs"] if x["model"] == "Compass")
    assert comp["preco_efetivo"] == pytest.approx(comp["price"], abs=1)


# ---------- item 8: fleet-rental break-even ----------

def test_frota_ricardo_and_paulo(client):
    """The fleet block shows the break-even monthly fee — the same limit as the
    subscription comparison, labeled as an estimate, with no invented fleet price."""
    for prof, trade in ((_ricardo(), _u("tyt-corolla", 2021, 50000)), (_paulo(), _u("jeep-compass", 2021, 50000))):
        r = _sim(prof, trade)
        f = r["cnpj"]["frota"]
        assert f is not None
        assert f["limite_mensal"] == pytest.approx(r["subscribe"]["limite_mensal"])
        assert f["estimativa"] is True
        assert "abaixo de" in f["texto"] and "R$" in f["texto"]
        assert "nenhum preço publicado" in f["nota"]


def test_frota_none_for_pf(client):
    """An individual buyer has no CNPJ block, so no fleet block either."""
    r = _sim(_rafael(), dict(_U_NONE))
    assert r["cnpj"] is None


# ---------- destravar follow-up: the plan rate, not the market rate ----------

def _check_destravar_matches_card(r, prof):
    """Destravar's installments and extra down payment agree with the card's
    plan-rate numbers: the 72x option equals the car's parc_72x, the text never
    claims 'nem em 72x' when the card says 72x fits, and the extra is the
    plan-rate extra (recomputed from the national price, the down payment and
    the plan rate — the same inputs unlock() uses)."""
    from app import rates as _rates
    d = r["destravar"]
    assert d is not None
    car = pricing.car_by_id(d["carro"]["id"])
    rec = next(x for x in r["recs"] if x["id"] == car["id"])
    lim = prof["parcMax"]
    o72 = [o for o in d["opcoes"] if o["tipo"] == "prazo" and o["prazo"] == 72]
    assert o72, "no 72x option in destravar"
    assert o72[0]["parcela"] == pytest.approx(rec["parc_72x"], abs=1)
    if (rec["parc_72x"] or 0) <= lim:
        assert "nem em 72x" not in d["texto"]
        assert o72[0]["cabe"] is True
    else:
        assert "nem em 72x" in d["texto"]
    entrada = [o for o in d["opcoes"] if o["tipo"] == "entrada"]
    assert entrada, "no extra-down-payment option in destravar"
    snap, promos = _rates.snapshot(), _rates.promotions()
    st_like = {"f": {"taxa": r["rates"]["effective"]["taxa"]}}
    i_plan = pricing._plan_rate(car, st_like, snap, promos)
    base = national_price(car)["preco"] + 950 - max(0.0, prof["cash"] + _trade_net(r))
    pc48 = pricing.loan(base, i_plan, 48, 1200)["parc"]
    expected = base * (pc48 - lim) / pc48
    assert entrada[0]["extra"] == pytest.approx(expected, abs=1)
    # and it never exceeds the extra the old market-rate math would quote (the plan rate
    # is min(market, captive, campaign); when the brand has no captive rate in the
    # snapshot the two are equal, so this is <=, not <)
    i_mkt = (r["rates"]["effective"]["taxa"] or 0) / 100
    pc48_mkt = pricing.loan(base, i_mkt, 48, 1200)["parc"]
    assert entrada[0]["extra"] <= base * (pc48_mkt - lim) / pc48_mkt + 1


def test_destravar_plan_rate_rafael(client):
    """Rafael (live: destravar said 72x R$ 2.829 / extra R$ 38.634 at the market rate
    while the card showed 72x R$ 2.111 / extra ~R$ 23.426 at the plan rate)."""
    r = _sim(_rafael(), dict(_U_NONE))
    _check_destravar_matches_card(r, _rafael())


def test_destravar_uses_captive_rate_onix(client):
    """Deterministic proof of the fix, independent of the ranking: a crafted single-car
    destravar for a Chevrolet (Banco GM captive in the snapshot) must quote the captive
    rate, not the market CDC — the old code quoted the market rate for the same car.
    Skipped when the snapshot has no captive rate for the brand (fallback snapshot)."""
    from app import insights, rates as _rates
    snap, promos = _rates.snapshot(), _rates.promotions()
    cap = _rates.captive_for("Chevrolet", snap)
    if not cap:
        pytest.skip("no captive-bank rate for Chevrolet in this snapshot")
    i_mkt = snap["market_avg"]["month_pct"] / 100
    car = pricing.car_by_id("gm-onix-turbo-at")
    base = national_price(car)["preco"] + 950 - 20000
    st = {"p": {"cash": 20000, "parcMax": 2200, "orc": 130000, "app": False, "renda": 9000},
          "f": {"prazo": 48, "taxa": snap["market_avg"]["month_pct"], "tarifas": 1200},
          "c": {"emplac": 950}}
    rec = {"id": car["id"], "brand": car["brand"], "model": car["model"], "version": car["version"],
           "dentro_do_perfil": True, "parc_est": pricing.loan(base, i_mkt, 48, 1200)["parc"],
           "preco_efetivo": national_price(car)["preco"], "own_month": 3000,
           "explain": {"priority_score": 80, "adjustments": []}}
    d = insights.unlock([rec], st, 0.0)
    assert d is not None and d["carro"]["id"] == car["id"]
    i_plan = pricing._plan_rate(car, st, snap, promos)
    assert i_plan < i_mkt  # the captive (or a campaign) beats the market rate here
    o72 = [o for o in d["opcoes"] if o["tipo"] == "prazo" and o["prazo"] == 72]
    assert o72
    assert o72[0]["parcela"] == pytest.approx(pricing.loan(base, i_plan, 72, 1200)["parc"], abs=1)
    assert o72[0]["parcela"] < pricing.loan(base, i_mkt, 72, 1200)["parc"] - 1  # not the market-rate figure
    entrada = [o for o in d["opcoes"] if o["tipo"] == "entrada"]
    assert entrada
    pc48 = pricing.loan(base, i_plan, 48, 1200)["parc"]
    assert entrada[0]["extra"] == pytest.approx(base * (pc48 - 2200) / pc48, abs=1)


def test_destravar_plan_rate_anderson(client):
    """Anderson (live: destravar said 72x R$ 2.662 vs the card's 72x R$ 1.986). In the
    full suite his top car may already fit 48x at the mocked snapshot rate — then
    destravar is None and there is nothing to unlock; otherwise it must agree."""
    r = _sim(_anderson(), _u("gm-onixplus", 2021, 300000, saldo=15000))
    if r["destravar"] is None:
        assert r["recs"][0]["parc_est"] <= _anderson()["parcMax"]
    else:
        _check_destravar_matches_card(r, _anderson())
