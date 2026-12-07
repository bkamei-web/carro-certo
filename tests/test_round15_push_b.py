"""Round-15 push B (phase 2): explain the budget on screen (5), quantify the Uber Comfort gain
and the 48x rule for #1 (6), answer "how much down payment for the 48x to fit" + the Renata PHEV
question (9), and review the ranking reorder after the budget/score change (10).

States are the round-14 persona payloads (rodada14_run.py). The local test DB is the synthetic
bootstrap, so absolute live numbers (trade values, dep rates) differ — the tests assert the
mechanism and the relations, not live prices.
"""
import os
import tempfile

# Like tests/test_round15_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing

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


def _irene():
    return _p(comprador="rural", vd=21.5, cidade="Cascavel", uf="PR", reg="interior", uso="terra", kmMes=1500,
              pessoas=2, corp=["picape", "picapem"], orc=200000, parcMax=3500, renda=14000, cash=40000, idade=58)


def _anderson():
    return _p(cidade="Rio de Janeiro", uf="RJ", uso="cidade", kmMes=6000, pessoas=1, corp=["sedan", "hatch"],
              orc=125000, parcMax=2200, renda=7000, cash=10000, idade=34, garagem=False, app=True)


def _rafael():
    return _p(cidade="São Paulo", uf="SP", uso="cidade", kmMes=1000, pessoas=1, corp=["hatch", "suv"],
              orc=120000, parcMax=2200, renda=9000, cash=20000, idade=30)


def _renata():
    return _p(cidade="Goiânia", uf="GO", kmMes=1800, pessoas=5, sete=True, corp=["minivan", "suvg"],
              orc=230000, parcMax=4000, renda=25000, cash=40000, idade=42)


def _jose():
    return _p(cidade="Fortaleza", uf="CE", pessoas=2, corp=["sedan", "suv", "suvm"], orc=160000,
              parcMax=1500, renda=11000, cash=60000, idade=67)


# ---------- item 5: explain the budget on screen ----------

def test_orc_explicacao_affordability_branch(client):
    """A car over orc but inside the affordability ceiling explains itself instead of appearing
    in silence: crafted state (orc R$ 90 mil, R$ 50 mil cash, parcMax R$ 2.000) puts the HB20
    Comfort (R$ 96.140) over the cap with a ceiling of ~R$ 125.866."""
    mech = _p(corp=["hatch"], cambio="indif", orc=90000, parcMax=2000, renda=10000, cash=50000, idade=40)
    r = _sim(mech, dict(_U_NONE))
    hb = next(x for x in r["recs"] if x["id"] == "hy-hb20-comfort")
    assert hb["preco_efetivo"] == pytest.approx(96140)
    assert hb["orc_explicacao"] is not None
    assert "R$ 6.140" in hb["orc_explicacao"] and "teto de R$ 90.000" in hb["orc_explicacao"]
    assert "72x" in hb["orc_explicacao"] and "R$ 50.000" in hb["orc_explicacao"]
    assert hb["orc_explicacao"] in hb["warn"]  # visible on the card, not only in the field
    # a car under the cap carries no explanation
    kwid = next(x for x in r["recs"] if x["id"] == "rn-kwid-zen")
    assert kwid["orc_explicacao"] is None


def test_orc_explicacao_discount_branch_irene(client):
    """Irene's Toro Volcano: list R$ 220.490 is over her R$ 200 mil cap, but the 18% producer
    discount brings the effective price to R$ 180.802 — the card says the discount is the reason."""
    r = _sim(_irene(), _u("fiat-strada", 2016, 80000))
    toro = next(x for x in r["recs"] if x["model"] == "Toro" and "Volcano" in x["version"])
    assert toro["price"] == pytest.approx(220490)
    assert toro["preco_efetivo"] == pytest.approx(220490 * (1 - .18))
    assert toro["orc_explicacao"] is not None
    assert "R$ 220.490" in toro["orc_explicacao"] and "teto de R$ 200.000" in toro["orc_explicacao"]
    assert "18%" in toro["orc_explicacao"] and "R$ 180.802" in toro["orc_explicacao"]


def test_orc_explicacao_absent_when_over_limite(client):
    """Boundary: when the car is over the affordability ceiling too, it gets the budget cut
    (not the explanation) — Josefa's HB20 locally, where the trade-in values less."""
    josefa = _p(cidade="Caruaru", uf="PE", reg="interior", pessoas=5, corp=["hatch"], cambio="manual",
                orc=90000, parcMax=1400, renda=6500, cash=8000, idade=45)
    r = _sim(josefa, _u("vw-gol", 2016, 145000))
    hb = next(x for x in r["recs"] if x["id"] == "hy-hb20-comfort")
    assert hb["orc_explicacao"] is None
    assert any(a["motivo"].startswith("Custa ") and "limite de R$ 90.000" in a["motivo"]
               for a in hb["explain"]["adjustments"])


