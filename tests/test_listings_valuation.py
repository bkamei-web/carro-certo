"""Tests for the real-listings valuation path (median of Webmotors ads, ReefAPI).

The shared test DB comes from tests/test_core.py (CARROCERTO_DB) and conftest pins
VALUATION_MODE=regression for the suite, so these tests exercise the median path
directly and, for the endpoint, by monkeypatching config.VALUATION_MODE. They seed
real (synthetic=0) listings for fiat-toro and fiat-strada only — no other test uses
those families as used cars — and never touch the synthetic bootstrap.
"""
import json
import os
import threading
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.valuation import engine, ingest, median, synthetic
from app.valuation.collect import _attribute_row, collect_once, reattribute_listings, split_family_by_trim
from app.valuation.webmotors import ReefAPIError, WebmotorsClient, normalize, normalize_model

TORO = "fiat-toro"
STRADA = "fiat-strada"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def real_listings():
    """Real Webmotors-style ads for Toro (SE) and Strada (SE + S), dated near the newest
    listing in the DB so they are inside the 120-day window."""
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            synthetic.generate()
        base = date.fromisoformat(con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0])
    day = (base - timedelta(days=5)).isoformat()
    toro = [
        # 5 intermediate (Freedom) + 3 entry (Endurance) + 2 outliers, all in SE, year 2022
        ("WM-T1", "Freedom 1.8 AT", 40000, "MG", "dealer", 132000),
        ("WM-T2", "Freedom 1.8 AT", 45000, "SP", "private", 129000),
        ("WM-T3", "Freedom 1.8 AT", 50000, "RJ", "dealer", 126000),
        ("WM-T4", "Freedom 1.8 AT", 55000, "MG", "private", 123000),
        ("WM-T5", "Freedom 1.8 AT", 60000, "SP", "dealer", 120000),
        ("WM-T6", "Endurance 2.0 Diesel", 42000, "MG", "private", 118000),
        ("WM-T7", "Endurance 2.0 Diesel", 52000, "SP", "dealer", 113000),
        ("WM-T8", "Endurance 2.0 Diesel", 58000, "RJ", "private", 110000),
        ("WM-T9", "Freedom 1.8 AT", 50000, "MG", "private", 60000),    # outlier: too cheap
        ("WM-T10", "Freedom 1.8 AT", 45000, "SP", "dealer", 250000),   # outlier: too expensive
    ]
    strada = [
        ("WM-S1", "Freedom 1.3", 40000, "SP", "dealer", 90000),
        ("WM-S2", "Freedom 1.3", 40000, "MG", "private", 92000),
        ("WM-S3", "Freedom 1.3", 40000, "RJ", "dealer", 94000),
        ("WM-S4", "Freedom 1.3", 45000, "PR", "dealer", 88000),
        ("WM-S5", "Freedom 1.3", 45000, "RS", "private", 89000),
        ("WM-S6", "Freedom 1.3", 45000, "SC", "dealer", 91000),
        ("WM-S7", "Freedom 1.3", 45000, "PR", "private", 93000),
        ("WM-S8", "Freedom 1.3", 45000, "RS", "dealer", 95000),
        ("WM-S9", "Freedom 1.3", 45000, "SC", "private", 96000),
    ]
    rows = [{"source": "webmotors", "external_id": eid, "brand": "Fiat", "model": "Toro", "version": ver,
             "model_year": 2022, "km": km, "uf": uf, "seller_type": st, "asking_price": p, "listed_on": day}
            for eid, ver, km, uf, st, p in toro]
    rows += [{"source": "webmotors", "external_id": eid, "brand": "Fiat", "model": "Strada", "version": ver,
              "model_year": 2022, "km": km, "uf": uf, "seller_type": st, "asking_price": p, "listed_on": day}
             for eid, ver, km, uf, st, p in strada]
    res = ingest.ingest_listings(rows, replace_synthetic=False)
    assert res["inserted"] == len(rows), res
    return {"day": day}


# ---------- median core ----------

def test_median_uses_real_ads_and_drops_outliers(real_listings):
    v = median.value_used_median(TORO, 2022, 50000, "MG")
    assert v["valuation_source"] == "anuncios_reais"
    assert v["model"]["level"] == "median" and v["model"]["synthetic_share"] == 0.0
    assert v["n_ads"] == 8  # the 60k and 250k outliers are dropped
    assert 120000 < v["ads_median"] < 128000
    assert v["ads_low"] < v["ads_median"] < v["ads_high"]
    assert v["region"] == "SE" and v["market_value"] == v["ads_median"]


