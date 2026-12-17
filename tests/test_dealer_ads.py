"""Tests for Instagram dealer-ads monitoring (Meta Ad Library via Apify).

The shared test DB comes from tests/test_core.py (CARROCERTO_DB). No test
touches the network: the Apify client is exercised through httpx.MockTransport
and collect_once through fake clients. No token is ever needed.
"""
import json
import os
import tempfile

# Standalone runs (pytest tests/test_dealer_ads.py alone) must not touch the
# repo database: mirror test_core.py's env setup when it hasn't run yet.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.dealer_ads import collect as dealer_collect
from app.dealer_ads.apify import ApifyClient, ApifyError, is_instagram, normalize_ad
from app.dealer_ads.queries import DEFAULT_QUERIES, load_catalog_queries
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


RAW_TORO = {
    "ad_archive_id": "111",
    "page_name": "Fiat Sinal BH",
    "page_id": "12345",
    "is_active": True,
    "start_date_iso": "2026-12-01",
    "publisher_platform": ["facebook", "instagram"],
    "display_format": "IMAGE",
    "ad_text": "Fiat Toro Volcano com taxa zero!",
    "title": "Toro Volcano",
    "cta_text": "Saiba mais",
    "link_url": "https://example.com/toro",
    "ad_library_url": "https://www.facebook.com/ads/library/?id=111",
    "image_urls": ["https://example.com/img.jpg"],
}

RAW_FACEBOOK_ONLY = dict(RAW_TORO, ad_archive_id="222",
                         publisher_platform=["facebook"],
                         ad_text="Só no Facebook")


class FakeClient:
    """Stands in for ApifyClient: returns canned rows per keyword search."""

    def __init__(self, rows_by_term=None, fail_terms=()):
        self.rows_by_term = rows_by_term or {}
        self.fail_terms = set(fail_terms)

    def run_search(self, terms, country="BR", max_ads=100, **kwargs):
        if any(t in self.fail_terms for t in terms):
            raise ApifyError("actor run failed")
        out = []
        for t in terms:
            out.extend(self.rows_by_term.get(t, []))
        return out[:max_ads]


def _seed(rows, query="Fiat Toro", brand="Fiat", model="Toro"):
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
        n, u = dealer_collect.store_ads(con, rows, query, brand, model)
    return n, u


# ---------- normalize ----------

def test_normalize_ad_maps_apify_row():
    row = normalize_ad(RAW_TORO, "Fiat Toro", "Fiat", "Toro")
    assert row["ad_archive_id"] == "111"
    assert row["platform"] == "facebook,instagram"
    assert row["page_name"] == "Fiat Sinal BH"
    assert row["ad_text"] == "Fiat Toro Volcano com taxa zero!"
    assert row["is_active"] == 1
    assert is_instagram(row) is True
    assert json.loads(row["raw_json"])["ad_archive_id"] == "111"


def test_normalize_ad_accepts_camel_case_and_unknown_platform():
    raw = {"adArchiveId": "333", "pageName": "Fiat X",
           "startDateIso": "2026-12-02", "adText": "Titano"}
    row = normalize_ad(raw, "Fiat Titano", "Fiat", "Titano")
    assert row["ad_archive_id"] == "333"
    assert row["platform"] == "unknown"
    assert is_instagram(row) is True  # unknown platforms are kept, not guessed


def test_normalize_ad_rejects_rows_without_id():
    assert normalize_ad({"ad_text": "no id"}, "Fiat Toro", "Fiat", "Toro") is None


def test_non_instagram_ad_is_filtered_out():
    row = normalize_ad(RAW_FACEBOOK_ONLY, "Fiat Toro", "Fiat", "Toro")
    assert is_instagram(row) is False


# ---------- storage ----------

def test_store_ads_upsert_keeps_first_seen():
    rows = [normalize_ad(RAW_TORO, "Fiat Toro", "Fiat", "Toro")]
    n, u = _seed(rows)
    assert (n, u) == (1, 0)
    with db.session() as con:
        first = dict(con.execute("SELECT first_seen, last_seen, ad_text FROM dealer_ads").fetchone())
    changed = [normalize_ad(dict(RAW_TORO, ad_text="Novo texto"), "Fiat Toro", "Fiat", "Toro")]
    with db.session() as con:
        n, u = dealer_collect.store_ads(con, changed, "Fiat Toro", "Fiat", "Toro",
                                        now="2026-12-06T12:00:00+00:00")
    assert (n, u) == (0, 1)
    with db.session() as con:
        after = dict(con.execute("SELECT first_seen, last_seen, ad_text FROM dealer_ads").fetchone())
    assert after["first_seen"] == first["first_seen"]
    assert after["last_seen"] == "2026-12-06T12:00:00+00:00"
    assert after["ad_text"] == "Novo texto"


# ---------- collect ----------

