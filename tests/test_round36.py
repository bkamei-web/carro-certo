"""Round 36 — FIPE reference matched to the declared version + basis display.

Origin: Breno distrusted a family-basis valuation sitting ~R$ 10k above the
FIPE line. The decomposition showed the gap was stacked artifacts — the
family median mixes every trim, and the FIPE line was the family's BASE
model (fipe_ref deliberately picked the shortest model name). The Agente
Breno judgment (docs/rodada36.md): (1) APPROVED with adjustments — when the
version is declared, the displayed FIPE is that version's own FIPE model,
matched conservatively (exact displacement, a shared discriminating trim
token, a unique winner; ambiguity falls back to the base model, declared);
FIPE stays display-only. (2) REJECTED — classify_version must NOT learn to
read a bare displacement ("1.0") as entry level: the same engine size is
entry in one family and mid/top in another, so the filter would price with
fabricated confidence. (3) APPROVED — the family-basis warning travels with
the number (plan card, shareable summary) and the FIPE line names its model.

The FIPE mirror is stubbed at the primitive level with a fake Argo
catalogue using the real FIPE model names, so the suite stays hermetic.
"""
import os
import re
import tempfile
from datetime import date, timedelta

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.valuation import fipe_ref, ingest, synthetic

ARGO = "fiat-argo"

# --- fake Parallelum catalogue (real FIPE model names for the Argo) ---
_MODELS = [
    {"code": "11401", "name": "ARGO 1.0 6V Flex"},
    {"code": "7965", "name": "ARGO DRIVE 1.0 6V Flex"},
    {"code": "7966", "name": "ARGO DRIVE 1.3 8V Flex"},
    {"code": "11256", "name": "ARGO DRIVE TRIBUTO 125 1.0 6V Flex"},
    {"code": "7968", "name": "ARGO HGT 1.8 16V Flex Aut."},
    {"code": "7969", "name": "ARGO HGT 1.8 16V Flex Mec."},
    {"code": "7971", "name": "ARGO PRECISION 1.8 16V Flex Aut."},
    {"code": "8690", "name": "ARGO TREKKING 1.3 8V Flex"},
    {"code": "5105", "name": "Doblo  Cargo 1.4 mpi Fire Flex 8V 3p"},
]
_PRICES = {"11401": "R$ 49.118,00", "7965": "R$ 50.500,00", "7966": "R$ 53.000,00",
           "11256": "R$ 52.000,00", "7968": "R$ 61.000,00", "7969": "R$ 59.000,00",
           "7971": "R$ 62.000,00", "8690": "R$ 54.500,00", "5105": "R$ 40.000,00"}


def _fake_get(path):
    m = re.search(r"/models/(\d+)/years/", path)
    assert m, path
    code = m.group(1)
    return {"price": _PRICES[code], "referenceMonth": "dezembro de 2026",
            "codeFipe": f"00{code}-1"}


@pytest.fixture(scope="module", autouse=True)
def _db_ready():
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            synthetic.generate()


@pytest.fixture()
def fipe_stub(monkeypatch):
    monkeypatch.setattr(fipe_ref, "_brands", lambda: [{"code": "21", "name": "Fiat"}])
    monkeypatch.setattr(fipe_ref, "_models", lambda code: list(_MODELS))
    monkeypatch.setattr(fipe_ref, "_years", lambda b, m: [{"code": "2019-1"}])
    monkeypatch.setattr(fipe_ref, "_get", _fake_get)


# --- reference_for_family: the matching rules ---

def test_fipe_sem_versao_dict_intocado(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019)
    assert got["value"] == 49118
    assert "matched_version" not in got and "model" not in got  # byte-shape of today


def test_fipe_versao_drive_10_casa(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "Drive 1.0")
    assert got["matched_version"] is True
    assert got["model"] == "ARGO DRIVE 1.0 6V Flex"  # not the Tributo 125 (fewest extra tokens)
    assert got["value"] == 50500


def test_fipe_so_motorizacao_nao_casa(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "1.0")
    assert got["matched_version"] is False
    assert got["value"] == 49118 and "model" not in got


def test_fipe_hgt_sem_cambio_empate_volta_ao_basico(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "1.8 HGT")
    assert got["matched_version"] is False  # Aut. x Mec. tie: no guessing
    assert got["value"] == 49118


def test_fipe_hgt_aut_casa(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "HGT 1.8 Aut")
    assert got["matched_version"] is True
    assert got["model"] == "ARGO HGT 1.8 16V Flex Aut."
    assert got["value"] == 61000


def test_fipe_trekking_13_casa(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "Trekking 1.3")
    assert got["matched_version"] is True
    assert got["value"] == 54500


def test_fipe_combinacao_inexistente_volta_ao_basico(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "Trekking 1.8")
    assert got["matched_version"] is False
    assert got["value"] == 49118


def test_fipe_versao_em_branco_como_sem_versao(fipe_stub):
    got = fipe_ref.reference_for_family(ARGO, 2019, "   ")
    assert "matched_version" not in got and got["value"] == 49118