def test_median_prefers_same_version_level(real_listings):
    v = median.value_used_median(TORO, 2022, 50000, "MG", version_level="intermediaria")
    assert v["n_ads"] == 5 and not v["model"]["version_mixed"]  # only the 5 Freedom ads
    assert 124000 < v["ads_median"] < 128000
    v = median.value_used_median(TORO, 2022, 50000, "MG", version_level="topo")
    assert v["n_ads"] == 8 and v["model"]["version_mixed"]  # no Volcano ads: falls back, and says so


def test_median_widens_to_whole_country_when_region_is_thin(real_listings):
    v = median.value_used_median(STRADA, 2022, 45000, "SP")
    assert v["region"] == "BR" and v["n_ads"] == 9  # only 3 ads in SE, so it uses all 9
    assert 89000 < v["ads_median"] < 93000


def test_median_refuses_without_enough_ads(real_listings):
    with pytest.raises(LookupError):
        median.value_used_median("vw-gol", 2015, 100000, "MG")  # synthetic rows only: no real ads
    with pytest.raises(LookupError):
        median.value_used_median(TORO, 2019, 80000, "MG")  # family exists, but no real 2019 ads


def test_channels_are_labelled_estimates(real_listings):
    v = median.value_used_median(TORO, 2022, 50000, "MG")
    ch = v["channels"]
    assert ch["private_sale"]["value"] > ch["dealer_tradein"]["value"] > ch["instant_buyer"]["value"]
    assert ch["dealer_tradein"]["value"] == pytest.approx(v["ads_median"] * 0.82, abs=2)
    assert ch["instant_buyer"]["value"] == pytest.approx(v["ads_median"] * 0.79, abs=2)
    # Round 41 (Breno's decision, 2026-12-23): the private-sale channel now
    # carries the x0.95 realization factor, so its ratio_source is "prior"
    # like the other channels (it was "median" when the factor was 1.0).
    assert ch["private_sale"]["ratio_source"] == "prior"
    assert ch["dealer_tradein"]["ratio_source"] == "prior" and ch["instant_buyer"]["ratio_source"] == "prior"
    assert any("estimativa" in p for p in v["priors_used"])


def test_fipe_never_enters_the_calculation(real_listings):
    base = median.value_used_median(TORO, 2022, 50000, "MG")
    with_fipe = median.value_used_median(
        TORO, 2022, 50000, "MG",
        fipe_reference={"value": 999999, "month": "novembro de 2026",
                        "code_fipe": "001234-5", "label": "FIPE (média nacional)"})
    assert base["market_value"] == with_fipe["market_value"]
    assert base["ads_median"] == with_fipe["ads_median"]
    assert with_fipe["fipe_reference"]["value"] == 999999
    assert [k for k in base if "fipe" in k] == ["fipe_reference"]
    assert base["fipe_reference"] is None


def test_version_classifier_three_levels():
    assert ingest.classify_version("Volcano 2.2 Diesel") == "topo"
    assert ingest.classify_version("Freedom 1.8 AT") == "intermediaria"
    assert ingest.classify_version("Endurance 2.0 Diesel") == "entrada"
    assert ingest.classify_version("1.8 AT") is None


# ---------- webmotors adapter ----------

def test_webmotors_normalize_keeps_only_public_ad_data():
    raw = {"listing_id": 501234567, "make": "Fiat", "model": "Toro", "trim": "Freedom 1.8 AT",
           "year_manufacture": 2022, "year_model": 2022, "mileage_km": 48000, "price": 128900,
           "fipe_code": "001234-5", "fipe_price": 132000, "transmission": "Automática",
           "fuel": "Flex", "body_type": "Picape",
           "seller": {"type": "dealer", "is_dealer": True, "city": "Belo Horizonte", "state_code": "MG",
                      "street": "Av. X, 123", "zip": "30100-000", "cnpj": "12.345.678/0001-90"},
           "created_at": None}
    row = normalize(raw)
    assert row["uf"] == "MG" and row["seller_type"] == "dealer" and row["asking_price"] == 128900
    assert row["model_year"] == 2022 and row["km"] == 48000 and row["version"] == "Freedom 1.8 AT"
    assert row["source"] == "webmotors" and row["external_id"] == "501234567"
    assert not any(k in row for k in ("street", "zip", "cnpj", "phone", "plate"))
    assert normalize({**raw, "price": None}) is None
    assert normalize({**raw, "seller": {"is_dealer": False, "state_code": ""}}) is None


def _ingest_row(**over):
    # Corolla: no other test values it from listings, so the extra row cannot
    # move the Toro/Strada medians the other tests assert.
    row = {"source": "webmotors", "external_id": "WM-C1", "brand": "Toyota", "model": "Corolla",
           "version": "XEi 2.0", "model_year": 2021, "km": 50000, "uf": "SP",
           "seller_type": "dealer", "asking_price": 118000, "listed_on": "2026-11-10"}
    row.update(over)
    return row


