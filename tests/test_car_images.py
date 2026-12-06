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
    r = client.get("/api/car-image", params={"brand": "Citroën", "model": "C3"},
                   follow_redirects=False)
    assert r.status_code == 302
    assert "Citro%C3%ABn" in r.headers["location"]
    assert "make=Citro" in r.headers["location"]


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