# --- the rejected item stays rejected: the classifier is NOT loosened ---

def test_classificador_nao_aprende_motorizacao():
    assert ingest.classify_version("1.0") is None
    assert ingest.classify_version("1.8") is None
    assert ingest.classify_version("Drive 1.0") == "entrada"  # unchanged


# --- endpoints ---

@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def argo_listings():
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            synthetic.generate()
        base = date.fromisoformat(con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0])
    day = (base - timedelta(days=5)).isoformat()
    ads = [
        ("R36-A1", "Drive 1.0", 85000, "MG", "private", 52000),
        ("R36-A2", "Drive 1.0", 88000, "SP", "dealer", 53500),
        ("R36-A3", "Drive 1.0", 90000, "MG", "private", 54500),
        ("R36-A4", "Drive 1.0", 92000, "RJ", "dealer", 55500),
        ("R36-A5", "Drive 1.0", 95000, "SP", "private", 56500),
        ("R36-A6", "Drive 1.0", 98000, "MG", "dealer", 57500),
        ("R36-A7", "Trekking 1.8", 88000, "MG", "dealer", 64000),
        ("R36-A8", "Trekking 1.8", 90000, "SP", "private", 65500),
        ("R36-A9", "Trekking 1.8", 93000, "RJ", "dealer", 66500),
        ("R36-A10", "Trekking 1.8", 96000, "MG", "private", 67500),
    ]
    rows = [{"source": "webmotors", "external_id": eid, "brand": "Fiat", "model": "Argo",
             "version": ver, "model_year": 2019, "km": km, "uf": uf, "seller_type": st,
             "asking_price": p, "listed_on": day}
            for eid, ver, km, uf, st, p in ads]
    res = ingest.ingest_listings(rows, replace_synthetic=False)
    assert res["inserted"] == len(rows), res
    return {"day": day}


@pytest.fixture()
def median_mode(monkeypatch):
    monkeypatch.setattr(config, "VALUATION_MODE", "median")


def test_endpoint_fipe_casada_e_nunca_no_calculo(client, argo_listings, median_mode, fipe_stub, monkeypatch):
    body = {"family_id": ARGO, "model_year": 2019, "km": 90000, "uf": "MG", "version": "Drive 1.0"}
    r = client.post("/api/used/valuation", json=body)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["version"]["basis"] == "version"  # round 35 behaviour intact
    fr = got["fipe_reference"]
    assert fr["matched_version"] is True and fr["model"] == "ARGO DRIVE 1.0 6V Flex"
    assert fr["value"] == 50500
    # FIPE down -> same valuation, fipe_reference None: FIPE never enters the math
    def _down(path):
        raise RuntimeError("mirror down")
    monkeypatch.setattr(fipe_ref, "_get", _down)
    r2 = client.post("/api/used/valuation", json=body)
    assert r2.status_code == 200, r2.text
    got2 = r2.json()
    assert got2["fipe_reference"] is None
    assert got2["market_value"] == got["market_value"]


def test_endpoint_sem_versao_fipe_sem_chaves_novas(client, argo_listings, median_mode, fipe_stub):
    r = client.post("/api/used/valuation",
                    json={"family_id": ARGO, "model_year": 2019, "km": 90000, "uf": "MG"})
    assert r.status_code == 200, r.text
    fr = r.json()["fipe_reference"]
    assert fr["value"] == 49118
    assert "matched_version" not in fr and "model" not in fr


def test_endpoint_fipe_com_versao_nao_casada_declarada(client, argo_listings, median_mode, fipe_stub):
    r = client.post("/api/used/valuation",
                    json={"family_id": ARGO, "model_year": 2019, "km": 90000, "uf": "MG",
                          "version": "1.0"})
    assert r.status_code == 200, r.text
    fr = r.json()["fipe_reference"]
    assert fr["matched_version"] is False and fr["value"] == 49118


def test_get_fipe_com_versao(client, median_mode, fipe_stub):
    r = client.get("/api/used/fipe/fiat-argo/2019", params={"version": "Drive 1.0"})
    assert r.status_code == 200, r.text
    assert r.json()["matched_version"] is True
    r2 = client.get("/api/used/fipe/fiat-argo/2019")
    assert "matched_version" not in r2.json()


# --- wizard: the warning travels with the number, the FIPE names its model ---

def test_wizard_marcadores_apresentacao():
    html = open(os.path.join(os.path.dirname(__file__), "..", "web", "index.html"),
              encoding="utf-8").read()
    assert "fipeNome" in html                                   # FIPE line names its model
    assert "FIPE do modelo básico da família" in html           # unmatched version is declared
    assert "Base: família do modelo (mistura as versões" in html  # plan card carries the warning
    assert "família — mistura as versões" in html               # shareable summary carries it too
    assert "?version=" in html                                  # loadFipe asks for the version's FIPE