def test_collect_once_with_fake_client_writes_and_records_run():
    fake = FakeClient(rows_by_term={"Fiat Toro": [RAW_TORO, RAW_FACEBOOK_ONLY],
                                    "Fiat Titano": [dict(RAW_TORO, ad_archive_id="444",
                                                         ad_text="Titano chegou")]})
    queries = [q for q in DEFAULT_QUERIES if q["model"] in ("Toro", "Titano")]
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
    out = dealer_collect.collect_once(queries=queries, client=fake)
    assert out["status"] == "ok"
    assert out["queries"] == 2
    assert out["seen"] == 2  # the Facebook-only Toro ad is filtered out
    assert out["new"] == 2
    with db.session() as con:
        assert con.execute("SELECT COUNT(*) FROM dealer_ads").fetchone()[0] == 2
        run = con.execute("SELECT status, ads_new FROM dealer_ad_runs").fetchone()
    assert tuple(run) == ("ok", 2)


def test_collect_once_dry_run_counts_without_writing():
    fake = FakeClient(rows_by_term={"Fiat Toro": [RAW_TORO]})
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
    out = dealer_collect.collect_once(
        queries=[q for q in DEFAULT_QUERIES if q["model"] == "Toro"],
        dry_run=True, client=fake)
    assert out["status"] == "ok" and out["seen"] == 1 and out["new"] == 0
    with db.session() as con:
        assert con.execute("SELECT COUNT(*) FROM dealer_ads").fetchone()[0] == 0


def test_collect_once_missing_token_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(config, "APIFY_TOKEN", "")
    with pytest.raises(ApifyError, match="APIFY_TOKEN is not set"):
        ApifyClient()


def test_collect_once_query_failure_does_not_kill_sweep():
    fake = FakeClient(rows_by_term={"Fiat Toro": [RAW_TORO]}, fail_terms={"Fiat Titano"})
    queries = [q for q in DEFAULT_QUERIES if q["model"] in ("Toro", "Titano")]
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
    out = dealer_collect.collect_once(queries=queries, client=fake)
    assert out["status"] == "ok"
    assert out["queries"] == 1
    assert out["failed_queries"][0]["query"] == "Fiat Titano"
    assert "failed queries: Fiat Titano" in out["error"]


def test_collect_once_all_queries_failing_is_error():
    fake = FakeClient(fail_terms={"Fiat Toro", "Fiat Titano"})
    queries = [q for q in DEFAULT_QUERIES if q["model"] in ("Toro", "Titano")]
    out = dealer_collect.collect_once(queries=queries, client=fake)
    assert out["status"] == "error" and out["queries"] == 0


def test_collect_once_run_row_is_visible_while_running():
    """Audit #1: the run row is written up front with status='running', so a
    sweep killed mid-run still shows up and keeps its finished queries."""
    seen = {}

    class WatchingClient(FakeClient):
        def run_search(self, terms, country="BR", max_ads=100, **kwargs):
            with db.session() as con:
                row = con.execute(
                    "SELECT status FROM dealer_ad_runs ORDER BY id DESC LIMIT 1").fetchone()
            seen["during"] = row[0] if row else None
            return super().run_search(terms, country=country, max_ads=max_ads)

    fake = WatchingClient(rows_by_term={"Fiat Toro": [RAW_TORO]})
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
    out = dealer_collect.collect_once(
        queries=[q for q in DEFAULT_QUERIES if q["model"] == "Toro"], client=fake)
    assert out["status"] == "ok"
    assert seen["during"] == "running"
    with db.session() as con:
        run = con.execute("SELECT status, finished_at FROM dealer_ad_runs").fetchone()
    assert run["status"] == "ok" and run["finished_at"]


def test_collect_once_missing_token_records_error_run(monkeypatch):
    monkeypatch.setattr(config, "APIFY_TOKEN", "")
    with db.session() as con:
        con.execute("DELETE FROM dealer_ad_runs")
    out = dealer_collect.collect_once(
        queries=[q for q in DEFAULT_QUERIES if q["model"] == "Toro"])
    assert out["status"] == "error" and "APIFY_TOKEN" in out["error"]
    with db.session() as con:
        run = con.execute("SELECT status FROM dealer_ad_runs").fetchone()
    assert run[0] == "error"


