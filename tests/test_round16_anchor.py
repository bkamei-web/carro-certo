"""Round-16 item 11 — the preferred-product anchor ("o carro que você veio buscar").

The ranking must stop fighting the buyer's declared preference: /api/simulate now
returns `ancora` (the full anchor rec, with motivo/motivos) and `alternativas`
(2-3 entries with the signed R$/month difference vs the anchor's own_month), and
web/index.html renders the anchor card first, then "Vale olhar também", then the
unchanged ranking. When no preference can be derived from the payload, ancora is
null and alternativas is [] and recs are untouched (Breno's fallback rule).

Persona payloads are the round-15 ones (rodada14_run.py PERSONAS). Note the local
test DB is synthetic, so scores differ from production round 15 — the assertions
are on anchor identity, not on scores.
"""
import copy
import os
import tempfile

# Like tests/test_round15_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate, _anchor


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


F = {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None,
     "promoPrazo": None, "promoEnt": None, "cdi": None, "tarifas": 1200, "escolha": None}
C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0,
     "emplac": 950, "anos": 4, "ipva": None, "seg": 0, "assinatura": 0}
PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2,
      "desempenho": 1, "revenda": 3, "avaliacoes": 3}


def _p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital",
         "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38,
         "garagem": True, "app": False, "bonus": None}
    d.update(kw)
    return d


def _u(fam, ano, km):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom",
            "dono": False, "rev": False, "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None,
            "debitos": 0, "verificado": False, "roubo": False}


def _run(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(F), "c": dict(C),
                     "q": None, "comparar": []})


def _irene():
    return (_p(comprador="rural", vd=21.5, cidade="Cascavel", uf="PR", reg="interior",
               uso="terra", kmMes=1500, pessoas=2, corp=["picape", "picapem"],
               orc=200000, parcMax=3500, renda=14000, cash=40000, idade=58),
            _u("fiat-strada", 2016, 80000))


def _joao():
    return (_p(cidade="Manaus", uf="AM", kmMes=2000, corp=["picape", "picapem"],
               orc=150000, parcMax=3000, renda=14000, cash=35000, idade=39),
            _u("tyt-hilux", 2018, 100000))


def _eduardo():
    return (_p(cidade="Caxias do Sul", uf="RS", reg="interior", kmMes=1500,
               corp=["suv", "suvm"], orc=175000, parcMax=3000, renda=18000,
               cash=35000, idade=39),
            _u("gm-onix", 2019, 60000))


def _cicero():
    return (_p(comprador="cnpj", regime="mei", cidade="Recife", uf="PE", kmMes=1500,
               pessoas=2, corp=["picape"], cambio="indif", orc=130000, parcMax=2200,
               renda=7500, cash=15000, idade=36),
            _u("fiat-uno", 2016, 80000))


def _renata():
    return (_p(cidade="Goiânia", uf="GO", kmMes=1800, pessoas=5, sete_lugares=True,
               corp=["minivan", "suvg"], orc=230000, parcMax=4000, renda=25000,
               cash=40000, idade=42),
            _u("gm-spin", 2019, 90000))


# ---------- the five named personas ----------

def test_irene_anchor_is_toro_volcano_diesel(client):
    """Irene (rural, Strada trade-in, vd 21,5% typed, orc R$ 200k): the anchor is the
    Toro Volcano diesel (R$ 220.490, 18% documented discount, effective R$ 180.802) —
    NOT the flex Endurance that leads the ranking on the typed % alone, and NOT the
    Strada trade-in itself (she marked picapem too: she is trading up a class)."""
    prof, trade = _irene()
    r = _run(prof, trade)
    a = r["ancora"]
    assert a is not None and a["id"] == "fiat-toro-volcano-diesel"
    assert a["fuel"] == "diesel" and a["preco_efetivo"] == pytest.approx(180802, abs=1)
    assert a["preco_efetivo"] <= 200000
    assert "publicado" in a["motivo"] and "18%" in a["motivo"]
    assert not a["id"].startswith("fiat-strada")


def test_joao_anchor_is_hilux(client):
    """João (Manaus, Hilux 2018 trade-in, pickup): the anchor is a Hilux — the car
    he owns — even though it is far over his R$ 150k budget and low in the ranking.
    The anchor shows its full numbers anyway; the alternatives carry the cheaper case."""
    prof, trade = _joao()
    r = _run(prof, trade)
    a = r["ancora"]
    assert a is not None and a["brand"] == "Toyota" and a["model"] == "Hilux"
    assert "mesmo modelo do carro que você tem hoje" in a["motivo"]


def test_eduardo_no_anchor_hybrid_not_in_payload(client):
    """Eduardo asked about a hybrid in the interview — but his payload has comb
    "indif" and an Onix trade-in, so no hybrid preference can be derived from the
    payload alone. The honest outcome is NO anchor (fallback), not a forced Yaris
    Cross: the wizard has to ask about fuel before this persona can anchor."""
    prof, trade = _eduardo()
    assert prof["comb"] == "indif"  # the gap, stated in the payload itself
    r = _run(prof, trade)
    assert r["ancora"] is None
    assert r["alternativas"] == []