# ---------- item 6: Comfort gain + #1 must fit 48x ----------

def test_comfort_gain_anderson(client):
    """Anderson (6.000 km/mês, Rio): the Comfort gain is quantified in R$/month as a labeled
    estimate — premium ~25% (Uber: 1,3x), base ~R$ 11.209/mês of X gross, 1 in 3 trips Comfort
    (hypothesis, shown as such). Best Comfort car in the ranking is the Onix Plus."""
    r = _sim(_anderson(), _u("gm-onixplus", 2021, 300000, saldo=15000))
    c = r["comfort"]
    assert c is not None
    assert "Onix Plus" in c["carro"] and c["elegivel"] is True
    assert c["premio_pct"] == 25 and c["premio_faixa_pct"] == [20, 30]
    assert c["faturamento_x_mes"] == pytest.approx(8220 * 6000 / 4400, abs=2)
    assert c["ganho_mes"] == pytest.approx(11209 * .25 / 3, abs=2)
    assert c["ganho_faixa_mes"][0] < c["ganho_mes"] < c["ganho_faixa_mes"][1]
    assert c["estimativa"] is True and "hipótese" in c["parcela_comfort"]
    assert "1,3x" in c["texto"] and "R$" in c["texto"]
    # the chosen car's own rental block carries the same gain when it is Comfort-eligible
    assert r["aluguel_app"]["comfort"] is not None


def test_comfort_gain_zero_for_non_comfort_car(client):
    """The HB20 Platinum (Anderson's round-14 #1) is not Comfort-eligible: its own gain is zero,
    while the potential with a Comfort car is still shown."""
    from app import rental
    st = {"p": _anderson(), "c": dict(_C), "f": dict(_F)}
    g = rental.comfort_gain(pricing.car_by_id("hy-hb20-platinum"), st)
    assert g["elegivel"] is False and g["ganho_mes"] == 0 and g["ganho_potencial_mes"] > 0
    g2 = rental.comfort_gain(pricing.car_by_id("gm-onixplus-lt"), st)
    assert g2["elegivel"] is True and g2["ganho_mes"] == g2["ganho_potencial_mes"] > 0


def test_prazo_primeiro_names_the_term(client):
    """The #1 rule names the term it needs instead of silently ranking a car whose 48x does
    not fit. Pinned with a crafted no-trade state (orc R$ 200 mil, parcMax R$ 1.400, R$ 10 mil
    cash): no car's 48x fits at either rate the suite can leave behind — the market rate
    (~1,96%/mês: cheapest financed 48x, the Kwid, is R$ 2.111) or the mocked Banco Central
    snapshot test_rates.py stores in the shared DB (Banco RCI 1,01%/mês: Kwid 48x R$ 1.722)
    — so prazo_primeiro must fire and melhor_48x is None. Anderson/Rafael are kept only as
    consistency checks: their #1 is NOT stable in-suite, because that same snapshot gives
    their cars the captive-bank rate (Banco GM 1,17%/mês) and in the full suite Anderson's
    top car fits 48x, so prazo_primeiro is None there. Their numbers are verified live
    instead (see docs/rodada15-fase2.md). Round 18, item 9: the top car now keeps its
    score when a longer term fits (the .90 cut is gone), so for Anderson/Rafael the
    note may now NAME a near-tie 48x-fitting car (melhor_48x) instead of the top car
    passing it — the branch below accepts either."""
    st = _p(corp=["hatch", "sedan"], cambio="indif", orc=200000, parcMax=1400, renda=20000, cash=10000, idade=40)
    r = _sim(st, dict(_U_NONE))
    pp = r["prazo_primeiro"]
    assert pp is not None
    assert pp["prazo"] is None or pp["prazo"] > 48  # no term fits, or only a longer one does
    assert pp["melhor_48x"] is None  # no car at all fits 48x at this limit
    assert "48x" in pp["texto"] and ("72x" in pp["texto"] or "nem em 72x" in pp["texto"])
    for prof, trade in ((_anderson(), _u("gm-onixplus", 2021, 300000, saldo=15000)), (_rafael(), dict(_U_NONE))):
        r = _sim(prof, trade)
        top = r["recs"][0]
        pp = r["prazo_primeiro"]
        if top["parc_est"] > prof["parcMax"]:
            assert pp is not None, prof["cidade"]
            assert pp["prazo_atual"] == 48 and "48x" in pp["texto"]
            assert pp["prazo"] is None or pp["prazo"] > 48
            # Round 18, item 9: the top car now keeps its score when a longer
            # term fits (the .90 cut is gone), so a near-tie car that fits
            # 48x may now be NAMED here instead of passing the top car —
            # melhor_48x is that car (within 10 points, fits 48x), or None
            # when no near-tie car does. Either way the note names the term.
            best48 = pp["melhor_48x"]
            if best48 is not None:
                by_id = {x["id"]: x for x in r["recs"]}
                assert by_id[best48["id"]]["score"] >= top["score"] - 10
                assert (by_id[best48["id"]].get("prazo_cabe") or 99) <= 48
                assert best48["nome"] in pp["texto"]
            else:
                assert "Nenhum carro" in pp["texto"]
        else:  # the top car fits the chosen term: there is nothing to explain
            assert pp is None, prof["cidade"]
        # the displayed scores still order the list
        scores = [x["score"] for x in r["recs"][:10]]
        assert scores == sorted(scores, reverse=True)