def test_ingest_bad_row_does_not_abort_batch(real_listings):
    """Audit #6: km None is TypeError (int(float(None))), not ValueError —
    it used to roll back the whole family's batch."""
    res = ingest.ingest_listings([_ingest_row(external_id="WM-C-GOOD"),
                                  _ingest_row(external_id="WM-C-BAD", km=None)])
    assert res["inserted"] == 1 and res["invalid"] == 1


def test_ingest_rejects_bad_listed_on(real_listings):
    """Audit #7: a non-ISO date must be invalid at ingest, not a 500 in
    every later valuation."""
    res = ingest.ingest_listings([_ingest_row(external_id="WM-C-DATE", listed_on="2026/11/01")])
    assert res["inserted"] == 0 and res["invalid"] == 1


def test_webmotors_normalize_falls_back_to_today_on_bad_date():
    """Audit #7: the listing is real, only its date is unusable — keep the
    ad, date it today, instead of copying created_at verbatim."""
    raw = {"listing_id": 501234568, "make": "Fiat", "model": "Toro", "trim": "Freedom 1.8 AT",
           "year_model": 2022, "mileage_km": 48000, "price": 128900,
           "seller": {"is_dealer": True, "state_code": "MG"},
           "created_at": "2026/11/01T10:00:00"}
    row = normalize(raw)
    assert row is not None and row["listed_on"] == date.today().isoformat()


def test_market_endpoint_404_for_unknown_family(client):
    """Audit #4: unknown family is a 404, not a 500 on fam["brand"]."""
    assert client.get("/api/used/market/nao-existe").status_code == 404
    assert client.get("/api/used/market/fiat-toro").status_code == 200


# ---------- synthetic guard ----------

def test_synthetic_generate_refuses_when_disabled(monkeypatch):
    monkeypatch.setenv("CARROCERTO_SYNTHETIC", "0")
    with pytest.raises(RuntimeError):
        synthetic.generate()


# ---------- endpoint in median mode ----------

def test_endpoint_median_mode_shows_range_and_fipe_reference(client, real_listings, monkeypatch):
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    monkeypatch.setattr("app.valuation.fipe_ref.get_reference",
                        lambda b, m, y: {"value": 130000, "month": "novembro de 2026",
                                         "code_fipe": "001234-5", "label": "FIPE (média nacional)"})
    r = client.post("/api/used/valuation",
                    json={"family_id": TORO, "model_year": 2022, "km": 50000, "uf": "MG"})
    assert r.status_code == 200
    body = r.json()
    assert body["valuation_source"] == "anuncios_reais"
    assert body["ads_low"] < body["ads_median"] < body["ads_high"]
    assert body["fipe_reference"]["value"] == 130000
    assert body["market_value"] == body["ads_median"]


def test_endpoint_median_mode_refuses_without_ads(client, real_listings, monkeypatch):
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    monkeypatch.setattr("app.valuation.fipe_ref.get_reference", lambda b, m, y: None)
    r = client.post("/api/used/valuation",
                    json={"family_id": "vw-gol", "model_year": 2015, "km": 100000, "uf": "MG"})
    assert r.status_code == 422  # no valuation instead of an invented number


def test_engine_dispatches_by_mode(real_listings, monkeypatch):
    monkeypatch.setattr(config, "VALUATION_MODE", "regression")
    v = engine.value_used(TORO, 2022, 50000, "MG")
    assert v["model"]["level"] in ("family", "pooled-body")
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    v = engine.value_used(TORO, 2022, 50000, "MG")
    assert v["model"]["level"] == "median"


# ---------- daily collection (last: it writes real rows) ----------

class _FakeClient:
    def __init__(self, rows):
        self.rows = rows

    def search_all(self, make, model=None, year_min=None, year_max=None, max_pages=3, page_size=50,
                   condition=None):
        return [r for r in self.rows
                if r["brand"].upper() == make.upper() and (model is None or r["model"].upper() == model.upper())]


def test_collect_dry_run_counts_without_writing(real_listings):
    rows = [{"source": "webmotors", "external_id": "WM-DRY-1", "brand": "Fiat", "model": "Strada",
             "version": "Freedom 1.3", "model_year": 2022, "km": 30000, "uf": "SP",
             "seller_type": "dealer", "asking_price": 95000, "listed_on": "2026-11-12"}]
    with db.session() as con:
        before = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    out = collect_once(families=[STRADA], dry_run=True, client=_FakeClient(rows))
    assert out["status"] == "ok" and out["inserted"] == 1 and out["families"] == 1
    with db.session() as con:
        assert con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == before


