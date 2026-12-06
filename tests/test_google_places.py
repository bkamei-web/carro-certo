"""Google dealer ratings: off without a key, parsed and filtered by brand with one."""
import json
import pytest
from app.integrations import google_places as gp


def test_disabled_without_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    assert gp.dealers_near("Toyota", "Campinas", "SP") is None


def test_dealers_near_filters_brand_and_measures_distance(monkeypatch):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "x")
    city = [{"location": {"latitude": -22.90, "longitude": -47.06}}]
    found = [{"id": "a", "displayName": {"text": "Toyota Sorana Campinas"}, "formattedAddress": "Av. X", "rating": 4.6,
              "userRatingCount": 812, "location": {"latitude": -22.88, "longitude": -47.05}, "googleMapsUri": "https://maps.google.com/?cid=1"},
             {"id": "b", "displayName": {"text": "Oficina do Zé"}, "rating": 4.9, "location": {"latitude": -22.9, "longitude": -47.0}}]
    monkeypatch.setattr(gp, "_search", lambda q, n=5: city if q.startswith("Campinas") else found)
    r = gp.dealers_near("Toyota", "Campinas", "SP")
    assert [d["nome"] for d in r["concessionarias"]] == ["Toyota Sorana Campinas"]
    assert r["concessionarias"][0]["nota"] == 4.6 and r["concessionarias"][0]["distancia_km"] in (2, 3)
