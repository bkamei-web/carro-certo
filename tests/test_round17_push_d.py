"""Round-17 push D (items 6, 9, 10).

Item 6: the three direct-sale ranges that still have no published source
(Hilux SRV/SRX for a rural producer, Jeep Compass for CNPJ, BYD Song Plus
for CNPJ) were re-searched on 2026-12-07 and still have none — same
near-misses as the round-16 re-search (SRV retail -14,2% à vista, Compass
PcD prices, Song Friday retail -6% expressly excluding direct sale). So no
CSV row was added. What this file proves is the fallback instead: a card
with no documented range now shows the nearest PUBLISHED range as a labelled
reference — the same version for another buyer type first (SRV produtor ->
its own CNPJ 9,6%), then a neighbor version — and the reference is never
applied as a discount (the SRV keeps 0%). Compass and Song Plus keep "no
range" (nothing published is close). See docs/venda-direta-descontos.md.

Item 9: the Revenda detail now names the rival's annual loss, so Camila's
"Tera depreciates more than the T-Cross?" is answered on the card. The
mechanism is general (same brand + body group, >= 1pp apart, biggest gap
wins, closest price breaks ties) — it works for any pair in the response,
not just Camila's. The local test DB is the synthetic bootstrap, so the
local rates are Tera 12% / T-Cross Sense 11% (estimates); live they are
12% / 9,4% measured in 550 ads. The tests assert the mechanism and the
pairing, not the live rates.

Item 10: the PHEV doc-vs-live mismatch is resolved — the DOC was wrong, the
code was right. The phase-2 doc cited ~R$456/R$736 a month from the LOCAL
estimates (Pro 9,5 km/l, PHEV 15,0 km/l); production serves Inmetro PBEV
figures (Pro 11,1 km/l, PHEV 11,5 km/l, 18,5 kWh/100 km), which give
R$67/R$478 a month. The test below pins the arithmetic at the fuel_cost
level with the production PBEV inputs — the local catalog still carries
the estimates (no approved PBEV rows in the test DB), so a versions-level
test would pin the wrong numbers. See docs/rodada15-fase2.md for the full
arithmetic.
"""
import os
import tempfile

# Like tests/test_round16_push_b.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing
from app import extras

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


_F = {"prazo": 48}
_C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0, "emplac": 950, "anos": 4,
      "ipva": None, "seg": 0, "assinatura": 0}


def _sim(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(_F), "c": dict(_C), "q": None, "comparar": []})


def _camila():
    return _p(cidade="Belo Horizonte", uf="MG", uso="cidade", kmMes=1200, pessoas=3, corp=["suv"],
              orc=165000, parcMax=2800, renda=16000, cash=30000, idade=38)


def _valdir():
    return _p(comprador="rural", regime="simples", vd=23, cidade="Sorriso", uf="MT", reg="interior",
              uso="terra", kmMes=4000, corp=["picapem"], comb="diesel", orc=330000, parcMax=6000,
              renda=45000, cash=100000, idade=51)


def _revenda(rec):
    return next(a["detalhe"] for a in rec["explain"]["attributes"] if a["nome"] == "Revenda")


# ---------- item 6: the reference fallback ----------

def test_srv_produtor_reference_is_own_cnpj_range(client):
    """Valdir's SRV (rural producer): no produtor range is published, but the
    same version has a published CNPJ range — that is the reference, not the
    SR's producer range (22,6%): the versions genuinely differ (CNPJ: SR
    23,5%, SRV 9,6%), so the SR's figure would mislead. Same for the SRX."""
    for cid in ("tyt-hilux-srv", "tyt-hilux-srx"):
        car = pricing.car_by_id(cid)
        ref = extras.vd_reference(car, "produtor")
        assert ref is not None, cid
        assert ref["min"] == 9.6 and ref["max"] == 9.6 and ref["tipo"] == "cnpj"
        assert ref["outra_versao"] is False
        assert "mesma versão" in ref["rotulo"] and "CNPJ" in ref["rotulo"] and "produtor rural" in ref["rotulo"]
        assert "9,6%" in ref["rotulo"]


def test_reference_none_when_documented_range_exists(client):
    """A version + buyer with its own documented range gets no reference:
    the range itself is the answer (SR produtor 22,6%; Taos CNPJ 17%)."""
    assert extras.vd_reference(pricing.car_by_id("tyt-hilux-sr"), "produtor") is None
    assert extras.vd_reference(pricing.car_by_id("vw-taos-highline"), "cnpj") is None


def test_reference_none_for_compass_and_song_plus():
    """Still nothing published close: no Jeep row and no BYD row at all in
    the CSV, so both keep "no published range" — the reference is not
    invented from another brand or from a retail campaign."""
    assert extras.vd_reference({"brand": "Jeep", "model": "Compass", "version": "Sport T270"}, "cnpj") is None
    assert extras.vd_reference({"brand": "BYD", "model": "Song Plus", "version": "Premium DM-i"}, "cnpj") is None


def test_reference_is_never_applied_as_discount(client):
    """The reference is display only: Valdir's SRV keeps 0% applied and its
    effective price is the list price, even though the card now carries the
    9,6% CNPJ reference. (The golden suite pins Valdir's #1 and anchor.)"""
    srv = pricing.car_by_id("tyt-hilux-srv")
    st = {"p": {"comprador": "rural", "vd": 23}, "f": {"desc": 0}, "_vd_all": True, "car": "tyt-hilux-sr"}
    d = pricing.vd_card(srv, st)
    assert d["pct"] == 0.0 and d["documentado_min"] is None and d["documentado_max"] is None
    assert d["referencia"] and d["referencia"]["max"] == 9.6
    r = _sim(_valdir(), _u("tyt-hilux", 2019, 165000))
    rec = next(x for x in r["recs"] if x["id"] == "tyt-hilux-srv")
    assert rec["vd"]["pct"] == 0.0 and rec["preco_efetivo"] == rec["price"] == 314690
    assert rec["vd"]["referencia"]["max"] == 9.6