def test_collect_writes_rows_and_records_the_run(real_listings):
    rows = [{"source": "webmotors", "external_id": "WM-C1", "brand": "Fiat", "model": "Strada",
             "version": "Freedom 1.3", "model_year": 2022, "km": 30000, "uf": "SP",
             "seller_type": "dealer", "asking_price": 95000, "listed_on": "2026-11-12"},
            {"source": "webmotors", "external_id": "WM-C2", "brand": "Fiat", "model": "Strada",
             "version": "Endurance 1.4", "model_year": 2022, "km": 45000, "uf": "MG",
             "seller_type": "private", "asking_price": 88000, "listed_on": "2026-11-12"}]
    out = collect_once(families=[STRADA], client=_FakeClient(rows))
    assert out["status"] == "ok" and out["inserted"] == 2
    with db.session() as con:
        run = con.execute("SELECT * FROM feed_runs WHERE source='webmotors' ORDER BY id DESC LIMIT 1").fetchone()
        assert run["status"] == "ok" and run["listings_inserted"] >= 2
        assert con.execute(
            "SELECT COUNT(*) FROM listings WHERE source='webmotors' AND family_id=? AND synthetic=0",
            (STRADA,)).fetchone()[0] >= 2


# ---------- collection resilience (vw-up: ReefAPI rejects 'UP!') ----------

def test_client_sends_up_without_bang():
    """The Webmotors engine rejects model 'UP!' (INVALID_PARAM) but accepts 'UP'."""
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "data": {"listings": []}, "meta": {}})

    client = WebmotorsClient(api_key="test-key",
                             client=httpx.Client(transport=httpx.MockTransport(handler)))
    rows, meta = client.search_listings("Volkswagen", "up!")
    assert sent["make"] == "VOLKSWAGEN" and sent["model"] == "UP"
    assert rows == []
    assert normalize_model("  up! ") == "up"
    assert normalize_model("Toro") == "Toro"
    assert normalize_model(None) is None
    assert normalize_model("!") is None


class _FlakyClient:
    """Raises ReefAPIError for the models in fail_on, returns rows otherwise."""

    def __init__(self, rows, fail_on=()):
        self.rows = rows
        self.fail_on = {m.upper() for m in fail_on}

    def search_all(self, make, model=None, year_min=None, year_max=None, max_pages=3, page_size=50,
                   condition=None):
        if model is not None and model.upper() in self.fail_on:
            raise ReefAPIError(f"ReefAPI devolveu erro: model '{model}' rejected")
        return [r for r in self.rows
                if r["brand"].upper() == make.upper() and (model is None or r["model"].upper() == model.upper())]


def test_collect_continues_when_one_family_fails(real_listings):
    rows = [{"source": "webmotors", "external_id": "WM-F1", "brand": "Fiat", "model": "Strada",
             "version": "Freedom 1.3", "model_year": 2022, "km": 30000, "uf": "SP",
             "seller_type": "dealer", "asking_price": 95000, "listed_on": "2026-11-12"}]
    out = collect_once(families=[TORO, STRADA], client=_FlakyClient(rows, fail_on={"TORO"}))
    assert out["status"] == "ok"
    assert out["inserted"] == 1 and out["families"] == 1
    assert [f["family_id"] for f in out["failed_families"]] == [TORO]
    assert "failed families" in out["error"] and TORO in out["error"]
    with db.session() as con:
        run = con.execute("SELECT * FROM feed_runs WHERE id=?", (out["run_id"],)).fetchone()
        assert run["status"] == "ok" and "failed families" in (run["error"] or "")


def test_collect_errors_when_every_family_fails(real_listings):
    out = collect_once(families=[TORO, STRADA], client=_FlakyClient([], fail_on={"TORO", "STRADA"}))
    assert out["status"] == "error"
    assert out["families"] == 0 and out["inserted"] == 0
    assert {f["family_id"] for f in out["failed_families"]} == {TORO, STRADA}
    assert "failed families" in out["error"]
    with db.session() as con:
        run = con.execute("SELECT * FROM feed_runs WHERE id=?", (out["run_id"],)).fetchone()
        assert run["status"] == "error"


# ---------- model-name mapping (makes_models spellings, probed 2026-12-06) ----------

@pytest.mark.parametrize("catalog,expected", [
    ("Onix Plus", "ONIX"),
    ("SW4", "HILUX SW4"),
    ("City Hatchback", "CITY"),
    ("City Sedan", "CITY"),
    ("Omoda 5", "5"),
    ("Omoda 7", "7"),
    ("Jaecoo 5", "5"),
    ("Jaecoo 7", "7"),
    ("Toro", "Toro"),       # unchanged names pass through
    ("  up! ", "up"),       # trailing '!' still stripped first
])
def test_normalize_model_maps_catalog_names_to_webmotors(catalog, expected):
    assert normalize_model(catalog) == expected