def test_cicero_anchor_is_strada_endurance(client):
    """Cícero (MEI, Uno trade-in, picape, orc R$ 130k): the anchor is the Strada
    Endurance — the work pickup he asked about — not the Saveiro Robust that leads
    the ranking by 2 points. Only the Strada has a documented MEI discount (22,8%)."""
    prof, trade = _cicero()
    r = _run(prof, trade)
    a = r["ancora"]
    assert a is not None and a["id"] == "fiat-strada-endurance"
    assert a["preco_efetivo"] == pytest.approx(116990 * (1 - .228), abs=1)
    assert "22,8%" in a["motivo"]


def test_renata_anchor_is_seven_seater(client):
    """Renata (family of 5, needs 7 seats, Spin trade-in): the anchor is a 7-seater
    she wants — the Spin or the Tiggo 8 Pro, whichever the ranking scores higher
    (both match the declared preference equally; the score breaks the tie).
    Round 37 (2026-12-17): with the catalogue at 208 versions, the Jeep
    Commander Longitude — also a 7-seater matching the preference — now wins
    the score tie-break in this payload and is the anchor (Breno accepted
    the flip when he approved publishing the expansion)."""
    prof, trade = _renata()
    r = _run(prof, trade)
    a = r["ancora"]
    assert a is not None and a["seats"] == 7 and a["model"] in ("Spin", "Tiggo 8", "Commander")
    assert "7 lugares" in a["motivo"]


# ---------- fallback: no identifiable preference ----------

def test_no_preference_fallback(client):
    """A minimal generic payload (no trade-in, no body/fuel/seats signal — only the
    neutral defaults simulate fills in) gets no anchor and no alternatives, and the
    ranking keeps its order (scores non-increasing, the ranking invariant)."""
    r = simulate({"p": {"uf": "SP"}, "u": {"tem": False}, "f": {"prazo": 48}})
    assert r["ancora"] is None
    assert r["alternativas"] == []
    scores = [x["score"] for x in r["recs"]]
    assert scores == sorted(scores, reverse=True)


def test_anchor_never_mutates_or_reorders_recs(client):
    """The anchor is read-only over the ranked recs: the embedded anchor rec is the
    recs entry plus motivo/motivos, and calling _anchor twice leaves recs identical."""
    prof, trade = _irene()
    r = _run(prof, trade)
    a = r["ancora"]
    in_recs = next(x for x in r["recs"] if x["id"] == a["id"])
    assert {k: v for k, v in a.items() if k not in ("motivo", "motivos")} == in_recs
    before = copy.deepcopy(r["recs"])
    _anchor(copy.deepcopy(r["recs"]), {"p": prof, "u": trade})
    _anchor(copy.deepcopy(r["recs"]), {"p": prof, "u": trade})
    assert r["recs"] == before
    assert [x["score"] for x in r["recs"]] == sorted(
        (x["score"] for x in r["recs"]), reverse=True)


def test_explicitly_chosen_car_anchors(client):
    """A car the buyer explicitly named in the request is the anchor — it is a
    declared preference, not an inferred one."""
    prof, trade = _irene()
    r = _run(prof, trade, car="fiat-toro-volcano-diesel")
    assert r["ancora"] is not None and r["ancora"]["id"] == "fiat-toro-volcano-diesel"
    assert r["ancora"]["motivo"] == "Você escolheu este carro."


# ---------- alternatives ----------

def test_alternatives_shape_and_math(client):
    """2-3 alternatives per anchored persona, anchor excluded, distinct models,
    signed R$/month difference vs the anchor's own_month, and a loses/gains line."""
    for prof, trade in (_irene(), _joao(), _cicero(), _renata()):
        r = _run(prof, trade)
        a, alts = r["ancora"], r["alternativas"]
        assert a is not None
        assert 2 <= len(alts) <= 3
        assert all(x["id"] != a["id"] for x in alts)
        assert len({(x["nome"]) for x in alts}) == len(alts)
        for x in alts:
            assert x["diferenca_mes"] == round(x["own_month"] - a["own_month"])
            assert x["economia_mes"] == -x["diferenca_mes"]
            assert x["texto"] and "/mês" in x["texto"]


def test_alternatives_stay_in_the_declared_body(client):
    """Alternatives are rational substitutes: for the pickup buyers they are
    pickups (a hatch is not an alternative to a work pickup), for Renata they are
    the 7-seat bodies she marked."""
    for (prof, trade), bodies in ((_irene(), ("picape", "picapem")),
                                 (_joao(), ("picape", "picapem")),
                                 (_cicero(), ("picape",))):
        r = _run(prof, trade)
        recs = {x["id"]: x for x in r["recs"]}
        assert all(recs[x["id"]]["body"] in bodies for x in r["alternativas"])
    r = _run(*_renata())
    recs = {x["id"]: x for x in r["recs"]}
    assert all(recs[x["id"]]["body"] in ("minivan", "suvg") for x in r["alternativas"])
    assert all(recs[x["id"]]["seats"] == 7 for x in r["alternativas"])