def test_taos_produtor_reference_is_cnpj_row(client):
    """The mechanism is general, not SRV-only: a rural producer looking at
    the Taos (CNPJ-only 17% row) gets the same version's CNPJ figure as a
    labelled reference, not a neighbor version."""
    ref = extras.vd_reference(pricing.car_by_id("vw-taos-highline"), "produtor")
    assert ref and ref["min"] == 17.0 and ref["max"] == 17.0 and ref["tipo"] == "cnpj"
    assert ref["outra_versao"] is False and "mesma versão" in ref["rotulo"]


# ---------- item 9: Tera x T-Cross on the card ----------

def test_revenda_peer_map_pairs_tera_and_tcross(client):
    """The peer rule (same brand + body group, >= 1pp apart, biggest gap,
    closest price) pairs the Tera Comfort with the T-Cross Sense — and the
    Sense's peer is a Tera, so the comparison runs both ways."""
    peers = pricing._revenda_peer_map(pricing.catalog())
    assert peers["vw-tera-comfort"]["id"] == "vw-tcross-sense"
    assert pricing._revenda_peer_name(peers["vw-tera-comfort"]) == "T-Cross Sense"
    assert peers["vw-tcross-sense"]["model"] == "Tera"
    assert pricing._revenda_peer_name(peers["vw-tcross-sense"]) == "Tera"


def test_revenda_peer_only_when_rates_differ():
    """No peer when the only same-brand rivals lose the same % a year, and
    no peer when the brand has no other model in the group."""
    fake = [{"id": "a", "brand": "X", "model": "M1", "body": "suv", "price": 100000, "dep_rate": 0.10},
            {"id": "b", "brand": "X", "model": "M2", "body": "suv", "price": 110000, "dep_rate": 0.10},
            {"id": "c", "brand": "Y", "model": "M3", "body": "suv", "price": 100000, "dep_rate": 0.15}]
    assert pricing._revenda_peer_map(fake) == {}


def test_camila_tera_and_tcross_name_each_other(client):
    """Camila's question, answered on the cards: the Tera card names the
    T-Cross Sense's loss and the T-Cross card names the Tera's. Local rates
    are 12% / 11% (estimates in the test DB); live they are 12% / 9,4%
    measured in 550 ads — the pairing and the direction are what is pinned
    here, the rates come from the data."""
    r = _sim(_camila(), _u("hy-hb20", 2020, 70000))
    assert r["recs"][0]["id"] == "gm-tracker-base"  # her #1 does not move
    by_id = {x["id"]: x for x in r["recs"]}
    tera = _revenda(by_id["vw-tera-comfort"])
    sense = _revenda(by_id["vw-tcross-sense"])
    assert "desvaloriza mais que o T-Cross Sense (11%/a)" in tera
    assert "desvaloriza menos que o Tera (12%/a)" in sense


# ---------- item 10: the PHEV arithmetic (doc was wrong, code was right) ----------

def test_phev_fuel_math_matches_live_numbers():
    """Renata's Tiggo 8 Pro vs PHEV, recomputed from the production inputs
    (Inmetro PBEV: Pro 11,1 km/l; PHEV 11,5 km/l + 18,5 kWh/100 km, 80 km
    elétricos; 1.800 km/mês, uso misto; gasolina GO R$ 6,46, kWh casa
    R$ 0,95, kWh público R$ 2,00):
    Pro R$ 0,5814/km -> R$ 1.046,52/mês. PHEV sem recarga (10% dos km na
    tomada a preço público): R$ 979,76/mês -> economiza R$ 67/mês. PHEV com
    recarga em casa (66% dos km na tomada): R$ 568,90/mês -> economiza
    R$ 478/mês. The R$ 40.000 premium pays back in 599 months without
    charging and 84 months with it — not in her 4 years either way. The
    phase-2 doc cited ~R$456/~R$736: those were the LOCAL estimates (Pro
    9,5 km/l, PHEV 15,0 km/l), not this arithmetic."""
    prices = {"gas": 6.46, "eta": 4.33, "die": 6.92, "kwh": 0.95, "kwh_pub": 2.0}
    pro = {"fuel": "ice", "flex": False, "kml_city": 11.11, "kml_hwy": 11.11, "kwh_100km": 0, "ev_range_km": 0}
    phev = {"fuel": "phev", "flex": False, "kml_city": 11.545, "kml_hwy": 11.545, "kwh_100km": 18.5, "ev_range_km": 80}
    no_chg = {"uso": "misto", "kmMes": 1800, "recarga": False}
    chg = {"uso": "misto", "kmMes": 1800, "recarga": True}
    pro_mes = pricing.fuel_cost(pro, no_chg, prices)["rs_km"] * 1800
    assert pro_mes == pytest.approx(1046.52, abs=1.0)
    save_no_chg = pro_mes - pricing.fuel_cost(phev, no_chg, prices)["rs_km"] * 1800
    save_chg = pro_mes - pricing.fuel_cost(phev, chg, prices)["rs_km"] * 1800
    assert save_no_chg == pytest.approx(66.76, abs=1.0)
    assert save_chg == pytest.approx(477.62, abs=1.0)
    assert 40000 / save_no_chg > 48 and 40000 / save_chg > 48
