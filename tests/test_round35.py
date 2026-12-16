"""Round 35 — used-car valuation by version.

The gap: the median engine already accepted version_level (filter the sample
to the buyer's version level when >= VALUATION_MIN_ADS ads carry it, else fall
back to the family and set version_mixed), but no client could pass a version:
UsedIn had no version field, and simulate's u.versao only ever carried the
wizard's level chips. Round 35 wires the buyer's exact trim text through both
endpoints (classify_version, with the level names passing through), adds the
response declaration (informed / level / basis / n_sample), and adds the
wizard's optional exact-version field with the honest family-fallback note.

Seeds real (synthetic=0) fiat-argo 2019 ads — a family no other test values —
6 "Drive 1.0" (entrada) + 4 "Trekking 1.8" (unclassified by the trim
classifier), all in the Southeast, near the newest listing in the DB.
"""
import os
import tempfile
from datetime import date, timedelta

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.valuation import ingest, median, synthetic

ARGO = "fiat-argo"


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
        # 6 entry-level (Drive) + 4 unclassified (Trekking), SE region, year 2019
        ("R35-A1", "Drive 1.0", 85000, "MG", "private", 52000),
        ("R35-A2", "Drive 1.0", 88000, "SP", "dealer", 53500),
        ("R35-A3", "Drive 1.0", 90000, "MG", "private", 54500),
        ("R35-A4", "Drive 1.0", 92000, "RJ", "dealer", 55500),
        ("R35-A5", "Drive 1.0", 95000, "SP", "private", 56500),
        ("R35-A6", "Drive 1.0", 98000, "MG", "dealer", 57500),
        ("R35-A7", "Trekking 1.8", 88000, "MG", "dealer", 64000),
        ("R35-A8", "Trekking 1.8", 90000, "SP", "private", 65500),
        ("R35-A9", "Trekking 1.8", 93000, "RJ", "dealer", 66500),
        ("R35-A10", "Trekking 1.8", 96000, "MG", "private", 67500),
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
    monkeypatch.setattr("app.valuation.fipe_ref.get_reference", lambda b, m, y: None)


def _post(client, **kw):
    body = {"family_id": ARGO, "model_year": 2019, "km": 90000, "uf": "MG"}
    body.update(kw)
    r = client.post("/api/used/valuation", json=body)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- (a) version informed, filtered sample >= floor -> basis "version" ----------

def test_endpoint_version_filtered_sample_declares_version_basis(client, argo_listings, median_mode):
    body = _post(client, version="Drive 1.0")
    assert body["version"] == {"informed": "Drive 1.0", "level": "entrada",
                               "basis": "version", "n_sample": 6}
    assert body["n_ads"] == 6 and body["model"]["version_mixed"] is False
    direct = median.value_used_median(ARGO, 2019, 90000, "MG", version_level="entrada")
    assert body["market_value"] == direct["market_value"]
    family = median.value_used_median(ARGO, 2019, 90000, "MG")
    assert body["market_value"] != family["market_value"]  # the Drive-only median is its own number


# ---------- (b) version classified but sample below the floor -> basis "family" ----------

def test_endpoint_version_insufficient_sample_falls_back_to_family(client, argo_listings, median_mode):
    body = _post(client, version="1.8 GT")  # classifies "topo"; there are no topo ads
    assert body["version"]["informed"] == "1.8 GT"
    assert body["version"]["level"] == "topo"
    assert body["version"]["basis"] == "family"
    assert body["version"]["n_sample"] == 10
    assert body["model"]["version_mixed"] is True
    # The engine priced the family sample (with its standing version-level
    # adjustment for "topo"); the declaration must not claim otherwise.
    direct = median.value_used_median(ARGO, 2019, 90000, "MG", version_level="topo")
    assert body["market_value"] == direct["market_value"]
    assert body["n_ads"] == direct["n_ads"] == 10


# ---------- (b2) version informed but unclassifiable -> family, numbers untouched ----------

def test_endpoint_version_unclassifiable_declares_family(client, argo_listings, median_mode):
    body = _post(client, version="Trekking 1.8")  # classify_version -> None today
    assert body["version"]["level"] is None
    assert body["version"]["basis"] == "family"
    assert body["model"]["version_mixed"] is False  # the engine never received a level
    plain = _post(client)
    assert body["market_value"] == plain["market_value"]
    assert body["channels"] == plain["channels"]


# ---------- (c) no version -> response identical to before (regression) ----------

def test_endpoint_without_version_has_no_version_block(client, argo_listings, median_mode):
    for kw in ({}, {"version": None}, {"version": ""}, {"version": "   "}):
        body = _post(client, **kw)
        assert "version" not in body, kw
        direct = median.value_used_median(ARGO, 2019, 90000, "MG")
        assert body["market_value"] == direct["market_value"]
        assert body["n_ads"] == direct["n_ads"] == 10
        assert body["channels"]["dealer_tradein"]["value"] == direct["channels"]["dealer_tradein"]["value"]


# ---------- simulate: u.versao_texto and the level chips share the wiring ----------

def _simulate(client, u_extra):
    u = {"tem": True, "family_id": ARGO, "ano": 2019, "km": 90000, "estado": "bom",
         "dono": False, "rev": False, "hist": "nenhum", "saldo": 0, "oferta": 0,
         "canal": None, "debitos": 0, "verificado": False, "roubo": False}
    u.update(u_extra)
    body = {"p": {"uf": "MG", "cidade": "Belo Horizonte", "uso": "", "cambio": "", "comb": "",
                  "comprador": "", "reg": "", "kmMes": None, "pessoas": None, "orc": None,
                  "cash": None, "idade": None, "corp": [],
                  "pr": {k: 0 for k in ("economia", "seguranca", "espaco", "tecnologia",
                                        "desempenho", "revenda", "avaliacoes")}},
            "u": u, "f": {}, "c": {}}
    r = client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_simulate_versao_texto_uses_filtered_sample(client, argo_listings, median_mode):
    used = _simulate(client, {"versao_texto": "Drive 1.0"})["used"]
    assert used["version"] == {"informed": "Drive 1.0", "level": "entrada",
                               "basis": "version", "n_sample": 6}
    assert used["n_ads"] == 6


def test_simulate_versao_texto_wins_over_chips(client, argo_listings, median_mode):
    used = _simulate(client, {"versao": "topo", "versao_texto": "Drive 1.0"})["used"]
    assert used["version"]["informed"] == "Drive 1.0"
    assert used["version"]["basis"] == "version"


def test_simulate_level_chip_passes_through_and_falls_back(client, argo_listings, median_mode):
    used = _simulate(client, {"versao": "topo"})["used"]
    assert used["version"]["level"] == "topo"
    assert used["version"]["basis"] == "family"
    assert used["model"]["version_mixed"] is True


def test_simulate_without_version_has_no_version_block(client, argo_listings, median_mode):
    used = _simulate(client, {})["used"]
    assert "version" not in used
    assert used["n_ads"] == 10