def test_client_sends_mapped_model_spellings():
    """SW4 goes out as HILUX SW4 and Omoda 5 as bare '5' (the exact makes_models spellings)."""
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "data": {"listings": []}, "meta": {}})

    client = WebmotorsClient(api_key="test-key",
                             client=httpx.Client(transport=httpx.MockTransport(handler)))
    client.search_listings("Toyota", "SW4")
    assert sent["model"] == "HILUX SW4"
    client.search_listings("Omoda", "Omoda 5")
    assert sent["model"] == "5"
    client.search_listings("Honda", "City Hatchback")
    assert sent["model"] == "CITY"


# ---------- shared-model attribution ----------

def _resolver(real_listings):
    with db.session() as con:
        return ingest.FamilyResolver(con)


def test_attribute_row_splits_onix_by_trim(real_listings):
    resolver = _resolver(real_listings)
    fam = {"family_id": "gm-onixplus", "brand": "Chevrolet", "model": "Onix Plus"}
    sedan = {"brand": "Chevrolet", "model": "ONIX", "version": "1.0 Turbo Flex Plus LT Automático"}
    hatch = {"brand": "Chevrolet", "model": "ONIX", "version": "1.0 Turbo Flex LT Automático"}
    assert _attribute_row(resolver, fam, sedan) == "gm-onixplus"
    assert _attribute_row(resolver, fam, hatch) == "gm-onix"
    assert _attribute_row(resolver, fam, {"brand": "Chevrolet", "model": "ONIX", "version": ""}) is None


def test_attribute_row_splits_city_by_trim(real_listings):
    resolver = _resolver(real_listings)
    fam = {"family_id": "auto-honda-city-hatchback", "brand": "Honda", "model": "City Hatchback"}
    hatch = {"brand": "Honda", "model": "CITY", "version": "1.5 i-VTEC Flex Hatch EX CVT"}
    sedan = {"brand": "Honda", "model": "CITY", "version": "1.5 EXL 16V Flex 4P Automático"}
    assert _attribute_row(resolver, fam, hatch) == "auto-honda-city-hatchback"
    assert _attribute_row(resolver, fam, sedan) == "auto-honda-city-sedan"
    assert _attribute_row(resolver, fam, {"brand": "Honda", "model": "CITY", "version": ""}) is None


def test_attribute_row_falls_back_to_searched_family_for_bare_models(real_listings):
    resolver = _resolver(real_listings)
    fam = {"family_id": "auto-omoda-omoda-5", "brand": "Omoda", "model": "Omoda 5"}
    row = {"brand": "Omoda", "model": "5", "version": "1.5 TGDI HEV Prestige DHT"}
    assert resolver.resolve("Omoda", "5") is None  # no alias matches a bare number
    assert _attribute_row(resolver, fam, row) == "auto-omoda-omoda-5"


def test_attribute_row_leaves_resolvable_rows_to_the_resolver(real_listings):
    resolver = _resolver(real_listings)
    fam = {"family_id": TORO, "brand": "Fiat", "model": "Toro"}
    row = {"brand": "Fiat", "model": "Toro", "version": "Freedom 1.8 AT"}
    assert _attribute_row(resolver, fam, row) is None


class _NormalizingFakeClient:
    """Mimics the real client: normalizes the requested model, then returns the
    rows of that (normalized) model for the requested make."""

    def __init__(self, rows):
        self.rows = rows

    def search_all(self, make, model=None, year_min=None, year_max=None, max_pages=3, page_size=50,
                   condition=None):
        sent = normalize_model(model) if model else None
        return [r for r in self.rows
                if r["brand"].upper() == make.upper()
                and (sent is None or r["model"].upper() == sent.upper())]


_MAP_FAMILIES = ["gm-onix", "gm-onixplus", "tyt-sw4", "auto-honda-city-hatchback",
                 "auto-honda-city-sedan", "auto-omoda-omoda-5", "auto-omoda-omoda-7",
                 "auto-jaecoo-jaecoo-5", "auto-jaecoo-jaecoo-7"]