def test_collect_once_interrupted_sweep_keeps_finished_queries():
    """Audit #1: a kill mid-sweep (BaseException, e.g. a redeploy) keeps the
    queries already committed and leaves the run row as an error."""
    class DyingClient(FakeClient):
        def run_search(self, terms, country="BR", max_ads=100, **kwargs):
            if any("Titano" in t for t in terms):
                raise KeyboardInterrupt("redeploy")
            return super().run_search(terms, country=country, max_ads=max_ads)

    fake = DyingClient(rows_by_term={"Fiat Toro": [RAW_TORO],
                                     "Fiat Titano": [dict(RAW_TORO, ad_archive_id="444")]})
    by_model = {q["model"]: q for q in DEFAULT_QUERIES}
    queries = [by_model["Toro"], by_model["Titano"]]  # Toro first: it must commit before the kill
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
    with pytest.raises(KeyboardInterrupt):
        dealer_collect.collect_once(queries=queries, client=fake)
    with db.session() as con:
        assert con.execute("SELECT COUNT(*) FROM dealer_ads").fetchone()[0] == 1
        run = con.execute("SELECT status, ads_new FROM dealer_ad_runs").fetchone()
    assert tuple(run) == ("error", 1)


# ---------- Apify client (mocked transport) ----------

def _mock_transport(status_map):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/runs") and request.method == "POST":
            return httpx.Response(200, json={"data": {"id": "run1", "defaultDatasetId": "ds1"}})
        if request.url.path.endswith("/actor-runs/run1"):
            return httpx.Response(200, json={"data": {"status": "SUCCEEDED"}})
        if "/datasets/ds1/items" in request.url.path:
            return httpx.Response(200, json=[RAW_TORO])
        return httpx.Response(404, json={})
    return httpx.MockTransport(handler)


def test_apify_client_run_flow_returns_items():
    client = ApifyClient(api_key="fake-token",
                         client=httpx.Client(transport=_mock_transport({})))
    rows = client.run_search(["Fiat Toro"], max_ads=10, poll_s=0)
    assert len(rows) == 1 and rows[0]["ad_archive_id"] == "111"


def test_apify_client_rejects_bad_token():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={})
    client = ApifyClient(api_key="bad-token",
                         client=httpx.Client(transport=httpx.MockTransport(handler)))
    with pytest.raises(ApifyError, match="401/403"):
        client.run_search(["Fiat Toro"], poll_s=0)


# ---------- admin endpoint ----------

def test_admin_dealer_ads_endpoint(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-token")
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")
        dealer_collect.store_ads(
            con, [normalize_ad(RAW_TORO, "Fiat Toro", "Fiat", "Toro")],
            "Fiat Toro", "Fiat", "Toro")
        dealer_collect.store_ads(
            con, [normalize_ad(dict(RAW_TORO, ad_archive_id="555", ad_text="Strada"),
                               "Fiat Strada", "Fiat", "Strada")],
            "Fiat Strada", "Fiat", "Strada")
    r = client.get("/api/admin/dealer-ads", headers={"X-Admin-Token": "test-token"})
    assert r.status_code == 200
    body = r.json()
    assert body["by_model"][0]["brand"] == "Fiat"
    assert {a["model"] for a in body["ads"]} == {"Toro", "Strada"}
    r = client.get("/api/admin/dealer-ads?model=Toro", headers={"X-Admin-Token": "test-token"})
    assert [a["model"] for a in r.json()["ads"]] == ["Toro"]
    r = client.get("/api/admin/dealer-ads", headers={"X-Admin-Token": "wrong"})
    assert r.status_code == 403


def test_catalog_watchlist_covers_the_full_catalog():
    # 187 versions in data/catalog_new.csv collapse to 98 unique brand+model pairs.
    assert len(DEFAULT_QUERIES) == 107
    pairs = [(q["brand"], q["model"]) for q in DEFAULT_QUERIES]
    assert len(set(pairs)) == len(pairs)  # no duplicate (brand, model)
    # Round 23 (F7): the term is "Brand Model", except when the model
    # already starts with the brand as a whole word ("Omoda 5", "Jaecoo 7")
    # — the doubled "Omoda Omoda 5" matched almost nothing. Ram's "Rampage"
    # only starts with the letters R-a-m and keeps "Ram Rampage".
    assert all(q["terms"] == [q["model"] if q["model"].lower().startswith(q["brand"].lower() + " ")
                              else f"{q['brand']} {q['model']}"] for q in DEFAULT_QUERIES)
    models = {q["model"] for q in DEFAULT_QUERIES}
    for wanted in ("Titano", "Toro", "Strada", "Montana", "Hilux", "Ranger", "S10",
                   "Onix", "HB20", "Dolphin", "Corolla", "Kicks"):
        assert wanted in models


def test_load_catalog_queries_dedupes_versions(tmp_path):
    path = tmp_path / "catalog.csv"
    path.write_text("id,brand,model,version\n"
                    "a,Fiat,Toro,Volcano\n"
                    "b,Fiat,Toro,Endurance\n"
                    "c,Fiat,Argo,Drive\n"
                    "d,,,\n", encoding="utf-8")
    queries = load_catalog_queries(path)
    assert queries == [{"brand": "Fiat", "model": "Argo", "terms": ["Fiat Argo"]},
                       {"brand": "Fiat", "model": "Toro", "terms": ["Fiat Toro"]}]
