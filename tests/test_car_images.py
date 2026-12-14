"""Tests for the CarImagesAPI proxy endpoint (GET /api/car-image).

The endpoint 302-redirects to the provider's image URL using the key from the
CARIMAGES_API_KEY environment variable (never from a file). With no key it
answers 503 so the frontend can fall back (the <img> hides itself on error).
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_car_image_redirects_when_key_set(client, monkeypatch):
    monkeypatch.setenv("CARIMAGES_API_KEY", "ci_test_key")
    r = client.get("/api/car-image?brand=Fiat&model=Argo", follow_redirects=False)
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith("https://carimagesapi.com/image?")
    assert "make=Fiat" in loc
    assert "model=Argo" in loc
    assert "year=2026" in loc
    assert "view=front34" in loc
    assert "width=800" in loc


def test_car_image_503_when_key_unset(client, monkeypatch):
    monkeypatch.delenv("CARIMAGES_API_KEY", raising=False)
    r = client.get("/api/car-image?brand=Fiat&model=Argo")
    assert r.status_code == 503
    assert "CARIMAGES_API_KEY" in r.json()["detail"]


def test_car_image_url_encodes_brand_and_model(client, monkeypatch):
    monkeypatch.setenv("CARIMAGES_API_KEY", "ci_test_key")
    r = client.get("/api/car-image", params={"brand": "Citroën", "model": "C3 Aircross"},
                   follow_redirects=False)
    assert r.status_code == 302
    assert "Citro%C3%ABn" in r.headers["location"]
    assert "make=Citro" in r.headers["location"]


def test_car_image_override_beats_the_api_for_the_seven_wrong_renders(client, monkeypatch):
    """CarImagesAPI serves the wrong car for Haval H6 (old generation), Haval H9 (a Hover H3),
    Citroën C3 (the European C3), Citroën Basalt (a C3 Aircross), GWM Ora 5 (the Ora/ES11),
    Geely EX2 (the old GC2/Panda hatch) and BYD Dolphin Mini (the bigger Dolphin): those seven
    redirect to the Wikimedia Commons photo in data/car_image_overrides.csv instead, key or no key."""
    monkeypatch.setenv("CARIMAGES_API_KEY", "ci_test_key")
    for brand, model in (("GWM", "Haval H6"), ("GWM", "Haval H9"), ("Citroën", "C3"), ("Citroën", "Basalt"),
                         ("GWM", "Ora 5"), ("Geely", "EX2"), ("BYD", "Dolphin Mini")):
        r = client.get("/api/car-image", params={"brand": brand, "model": model}, follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"].startswith("https://thumb.wikimedia.org/wikipedia/commons/thumb/")
        assert "carimagesapi.com" not in r.headers["location"]


def test_car_image_maps_caoa_chery_to_chery(client, monkeypatch):
    """CarImagesAPI only knows the make "Chery": make=Caoa Chery returns its covered-car
    placeholder for every model (Tiggo 5X/7/8), so the proxy sends make=Chery instead."""
    monkeypatch.setenv("CARIMAGES_API_KEY", "ci_test_key")
    for model in ("Tiggo 5X", "Tiggo 7", "Tiggo 8"):
        r = client.get("/api/car-image", params={"brand": "Caoa Chery", "model": model}, follow_redirects=False)
        assert r.status_code == 302
        assert "make=Chery" in r.headers["location"]
        assert "Caoa" not in r.headers["location"]
        assert f"model={model.replace(' ', '%20')}" in r.headers["location"]


def test_car_image_override_needs_no_api_key(client, monkeypatch):
    monkeypatch.delenv("CARIMAGES_API_KEY", raising=False)
    r = client.get("/api/car-image", params={"brand": "GWM", "model": "Haval H9"}, follow_redirects=False)
    assert r.status_code == 302
    assert "Haval_H9_II_001.jpg" in r.headers["location"]


def test_car_image_overrides_csv_has_attribution_for_every_row():
    """Every override records where the photo came from and who took it, so the
    attribution the Commons licence requires is never lost."""
    import csv
    from app.config import DATA_DIR
    with open(DATA_DIR / "car_image_overrides.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert {(r["brand"], r["model"]) for r in rows} == {("GWM", "Haval H6"), ("GWM", "Haval H9"),
                                                         ("Citroën", "C3"), ("Citroën", "Basalt"),
                                                         ("GWM", "Ora 5"), ("Geely", "EX2"),
                                                         ("BYD", "Dolphin Mini")}
    for r in rows:
        assert r["image_url"].startswith("https://thumb.wikimedia.org/wikipedia/commons/thumb/")
        assert r["source_url"].startswith("https://commons.wikimedia.org/wiki/File:")
        assert r["author"] and r["license"]


def test_car_image_requires_brand_and_model(client, monkeypatch):
    monkeypatch.setenv("CARIMAGES_API_KEY", "ci_test_key")
    assert client.get("/api/car-image?brand=Fiat").status_code == 422
    assert client.get("/api/car-image?model=Argo").status_code == 422


def test_index_serves_car_image_tag(client):
    """The car card points its <img> at the proxy, lazy-loaded with an onerror
    fallback that hides the img so a missing render never breaks the card."""
    r = client.get("/")
    assert r.status_code == 200
    assert '/api/car-image?brand=${encodeURIComponent(x.brand)}' in r.text
    assert 'loading="lazy"' in r.text
    assert "onerror=\"this.style.display='none'\"" in r.text