_MAP_ROWS = [
    ("WM-M1", "Chevrolet", "ONIX", "1.0 Turbo Flex Plus LT Automático", 115000, "gm-onixplus"),
    ("WM-M2", "Chevrolet", "ONIX", "1.0 Turbo Flex LT Automático", 98000, "gm-onix"),
    ("WM-M3", "Toyota", "HILUX SW4", "2.8 SRX Diesel", 320000, "tyt-sw4"),
    ("WM-M4", "Honda", "CITY", "1.5 i-VTEC Flex Hatch EX CVT", 105000, "auto-honda-city-hatchback"),
    ("WM-M5", "Honda", "CITY", "1.5 EXL 16V Flex 4P Automático", 108000, "auto-honda-city-sedan"),
    ("WM-M6", "Omoda", "5", "1.5 TGDI HEV Prestige DHT", 175000, "auto-omoda-omoda-5"),
    ("WM-M7", "Omoda", "7", "1.5 TGDI HEV Luxury DHT", 210000, "auto-omoda-omoda-7"),
    ("WM-M8", "Jaecoo", "5", "1.6 Turbo Comfort", 165000, "auto-jaecoo-jaecoo-5"),
    ("WM-M9", "Jaecoo", "7", "1.5 TGDI PHEV Luxury DHT", 230000, "auto-jaecoo-jaecoo-7"),
]


def test_collect_attributes_all_eight_mapped_families(real_listings):
    rows = [{"source": "webmotors", "external_id": eid, "brand": b, "model": m, "version": ver,
             "model_year": 2024, "km": 20000, "uf": "MG", "seller_type": "dealer",
             "asking_price": p, "listed_on": "2026-11-12"}
            for eid, b, m, ver, p, _ in _MAP_ROWS]
    out = collect_once(families=_MAP_FAMILIES, client=_NormalizingFakeClient(rows))
    assert out["status"] == "ok" and out["inserted"] == len(_MAP_ROWS)
    assert out["families"] == len(_MAP_FAMILIES)
    assert not out.get("failed_families")
    with db.session() as con:
        for eid, _b, _m, _ver, _p, fid in _MAP_ROWS:
            n = con.execute(
                "SELECT COUNT(*) FROM listings WHERE source='webmotors' AND external_id=? AND family_id=? AND synthetic=0",
                (eid, fid)).fetchone()[0]
            assert n == 1, (eid, fid)


# ---------- collect endpoint: families param ----------

def test_collect_endpoint_accepts_families_param(client, monkeypatch):
    calls = {}

    def fake_collect_once(families=None, dry_run=False, client=None, condition=None,
                          year_min=None, year_max=None):
        calls.update(families=families, condition=condition, year_min=year_min, year_max=year_max)
        return {"run_id": 1, "status": "ok", "inserted": 0, "families": len(families or [])}

    class _SyncThread:
        def __init__(self, target=None, kwargs=None, daemon=None):
            self._target, self._kwargs = target, kwargs or {}

        def start(self):
            self._target(**self._kwargs)

    monkeypatch.setattr("app.valuation.collect.collect_once", fake_collect_once)
    monkeypatch.setattr("threading.Thread", _SyncThread)
    # In tests ADMIN_TOKEN is empty (no env var, no secrets.json entry), so the
    # admin is disabled; give the app a token for this test only.
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-admin-token")
    headers = {"X-Admin-Token": "test-admin-token"}
    r = client.post("/api/admin/listings/collect?families=gm-onixplus,tyt-sw4", headers=headers)
    assert r.status_code == 200
    assert calls["families"] == ["gm-onixplus", "tyt-sw4"]
    assert r.json()["families"] == ["gm-onixplus", "tyt-sw4"]
    r = client.post("/api/admin/listings/collect", headers=headers)
    assert r.status_code == 200
    assert calls["families"] is None  # no param -> full run, unchanged behavior

# ---------- re-attribution of existing rows ----------

def test_split_family_by_trim():
    assert split_family_by_trim("Chevrolet", "ONIX", "1.0 Turbo Flex Plus LT Automático") == "gm-onixplus"
    assert split_family_by_trim("Chevrolet", "ONIX", "1.0 Turbo Flex LT Automático") == "gm-onix"
    assert split_family_by_trim("Chevrolet", "ONIX", "") is None
    assert split_family_by_trim("Honda", "CITY", "1.5 i-VTEC Flex Hatch EX CVT") == "auto-honda-city-hatchback"
    assert split_family_by_trim("Honda", "CITY", "1.5 EXL 16V Flex 4P Automático") == "auto-honda-city-sedan"
    assert split_family_by_trim("Honda", "CITY", "") is None
    assert split_family_by_trim("Fiat", "Toro", "Freedom 1.8 AT") is None


