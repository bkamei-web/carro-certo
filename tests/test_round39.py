"""Round-39 unit tests: the total-cost relief on the installment cut
(Breno's decision, 2026-12-18 12:51, reference B chosen 12:59).

Breno's words: "Acho que devemos manter mas levarmos em consideração o
custo total mensal caso um outro veículo se enquadre no mesmo orçamento
podendo ter um custo maior de financiamento mas um custo de operação
menor" — keep the installment limit as the buyer's objective, but weigh
the TOTAL monthly cost too: a car dearer to finance yet cheaper to run
can fit the same budget as one whose installment fits.

The rule (formulated with, and approved by, the Agente Breno):
* per car, bolso_ef = the installment the buyer would actually pay
  (shortest term that fits the limit; 72x when none fits) + the monthly
  running cost (insurance, IPVA, fuel, service);
* the reference T is the bolso_ef of the BEST car that fits the
  installment in the pre-rule ranking (reference B), frozen per request;
  the reference must itself fit the installment, sit under the
  affordability ceiling and stay clear of the 35%-of-income cut;
* a car over the installment limit with bolso_ef <= T takes the
  installment cut at factor 1.0, with the reason on the card naming the
  reference and labelling the running cost an estimate. The entry stays
  "soft" (never blocks "cabe em tudo") and inside the single wallet
  pocket (only the worst wallet cut moves the score);
* untouched: the 35%-of-income cut, the price ceiling, the displayed
  numbers, the flow's question.

Scenario: parcMax R$ 3.200, no down payment, São Paulo capital,
cidade, 1.500 km/mês, renda R$ 25.000. The BYD Dolphin Mini GS fits
NO term (72x above the limit) but runs so cheap that its bolso_ef
fits the reference budget, so it is relieved; the Chevrolet Spin LTZ
breaks the limit AND costs more overall, so it keeps the full cut.

The tests pin the MECHANISM relationally (the reference is read from
the relieved car's own message), because the reference's identity
depends on the pre-rule ranking, which legitimately differs between
the standalone state (Chevrolet Onix Plus 1.0 Turbo AT, T = R$ 4.814)
and the canonical full-suite state (Renault Kardian Techno 1.0 Turbo,
T = R$ 4.734 — the depreciation ingestion reorders the ranking, the
round-37 lesson). Live behaviour is verified in the round's replay
(docs/rodada39.md).
"""
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing
from app.pricing import _brl

PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3, "avaliacoes": 3}

_F = {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None, "promoPrazo": None,
      "promoEnt": None, "cdi": None, "tarifas": 1200, "escolha": None}
_C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0, "emplac": 950, "anos": 4,
      "ipva": None, "seg": 0, "assinatura": 0}
_U_NONE = {"tem": False, "family_id": None, "ano": None, "km": None, "estado": "bom", "dono": False, "rev": False,
           "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "São Paulo", "uf": "SP", "reg": "capital",
         "uso": "cidade", "kmMes": 1500, "pessoas": 2, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 250000, "parcMax": 3200, "renda": 25000, "cash": 0, "idade": 35, "garagem": True,
         "app": False, "bonus": None}
    d.update(kw)
    return d


def _sim(prof):
    return simulate({"p": prof, "car": None, "u": dict(_U_NONE), "f": dict(_F), "c": dict(_C),
                     "q": None, "comparar": []})


def _rec(resp, rid):
    return next(r for r in resp["recs"] if r["id"] == rid)


def _alivio(rec):
    return [a for a in rec["explain"]["adjustments"] if "custo total estimado" in (a.get("motivo") or "")]


def _bolso_ef(rec):
    run_m = (rec.get("bolso_mes") or 0) - (rec.get("parc_est") or 0)
    parc_ef = rec.get("parc_prazo_cabe") if rec.get("prazo_cabe") is not None else rec.get("parc_72x")
    return None if parc_ef is None else parc_ef + run_m


def _referencia(resp, rec_aliviado):
    """The reference car a relieved car's message names, and the T it quotes."""
    msg = _alivio(rec_aliviado)[0]["motivo"]
    nome = msg.split("o mesmo orçamento do ", 1)[1].split(", que cabe", 1)[0]
    ref = next(r for r in resp["recs"] if f"{r['brand']} {r['model']} {r['version']}" == nome)
    return ref, nome, msg


# ---------- the Breno scenario: dearer to finance, cheaper to run ----------

def test_carro_eletrico_aliviado_pelo_custo_total(client):
    resp = _sim(_p())
    dolphin = _rec(resp, "byd-dolphinmini-gs")
    # the premise: no term fits the installment limit, yet the total fits
    assert dolphin["prazo_cabe"] is None
    assert dolphin["parc_est"] > 3200 and dolphin["parc_72x"] > 3200
    alivio = _alivio(dolphin)
    assert len(alivio) == 1, dolphin["explain"]["adjustments"]
    assert alivio[0]["pontos"] == 0  # a real fit costs no points (round-18 precedent)
    msg = alivio[0]["motivo"]
    # the reason names the reference (reference B) and labels the estimate
    assert "o mesmo orçamento do " in msg and "que cabe na sua parcela" in msg
    assert "custa" in msg and "no total" in msg and "estimado" in msg


