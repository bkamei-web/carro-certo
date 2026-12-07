"""Round-14 push B: budget from cash + trade-in + financing, freight (3), subscription
summary on the cards (6), RS IPVA Bom Motorista / Bom Cidadão (8), PcD guide + ethanol-only
penalty (9)."""
import csv
import os
import tempfile

# Like tests/test_core.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import config, pricing
from app import db
from app.main import app, simulate
from app import subscribe


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def unidas_onix():
    """The Unidas Livre Onix price (R$ 2.119,99) lives in subscription_prices_new.csv,
    which startup does not seed — import it the way the admin endpoint did live."""
    from app.main import ROOT
    rows = [r for r in csv.DictReader(open(ROOT / "data" / "subscription_prices_new.csv", encoding="utf-8"))
            if r.get("modelo") in ("Onix", "Onix Plus")]
    res = subscribe.import_quotes(rows)
    assert not res.get("errors"), res
    return res


# ---------- item 3: budget + freight ----------

def test_limite_preco_counts_cash_tradein_and_financing():
    """João's arithmetic: R$ 35 mil cash + R$ 151.942 trade-in + what a R$ 4.500
    installment finances over 72x at ~1,97%/mês is far more than the R$ 150 mil ceiling."""
    st = {"p": {"orc": 150000, "parcMax": 4500, "cash": 35000}, "_trade_net": 151942, "c": {"emplac": 950}}
    lim = pricing.limite_preco(st, 0.0197)
    assert lim == pytest.approx(35000 + 151942 + 4500 * (1 - 1.0197 ** -72) / 0.0197 - 950, rel=1e-9)
    assert lim > 300000
    assert pricing.limite_preco({"p": {"orc": 150000, "parcMax": 0, "cash": 35000}}, 0.0197) == 150000


def test_freight_estimate_by_region(client):
    picapem = pricing.car_by_id("fiat-titano-volcano")
    hatch = pricing.car_by_id("gm-onix-turbo-at-eco")
    assert pricing.freight_estimate(picapem, {"p": {"uf": "AM"}}) == {
        "valor": 6800, "regiao": "Norte", "uf": "AM", "estimativa": True,
        "nota": "Estimativa de frete (cegonha): varia por concessionária e rota, e muitas marcas já incluem o frete no preço de tabela. Confirme com a concessionária."}
    assert pricing.freight_estimate(hatch, {"p": {"uf": "SP"}})["valor"] == 1800
    assert pricing.freight_estimate(hatch, {"p": {"uf": "SP"}})["regiao"] == "Sudeste"
    assert pricing.freight_estimate(hatch, {"p": {"uf": "RS"}})["valor"] == 2400  # Sul, sem adicional
    picape = pricing.car_by_id("fiat-strada-endurance")
    assert pricing.freight_estimate(picape, {"p": {"uf": "RS"}})["valor"] == 2800  # Sul + picape compacta
    assert pricing.freight_estimate(hatch, {"p": {"uf": ""}}) is None


def test_joao_north_sees_midsize_pickups_and_freight(client):
    """João (Manaus, R$ 150 mil ceiling, R$ 35 mil cash + trade-in, R$ 4.500 installment):
    the ranking must not cut every midsize pickup at the ceiling, and the freight must show."""
    st = {"p": {"uf": "AM", "reg": "interior", "orc": 150000, "parcMax": 4500, "renda": 30000,
                "cash": 35000, "kmMes": 1200, "pessoas": 4, "corp": ["picapem"]},
          "u": {"tem": True, "family_id": "tyt-hilux", "ano": 2021, "km": 60000, "estado": "bom"},
          "f": {"prazo": 48}}
    r = simulate(st)
    assert r["used"] and not r["used"].get("unvalued")
    titano = next(x for x in r["recs"] if x["id"] == "fiat-titano-volcano")
    assert titano["preco_efetivo"] > 150000
    assert not any("a mais que o seu limite" in a["motivo"] or "a mais do que você pode pagar" in a["motivo"]
                   for a in titano["explain"]["adjustments"])
    assert titano["frete"]["valor"] == 6800 and titano["frete"]["regiao"] == "Norte"
    assert r["frete"]["valor"] == 6800
    assert any(x["body"] == "picapem" and x["dentro_do_perfil"] for x in r["recs"][:10])


# ---------- item 6: subscription summary on the cards ----------