# (external_id, family_id as collected, version_text, family_id after re-attribution)
_RA_ROWS = [
    ("WM-RA1", "gm-onix", "1.0 Turbo Flex Plus LT Automático", "gm-onixplus"),
    ("WM-RA2", "gm-onix", "1.0 Turbo Flex LT Automático", "gm-onix"),
    ("WM-RA3", "gm-onix", "", "gm-onix"),  # no trim -> untouched, never guessed
    ("WM-RA4", "honda-city", "1.5 i-VTEC Flex Hatch EX CVT", "auto-honda-city-hatchback"),
    ("WM-RA5", "honda-city", "1.5 EXL 16V Flex 4P Automático", "auto-honda-city-sedan"),
    ("WM-RA6", "honda-city", "", "honda-city"),  # no trim -> untouched
    ("WM-RA7", "auto-honda-city-sedan", "1.5 i-VTEC Flex Hatch Touring CVT", "auto-honda-city-hatchback"),
    ("WM-RA8", "gm-onixplus", "1.0 Turbo Flex LT Automático", "gm-onix"),  # hatch row in the sedan family moves back
]


def _seed_reattribute_rows(con):
    for eid, fid, ver, _ in _RA_ROWS:
        con.execute(
            """INSERT OR REPLACE INTO listings
               (source, external_id, family_id, version_text, model_year, km, uf,
                seller_type, asking_price, listed_on, synthetic)
               VALUES ('webmotors', ?, ?, ?, 2024, 20000, 'MG', 'dealer', 100000, '2026-11-12', 0)""",
            (eid, fid, ver))


def test_reattribute_moves_misplaced_rows_and_is_idempotent(real_listings):
    with db.session() as con:
        _seed_reattribute_rows(con)
        out = reattribute_listings(con)
    assert out["moved"] == {"gm-onixplus": 1, "auto-honda-city-hatchback": 2,
                            "auto-honda-city-sedan": 1, "gm-onix": 1}
    assert out["moved_total"] == 5
    with db.session() as con:
        for eid, _fid, _ver, expected in _RA_ROWS:
            got = con.execute(
                "SELECT family_id FROM listings WHERE source='webmotors' AND external_id=?",
                (eid,)).fetchone()[0]
            assert got == expected, (eid, got)
        out2 = reattribute_listings(con)
    assert out2["moved"] == {} and out2["moved_total"] == 0  # second run moves nothing


def test_reattribute_endpoint_requires_admin_and_returns_counts(client, monkeypatch):
    monkeypatch.setattr("app.valuation.collect.reattribute_listings",
                        lambda con: {"examined": 10, "moved": {"gm-onixplus": 3},
                                     "moved_total": 3, "untouched": 7})
    r = client.post("/api/admin/listings/reattribute")
    assert r.status_code == 403  # no token -> admin disabled in tests
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-admin-token")
    r = client.post("/api/admin/listings/reattribute", headers={"X-Admin-Token": "test-admin-token"})
    assert r.status_code == 200
    assert r.json() == {"examined": 10, "moved": {"gm-onixplus": 3},
                        "moved_total": 3, "untouched": 7}


# ---------- 0 km collection (condition='new') ----------

def test_client_sends_condition_new():
    """The ReefAPI search takes condition=new (0 km) / used; omitted it returns both."""
    payloads = []

    def handler(request):
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "data": {"listings": []}, "meta": {}})

    client = WebmotorsClient(api_key="test-key",
                             client=httpx.Client(transport=httpx.MockTransport(handler)))
    rows, _ = client.search_listings("Fiat", "Toro", condition="new")
    assert payloads[-1]["condition"] == "new" and rows == []
    rows, _ = client.search_listings("Fiat", "Toro")
    assert "condition" not in payloads[-1]  # used run omits it: behaviour unchanged
    with pytest.raises(ReefAPIError):
        client.search_listings("Fiat", "Toro", condition="bogus")


def test_webmotors_normalize_marks_new_cars():
    base = {"listing_id": 1, "make": "Fiat", "model": "Toro", "trim": "Volcano",
            "year_model": 2026, "mileage_km": 0, "price": 190000,
            "seller": {"is_dealer": True, "state_code": "SP"}, "created_at": "2026-12-01"}
    assert normalize({**base, "condition_new": True})["condition"] == "new"
    assert normalize({**base, "condition": "new"})["condition"] == "new"
    assert normalize({**base, "condition": "used"})["condition"] == "used"
    assert normalize(base)["condition"] == "used"  # no condition info -> a used ad


class _RecordingFakeClient(_FakeClient):
    def __init__(self, rows):
        super().__init__(rows)
        self.calls = []

    def search_all(self, make, model=None, year_min=None, year_max=None, max_pages=3, page_size=50,
                   condition=None):
        self.calls.append({"make": make, "model": model, "year_min": year_min,
                           "year_max": year_max, "condition": condition})
        return super().search_all(make, model, year_min, year_max, max_pages, page_size, condition)