def test_referencia_e_o_melhor_que_cabe_na_parcela(client):
    resp = _sim(_p())
    dolphin = _rec(resp, "byd-dolphinmini-gs")
    ref, nome, msg = _referencia(resp, dolphin)
    # the reference fits the installment at some term, and the T quoted on
    # the relieved card is exactly the reference's own bolso_ef
    assert ref["prazo_cabe"] is not None
    assert _brl(_bolso_ef(ref)) in msg, msg
    assert _bolso_ef(dolphin) <= _bolso_ef(ref)
    # the reference itself never carries the relief text
    assert _alivio(ref) == []
    # and it is the best pre-rule car that fits: in the final ranking, only
    # relieved cars (whose scores the rule itself lifted) may sit above it
    acima = resp["recs"][:resp["recs"].index(ref)]
    assert all(_alivio(r) for r in acima), [r["id"] for r in acima]


def test_carro_caro_no_total_mantem_o_corte(client):
    resp = _sim(_p())
    spin = _rec(resp, "gm-spin-ltz")
    dolphin = _rec(resp, "byd-dolphinmini-gs")
    ref, _, _ = _referencia(resp, dolphin)
    # breaks the limit AND costs more overall than the reference: no relief
    assert spin["parc_est"] > 3200 and spin["prazo_cabe"] is None
    assert _bolso_ef(spin) > _bolso_ef(ref)
    assert _alivio(spin) == []
    parc_adj = [a for a in spin["explain"]["adjustments"]
                if "passa" in (a.get("motivo") or "") and "do seu limite" in (a.get("motivo") or "")]
    assert parc_adj and parc_adj[0]["pontos"] < 0  # the installment cut still costs points


def test_prazo_maior_que_cabe_tem_precedencia_sobre_o_alivio(client):
    resp = _sim(_p())
    # invariant: any car over the limit at the chosen term whose installment
    # itself fits at a longer term keeps the round-18 message (a stronger
    # claim) and never the total-cost text. The over-<=R$50 note keeps its
    # own pre-existing precedence in that branch, so it is out of scope here.
    cands = [r for r in resp["recs"] if r["prazo_cabe"] is not None and (r.get("parc_est") or 0) > 3200 + 50]
    assert cands, "the scenario must contain a longer-term fit"
    for r in cands:
        assert _alivio(r) == [], r["id"]
        fit = [a for a in r["explain"]["adjustments"]
               if "fica" in (a.get("motivo") or "") and "e cabe" in (a.get("motivo") or "")]
        assert fit and fit[0]["pontos"] == 0, r["id"]


# ---------- edges: no valid reference, no relief ----------

def test_sem_referencia_quando_nenhum_carro_cabe_na_parcela(client):
    resp = _sim(_p(parcMax=1000))
    # at R$ 1.000 with no down payment no car fits any term, so there is
    # no reference and nothing is relieved
    assert all(r["prazo_cabe"] is None for r in resp["recs"])
    assert all(_alivio(r) == [] for r in resp["recs"])


def test_referencia_invalida_quando_estoura_o_corte_de_renda(client):
    base = _sim(_p())
    _, nome_ref, _ = _referencia(base, _rec(base, "byd-dolphinmini-gs"))
    resp = _sim(_p(renda=10000))
    ref = next(r for r in resp["recs"] if f"{r['brand']} {r['model']} {r['version']}" == nome_ref)
    # the former reference now trips the 35%-of-income cut, so it cannot
    # be named as the reference any more — and no eligible reference can
    # cover the Dolphin (any eligible T is bounded by the income cut
    # itself), so its relief disappears too
    assert any("aperta o orçamento" in (a.get("motivo") or "") and a["pontos"] < 0
               for a in ref["explain"]["adjustments"])
    assert all(nome_ref not in (a.get("motivo") or "")
               for r in resp["recs"] for a in _alivio(r))
    assert _alivio(_rec(resp, "byd-dolphinmini-gs")) == []


def test_referencia_invalida_quando_estoura_o_teto_de_preco(client, monkeypatch):
    teto_real = pricing.limite_preco
    monkeypatch.setattr(pricing, "limite_preco", lambda st, i=None: 1000.0)
    try:
        resp = _sim(_p())
    finally:
        monkeypatch.setattr(pricing, "limite_preco", teto_real)
    # every car is over the affordability ceiling: no eligible reference
    assert all(_alivio(r) == [] for r in resp["recs"])


def test_sem_limite_informado_nao_ha_alivio(client):
    resp = _sim(_p(parcMax=0))
    assert all(_alivio(r) == [] for r in resp["recs"])
