"""Round-18 phase 4 (items 4, 6, 10, 12). See docs/rodada18-fase4.md.

Item 4 (Paulo) and item 12 (Sônia) are DIAGNOSES first: Paulo's Compass
carries NO cut at all — its 75 live is priority fit (70) + the fits-all
bonus, dragged by genuine attributes (monthly cost médio, safety médio
with no Latin NCAP, space fraco at 410 L) against the Tiggo 7 Sport's
priority 81 — so no ranking change was made and this file pins the
diagnosis (zero negative adjustments on the Compass; its priority below
the Tiggo's). Sônia's Versa is NOT scored at full price: neg_price applies
the PcD exemption before the ranking (pinned for the whole ranking by
tests/test_pcd.py), so the fix is display — the Versa's card now explains
why the #1 wins, with both exempt prices.

Item 6 is display only: a car over BOTH the typed ceiling and the
affordability ceiling gets a one-line `fora_do_teto`; a model with no
seminovo in the base says "modelo novo demais" and never gains a price.

Item 10: Irene's "21,5" mentions crept 8 -> 11 in round 17. The 3 new
ones were the round-17 referencia rótulos on three Strada cards (the
nearest published range is the Endurance's 21,5% — her typed number).
The typed-% aviso is now scoped to the chosen car's card only, and a
referencia equal to the buyer's typed % is not shown. Locally her whole
response carries "21,5" exactly 3 times (chosen card, anchor copy, CNPJ
block) — the golden suite pins the same count on its fixture.
"""
import json
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate

PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3, "avaliacoes": 3}
F = {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None,
     "promoPrazo": None, "promoEnt": None, "cdi": None, "tarifas": 1200, "escolha": None}
C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0,
     "emplac": 950, "anos": 4, "ipva": None, "seg": 0, "assinatura": 0}


def p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital",
         "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38, "garagem": True,
         "app": False, "bonus": None}
    d.update(kw)
    return d


def u(fam, ano, km, saldo=0):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom",
            "dono": False, "rev": False, "hist": "nenhum", "saldo": saldo,
            "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


U_NONE = {"tem": False, "family_id": None, "ano": None, "km": None, "estado": "bom",
          "dono": False, "rev": False, "hist": "nenhum", "saldo": 0, "oferta": 0,
          "canal": None, "debitos": 0, "verificado": False, "roubo": False}


def sim(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(F), "c": dict(C),
                     "q": None, "comparar": []})


PAULO = p(comprador="cnpj", regime="presumido", cidade="Curitiba", uf="PR", kmMes=1100,
          corp=["suvm", "suv"], orc=240000, parcMax=5000, renda=30000, cash=80000, idade=47)
EDUARDO = p(cidade="Caxias do Sul", uf="RS", reg="interior", kmMes=1500, corp=["suv", "suvm"],
            comb="eletrificado", orc=175000, parcMax=3000, renda=18000, cash=35000, idade=39)
IRENE = p(comprador="rural", vd=21.5, cidade="Cascavel", uf="PR", reg="interior", uso="terra",
          kmMes=1500, pessoas=2, corp=["picape", "picapem"], orc=200000, parcMax=3500,
          renda=14000, cash=40000, idade=58)
SONIA = p(cidade="Belo Horizonte", uf="MG", uso="cidade", pessoas=1, corp=["suv", "sedan", "hatch"],
          pcd=True, orc=120000, parcMax=2500, renda=9000, cash=20000, idade=44)


@pytest.fixture(scope="module")
def client():
    with TestClient(app):
        yield None


@pytest.fixture(scope="module")
def paulo(client):
    return sim(PAULO, u("jeep-compass", 2021, 50000))


@pytest.fixture(scope="module")
def eduardo(client):
    return sim(EDUARDO, u("gm-onix", 2019, 60000))


@pytest.fixture(scope="module")
def irene(client):
    return sim(IRENE, u("fiat-strada", 2016, 80000))


@pytest.fixture(scope="module")
def sonia(client):
    return sim(SONIA, U_NONE)


def _by(resp):
    return {r["id"]: r for r in resp["recs"]}


# ---------- item 4: Paulo diagnosis — no undue cut on the Compass ----------

def test_paulo_compass_has_no_cut_at_all(paulo):
    """The Compass Sport's score is priority fit + the fits-all bonus, with
    ZERO negative adjustments: no price cut (undue or otherwise) drags it.
    Its effective price is the list price (no documented Compass range) and
    it sits inside his R$ 240 mil ceiling — what separates it from the
    Tiggo 7 Sport is the priority score itself (genuine attributes:
    monthly cost, safety without a crash test, 410 L of boot)."""
    comp = _by(paulo)["jeep-compass-sport"]
    neg = [a for a in comp["explain"]["adjustments"] if a["pontos"] < 0]
    assert neg == [], neg
    assert comp["preco_efetivo"] == pytest.approx(comp["price"]) == pytest.approx(174990.0)
    assert comp["preco_efetivo"] < PAULO["orc"]
    tig = _by(paulo)["chery-tiggo7-sport"]
    assert comp["explain"]["priority_score"] < tig["explain"]["priority_score"]