def test_collect_0km_stores_new_rows_and_never_purges_synthetic(real_listings):
    rows = [{"source": "webmotors", "external_id": "WM-0KM-1", "brand": "Fiat", "model": "Strada",
             "version": "Freedom 1.3", "model_year": 2026, "km": 0, "uf": "SP",
             "seller_type": "dealer", "asking_price": 118000, "listed_on": "2026-12-05",
             "condition": "new"}]
    with db.session() as con:
        synth_before = con.execute(
            "SELECT COUNT(*) FROM listings WHERE family_id=? AND synthetic=1", (STRADA,)).fetchone()[0]
    out = collect_once(families=[STRADA], condition="new", client=_FakeClient(rows))
    assert out["status"] == "ok" and out["inserted"] == 1 and out["condition"] == "new"
    with db.session() as con:
        run = con.execute("SELECT * FROM feed_runs WHERE id=?", (out["run_id"],)).fetchone()
        assert run["source"] == "webmotors-0km"
        assert con.execute(
            "SELECT condition FROM listings WHERE external_id='WM-0KM-1'").fetchone()[0] == "new"
        synth_after = con.execute(
            "SELECT COUNT(*) FROM listings WHERE family_id=? AND synthetic=1", (STRADA,)).fetchone()[0]
        assert synth_after == synth_before  # a 0 km run never purges the used bootstrap


def test_collect_0km_uses_scope_years(real_listings):
    fake = _RecordingFakeClient([])
    out = collect_once(families=[STRADA], condition="new", dry_run=True, client=fake)
    assert out["status"] == "ok" and out["families"] == 1
    assert fake.calls and fake.calls[0]["condition"] == "new"
    assert fake.calls[0]["year_min"] == 2026 and fake.calls[0]["year_max"] == 2027
    with pytest.raises(ValueError):
        collect_once(families=[STRADA], condition="bogus", dry_run=True, client=fake)


def test_median_ignores_new_car_ads(real_listings):
    """Five 0 km Toro ads at prices that would move the median must not move it."""
    before = median.value_used_median(TORO, 2022, 50000, "MG")
    rows = [{"source": "webmotors", "external_id": f"WM-0KM-M{i}", "brand": "Fiat", "model": "Toro",
             "version": "Freedom 1.8 AT", "model_year": 2022, "km": 0, "uf": "MG",
             "seller_type": "dealer", "asking_price": p, "listed_on": real_listings["day"],
             "condition": "new"} for i, p in enumerate([50000, 60000, 300000, 280000, 55000])]
    res = ingest.ingest_listings(rows, replace_synthetic=False)
    assert res["inserted"] == 5
    after = median.value_used_median(TORO, 2022, 50000, "MG")
    assert after["market_value"] == before["market_value"] and after["n_ads"] == before["n_ads"]


def test_market_coverage_reports_0km_separately(real_listings):
    from app.valuation.ingest import market_coverage
    rows = [{"source": "webmotors", "external_id": "WM-0KM-C1", "brand": "Fiat", "model": "Strada",
             "version": "Freedom 1.3", "model_year": 2026, "km": 0, "uf": "SP",
             "seller_type": "dealer", "asking_price": 118000, "listed_on": "2026-12-05",
             "condition": "new"}]
    cov_before = market_coverage()
    res = ingest.ingest_listings(rows, replace_synthetic=False)
    assert res["inserted"] == 1
    cov_after = market_coverage()
    assert cov_after["novos_0km"]["reais"] == cov_before["novos_0km"]["reais"] + 1
    assert cov_after["listings"]["reais"] == cov_before["listings"]["reais"]  # used count untouched
    assert cov_after["ultima_coleta_0km"] is None or cov_after["ultima_coleta_0km"]["source"] == "webmotors-0km"


def test_collect_endpoint_accepts_condition_param(client, monkeypatch):
    calls = {}

    def fake_collect_once(families=None, dry_run=False, client=None, condition=None,
                          year_min=None, year_max=None):
        calls.update(condition=condition, year_min=year_min, year_max=year_max)
        return {"run_id": 1, "status": "ok", "inserted": 0, "families": 0}

    class _SyncThread:
        def __init__(self, target=None, kwargs=None, daemon=None):
            self._target, self._kwargs = target, kwargs or {}

        def start(self):
            self._target(**self._kwargs)

    monkeypatch.setattr("app.valuation.collect.collect_once", fake_collect_once)
    monkeypatch.setattr("threading.Thread", _SyncThread)
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-admin-token")
    headers = {"X-Admin-Token": "test-admin-token"}
    r = client.post("/api/admin/listings/collect?condition=new&year_min=2026&year_max=2027", headers=headers)
    assert r.status_code == 200
    assert calls["condition"] == "new" and calls["year_min"] == 2026 and calls["year_max"] == 2027
    assert r.json()["condition"] == "new"
    r = client.post("/api/admin/listings/collect?condition=bogus", headers=headers)
    assert r.status_code == 400