def test_48x_miss_costs_real_points(client):
    """Round 18, item 9 — REPLACES the round-15 item 6b pin below (a 48x miss
    cost factor .90, ~7 points on the Kwid, when a longer term fit): the
    installment is now scored at the term the buyer will actually use. Same
    crafted state — no trade-in, parcMax R$ 1.400, below the Kwid's 48x at
    either rate the suite can leave behind (R$ 2.111 at the market rate,
    R$ 1.722 with the mocked Banco Central snapshot from test_rates.py).
    Which branch fires depends on the rate the suite leaves behind: with the
    snapshot the 72x (R$ 1.281) fits, so the miss costs no points — but the
    48x gap stays visible as a warning; at the market rate no term fits, so
    it still costs real points. The old assertion (always <= -4) is kept
    only for the no-term-fits branch."""
    st = _p(corp=["hatch", "sedan"], cambio="indif", orc=200000, parcMax=1400, renda=20000, cash=10000, idade=40)
    r = _sim(st, dict(_U_NONE))
    kw = next(x for x in r["recs"] if x["id"] == "rn-kwid-zen")
    assert kw["parc_est"] > 1400
    adj = [a for a in kw["explain"]["adjustments"] if a["motivo"].startswith("Parcela estimada")]
    assert adj
    assert any("em 48x passa" in w for w in kw["warn"])  # the 48x gap stays visible either way
    if kw.get("prazo_cabe") and kw["prazo_cabe"] > 48:  # a longer term fits: no points
        assert adj[0]["pontos"] == 0
    else:  # no term fits at all: still costs real points
        assert kw.get("prazo_cabe") is None
        assert adj[0]["pontos"] <= -4


# ---------- item 9: destravar + Renata PHEV ----------

def test_destravar_answers_48x_down_payment_rafael(client):
    """Rafael: the 60x/72x fit, so destravar used to come back empty. Now it answers how much
    more down payment makes the 48x fit — the `extra` figure the payment step uses."""
    r = _sim(_rafael(), dict(_U_NONE))
    d = r["destravar"]
    assert d is not None
    assert "48x" in d["texto"]
    entrada = [o for o in d["opcoes"] if o["tipo"] == "entrada"]
    assert entrada and entrada[0]["extra"] > 0
    assert "48x" in entrada[0]["texto"] and "R$ 2.200" in entrada[0]["texto"]
    # the longer-term options are still there
    assert any(o["tipo"] == "prazo" for o in d["opcoes"])


def test_destravar_none_when_chosen_term_fits(client):
    """No 48x question, no destravar: Camila's top cars fit 48x, so the block stays empty."""
    camila = _p(cidade="Belo Horizonte", uf="MG", uso="cidade", kmMes=1200, pessoas=3, corp=["suv"],
                orc=165000, parcMax=2800, renda=16000, cash=30000, idade=38)
    r = _sim(camila, _u("hy-hb20", 2020, 70000))
    assert r["destravar"] is None