def test_subscription_summary_on_top_recs(client, unidas_onix):
    """Bianca's Onix: the buy-vs-subscribe comparison must be on the card, not only
    after tapping the car. The Unidas official fee (R$ 2.119,99) and the break-even
    limit are both visible, with a verdict."""
    st = {"p": {"uf": "SP", "reg": "capital", "orc": 150000, "parcMax": 3000, "renda": 12000,
                "cash": 20000, "kmMes": 1200, "pessoas": 4},
          "u": {"tem": False}, "f": {"prazo": 48}}
    r = simulate(st)
    for x in r["recs"][:6]:
        assert "assinatura" in x and x["assinatura"]["limite"] and x["assinatura"]["limite"] > 0
    onix = next(x for x in r["recs"][:6] if x["id"].startswith("gm-onix"))
    assert onix["assinatura"]["oficial"] is True
    assert onix["assinatura"]["mensalidade"] == pytest.approx(2119.99)
    assert onix["assinatura"]["veredito"] in ("assinar", "comprar")
    # a car with no official price still shows the break-even limit
    no_fee = next(x for x in r["recs"][:6] if not x["assinatura"]["oficial"])
    assert no_fee["assinatura"]["mensalidade"] is None and no_fee["assinatura"]["limite"] > 0


# ---------- item 8: RS IPVA ----------

def test_rs_ipva_bom_motorista_bom_cidadao():
    base = {"p": {"uf": "RS"}, "c": {}}
    assert pricing.ipva_rate(base) == pytest.approx(3.0)
    st = {"p": {"uf": "RS", "bom_motorista_anos": 3, "nfg_notas": 160}, "c": {}}
    assert pricing.ipva_rate(st) == pytest.approx(3.0 * 0.80)
    info = pricing.ipva_info(st)
    assert "Bom Motorista 15%" in info["regra"] and "Bom Cidadão 5%" in info["regra"]
    assert "estimativa" in info["regra"]
    st2 = {"p": {"uf": "RS", "bom_motorista_anos": 2, "nfg_notas": 120}, "c": {}}
    assert pricing.ipva_rate(st2) == pytest.approx(3.0 * (1 - 0.13))
    st3 = {"p": {"uf": "RS", "bom_motorista_anos": 1, "nfg_notas": 60}, "c": {}}
    assert pricing.ipva_rate(st3) == pytest.approx(3.0 * (1 - 0.06))
    # a rate the buyer typed is not discounted again
    st4 = {"p": {"uf": "RS", "bom_motorista_anos": 3, "nfg_notas": 200}, "c": {"ipva": 2.0}}
    assert pricing.ipva_rate(st4) == pytest.approx(2.0)
    # other states are untouched
    assert pricing.ipva_rate({"p": {"uf": "SP", "bom_motorista_anos": 3, "nfg_notas": 200}, "c": {}}) == pytest.approx(4.0)


# ---------- item 9: PcD guide + ethanol-only penalty ----------

def _sonia():
    return {"p": {"uf": "MG", "reg": "capital", "orc": 120000, "parcMax": 2500, "renda": 8000,
                 "cash": 10000, "kmMes": 1000, "pessoas": 2, "pcd": True},
            "u": {"tem": False}, "f": {"prazo": 48}}


def test_pcd_ethanol_only_car_is_penalized(client):
    """Sônia (PcD, first car, no trade-in): the ethanol-only Onix ECO must not rank 2nd —
    it gets a cut where it matters, with the reason on screen."""
    r = simulate(_sonia())
    eco = next(x for x in r["recs"] if x["id"] == "gm-onix-turbo-at-eco")
    assert any("só a etanol" in a["motivo"] for a in eco["explain"]["adjustments"])
    assert r["recs"].index(eco) >= 3  # not in the top 3 anymore
    # control: the same buyer without PcD and with a trade-in (not a first car) now
    # also gets an ethanol cut (round 16, item 8: .75 for everyone who is not PcD/app),
    # with the generic motivo — a smaller cut than Sônia's .6. Verify the factor
    # itself, not the rank: the PcD exemption also makes the ECO cheaper for Sônia,
    # so the two ranks are not comparable.
    ctrl = simulate({**_sonia(), "p": {**_sonia()["p"], "pcd": False},
                     "u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 60000, "estado": "bom"}})
    eco2 = next(x for x in ctrl["recs"] if x["id"] == "gm-onix-turbo-at-eco")
    adj2 = [a for a in eco2["explain"]["adjustments"] if "só a etanol" in a["motivo"]]
    assert adj2 and "isenção PcD" not in adj2[0]["motivo"]

    def _cut_factor(rec, needle):
        cur = rec["explain"]["priority_score"]
        for a in rec["explain"]["adjustments"]:
            if needle in a["motivo"]:
                return 1 + a["pontos"] / cur
            cur += a["pontos"]
        return None

    assert _cut_factor(eco, "só a etanol") == pytest.approx(.6, abs=.03)
    assert _cut_factor(eco2, "só a etanol") == pytest.approx(.75, abs=.03)
    # and the PcD path still works end-to-end for Sônia
    assert r["car"]["pcd"]["elegivel"] is True
