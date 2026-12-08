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


# ---------- round 21, item A: only actual dealerships ----------

def _mock_uberlandia(monkeypatch, found):
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "x")
    city = [{"location": {"latitude": -18.92, "longitude": -48.28}}]
    monkeypatch.setattr(gp, "_search", lambda q, n=5: city if q.startswith("Uberlândia") else found)


def _place(name, types=None, primary=None):
    p = {"id": name, "displayName": {"text": name},
         "formattedAddress": "Av. Afonso Pena, Uberlândia - MG, Brasil",
         "rating": 4.5, "userRatingCount": 100,
         "location": {"latitude": -18.92, "longitude": -48.27}}
    if types is not None:
        p["types"] = types
    if primary is not None:
        p["primaryType"] = primary
    return p


def test_dealers_near_rejects_parts_store(monkeypatch):
    """Lucas's round-20 case: "Casa do Chevrolet Uberlândia | Autopeças e
    Acessórios" is an auto-parts store, not a dealership. Rejected in both
    shapes the API/cache can produce — typed (auto_parts_store) and untyped
    (a cached pre-types response, where the name alone must give it away).
    The real dealer is accepted."""
    _mock_uberlandia(monkeypatch, [
        _place("Casa do Chevrolet Uberlândia | Autopeças e Acessórios",
               types=["auto_parts_store", "store"], primary="auto_parts_store"),
        _place("Casa do Chevrolet Peças"),
        _place("Autonunes Chevrolet Uberlândia",
               types=["car_dealer", "establishment"], primary="car_dealer"),
    ])
    r = gp.dealers_near("Chevrolet", "Uberlândia", "MG")
    assert [d["nome"] for d in r["concessionarias"]] == ["Autonunes Chevrolet Uberlândia"]


def test_dealers_near_rejects_workshop_type_keeps_dealer_with_service(monkeypatch):
    """A place typed car_repair (and not car_dealer) is a workshop, not a
    dealership; a dealership whose types also list car_repair (its service
    centre) stays."""
    _mock_uberlandia(monkeypatch, [
        _place("Chevrolet Central", types=["car_repair", "establishment"], primary="car_repair"),
        _place("Chevrolet Uberlândia Veículos",
               types=["car_dealer", "car_repair"], primary="car_dealer"),
    ])
    r = gp.dealers_near("Chevrolet", "Uberlândia", "MG")
    assert [d["nome"] for d in r["concessionarias"]] == ["Chevrolet Uberlândia Veículos"]


def test_dealers_near_all_invalid_is_graceful(monkeypatch):
    """Every candidate invalid -> an empty list with the aviso, which
    extras.nearest_dealer_google turns into sem_dados (the Josefa/GWM
    behaviour) instead of naming a parts store."""
    _mock_uberlandia(monkeypatch, [
        _place("Casa do Chevrolet Uberlândia | Autopeças e Acessórios",
               types=["auto_parts_store"], primary="auto_parts_store"),
    ])
    r = gp.dealers_near("Chevrolet", "Uberlândia", "MG")
    assert r["concessionarias"] == [] and r["aviso"]