def test_versoes_phev_pays_off_answer_renata(client):
    """Renata: the PHEV vs Pro comparison answers 'does it pay off' in R$/month and payback
    months — and, because she has a garage but no charger yet, shows the with-home-charging
    scenario too (the no-charging math prices the PHEV as if it almost never charged)."""
    r = _sim(_renata(), _u("gm-spin", 2019, 90000), car="chery-tiggo8-pro")
    v = r["versoes"]
    assert v["base"] == "Pro 1.6 Turbo 7 lugares"
    phev = next(o for o in v["opcoes"] if o["id"] == "chery-tiggo8-phev")
    assert phev["dif_preco"] == pytest.approx(40000)
    assert phev["dif_combustivel_mes"] < 0 and phev["meses_para_pagar"] is not None
    assert phev["meses_para_pagar"] > 12 * 4  # does not pay off in her 4-year horizon
    assert "economiza R$" in v["conclusao"] and "não se paga em 4 anos" in v["conclusao"]
    # with home charging the saving grows and the payback shortens
    assert phev["dif_combustivel_mes_com_recarga"] < phev["dif_combustivel_mes"]
    assert phev["meses_para_pagar_com_recarga"] < phev["meses_para_pagar"]
    assert "Com recarga em casa" in v["conclusao"] and "Com recarga em casa" in phev["com_recarga_texto"]
    assert "sem contar o custo de instalar a tomada" in phev["com_recarga_texto"]


# ---------- item 10: ranking reorder review ----------

def test_jose_city_back_on_top_one_class_cut(client):
    """Sr. José: the City's own score rose 87 -> 88 between rounds, yet the Tiggo 7 took #1 on
    a single -11 cut ('categoria abaixo', factor .87) that only fired in round 14 because the
    gate switched from orc to the wider affordability ceiling. One class down now costs ~4
    points (.95), so the City — better on his priorities — is back ahead of the Tiggo 7."""
    r = _sim(_jose(), _u("tyt-corolla", 2016, 80000))
    city = next(x for x in r["recs"] if x["id"] == "honda-city-ex")
    tiggo = next(x for x in r["recs"] if x["id"] == "chery-tiggo7-sport")
    cut = next(a for a in city["explain"]["adjustments"] if "categoria abaixo do seu carro atual" in a["motivo"])
    assert cut["pontos"] == -4  # .95 on a ~87 base, not the old -11
    assert city["score"] > tiggo["score"]
    assert city["score"] == max(x["score"] for x in r["recs"])


def test_two_class_cut_keeps_full_weight_marcos(client):
    """Marcos: the EX2 minicar is TWO classes below his Tucson, so it keeps the full .87 cut
    (~-10 points) and stays below the King — the gap scaling does not promote minicars."""
    marcos = _p(cidade="Brasília", uf="DF", corp=["suv", "suvm", "sedan", "hatch"], comb="eletrificado",
                recarga=True, orc=260000, parcMax=5000, renda=38000, cash=80000, idade=45)
    r = _sim(marcos, _u("hy-tucson", 2020, 60000))
    ex2 = next(x for x in r["recs"] if x["model"] == "EX2")
    king = next(x for x in r["recs"] if x["model"] == "King")
    cut = next(a for a in ex2["explain"]["adjustments"] if "categoria abaixo do seu carro atual" in a["motivo"])
    assert cut["pontos"] == -10  # .87 on a ~80 base
    assert ex2["score"] < king["score"]
    assert r["recs"][0]["model"] == "King"


def test_paulo_tcros_below_tiggo7_after_sense_demotion(client):
    """Dr. Paulo: the one-class rule still gives the T-Cross only a -4 cut for being
    one class below his Compass — the cut no longer suppresses the better match on
    priorities (T-Cross base 86 vs Tiggo 7 base 77). But round-17 item 4 now ALSO
    demotes the T-Cross Sense for him (CNPJ with a trade-in a category above), so
    the Tiggo 7 leads instead of the T-Cross. The -4 cut assertion is the
    round-15 item-10 guard and is unchanged; only the order flipped, deliberately,
    under the item-4 decision. (Was test_paulo_tcros_passes_tiggo7_on_priorities.)"""
    paulo = _p(comprador="cnpj", regime="presumido", cidade="Curitiba", uf="PR", kmMes=1100,
               corp=["suvm", "suv"], orc=240000, parcMax=5000, renda=30000, cash=80000, idade=47)
    r = _sim(paulo, _u("jeep-compass", 2021, 50000))
    tcross = next(x for x in r["recs"] if x["id"] == "vw-tcross-sense")
    tiggo = next(x for x in r["recs"] if x["id"] == "chery-tiggo7-sport")
    cut = next(a for a in tcross["explain"]["adjustments"] if "categoria abaixo do seu carro atual" in a["motivo"])
    assert cut["pontos"] == -4
    assert any("frota/PcD" in a["motivo"] for a in tcross["explain"]["adjustments"])
    assert tcross["score"] < tiggo["score"]
    scores = [x["score"] for x in r["recs"][:10]]
    assert scores == sorted(scores, reverse=True)