# ---------- item 6a: fora_do_teto ----------

def test_eduardo_corolla_cross_xrx_says_fora_do_teto(eduardo):
    """The Corolla Cross XRX Hybrid (R$ 223.790 against his R$ 175 mil
    ceiling, and over what his cash + installment can pay) carries the
    one-line reason instead of only sinking in the ranking."""
    x = _by(eduardo)["tyt-ccross-xrx-hev"]
    assert x["fora_do_teto"] is not None
    assert x["fora_do_teto"].startswith("Fora do teto: R$ 223.790")
    assert "teto de R$ 175.000" in x["fora_do_teto"]


def test_fora_do_teto_absent_when_car_fits(eduardo):
    """His #1 (Yaris Cross XRE Hybrid, inside the ceiling) gets no line,
    and neither does a car merely over the typed ceiling but inside what
    he can pay (those keep orc_explicacao, round 15 item 5)."""
    by = _by(eduardo)
    assert by["tyt-yaris-cross-xre-hev"]["fora_do_teto"] is None
    for r in eduardo["recs"]:
        if r["fora_do_teto"] is not None:
            assert r["preco_efetivo"] > EDUARDO["orc"], r["id"]


# ---------- item 6b: no seminovo — say so, never invent one ----------

def test_eduardo_yaris_cross_seminovo_says_new_model(client):
    """The Yaris Cross has no row in the used base: the seminovo block says
    the model is too new, and carries NO price (nothing is invented)."""
    r = sim(EDUARDO, u("gm-onix", 2019, 60000), car="tyt-yaris-cross-xre-hev")
    s = r["seminovo"]
    assert s["disponivel"] is False
    assert "ainda não há seminovo" in s["motivo"].lower()
    assert "modelo novo demais" in s["motivo"]
    assert not s.get("preco")


# ---------- item 10: Irene's 21,5 scoping ----------

def test_irene_215_aviso_only_on_chosen_car(irene):
    """The typed-% aviso appears only on the chosen car's card; every other
    card keeps its numbers (pct/digitado) without the sentence."""
    chosen = irene["car"]["id"]
    assert chosen == "fiat-toro-volcano-diesel"
    for r in irene["recs"]:
        aviso = (r.get("vd") or {}).get("aviso")
        if r["id"] == chosen:
            assert aviso and "21,5" in aviso, r["id"]
        else:
            assert not aviso or "21,5" not in aviso, r["id"]


def test_irene_215_referencia_equal_to_typed_is_hidden(irene):
    """The round-17 leak: three Strada cards whose nearest published range
    is the Endurance's 21,5% (her typed number) no longer repeat it."""
    for r in irene["recs"]:
        ref = (r.get("vd") or {}).get("referencia")
        if ref:
            assert "21,5" not in (ref.get("rotulo") or ""), r["id"]


def test_irene_215_total_mentions_scoped(irene):
    """Whole-response guard: "21,5" appears exactly 3 times — the chosen
    car's card, its anchor copy and the CNPJ block. It was 8 in round 16
    and 11 in round 17."""
    assert json.dumps(irene, ensure_ascii=False).count("21,5") == 3


# ---------- item 12: Sônia diagnosis + Versa explanation ----------

def test_sonia_versa_scored_on_exempt_price(sonia):
    """Diagnosis pinned: the Versa Sense is scored on the PcD-exempt price
    (R$ 119.990 -> R$ 103.190,70), not the list price — same as the Onix
    (R$ 111.990 -> R$ 95.750,70). There was no price bug to fix."""
    by = _by(sonia)
    assert by["nis-versa-sense"]["preco_efetivo"] == pytest.approx(103190.70, rel=0.01)
    assert by["nis-versa-sense"]["preco_efetivo"] == pytest.approx(
        by["nis-versa-sense"]["pcd"]["preco_isento"])
    assert by["gm-onix-turbo-at"]["preco_efetivo"] == pytest.approx(95750.70, rel=0.01)


def test_sonia_versa_card_explains_why_number_one_wins(sonia):
    """The Versa's card now says why the #1 leads for a PcD buyer, naming
    the exempt prices / monthly cost — display only, scores untouched
    (the golden suite pins her ranking)."""
    by = _by(sonia)
    versa = by["nis-versa-sense"]
    assert versa["pcd_explicacao"] is not None
    assert "isenção já está no preço dos dois" in versa["pcd_explicacao"]
    assert "lidera para PcD" in versa["pcd_explicacao"]
