"""Charging cost by energy source for electric and plug-in hybrid cars."""
import copy
from datetime import date
import pytest
from fastapi.testclient import TestClient
from app import energy, pricing, rates
from app.main import app, DEFAULT_STATE


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _state(car, recarga=True, km=1500):
    st = copy.deepcopy(DEFAULT_STATE)
    st["car"] = car["id"]
    st["p"]["recarga"], st["p"]["kmMes"] = recarga, km
    rates.apply_effective(st, car)
    return st


def _car(fuel):
    return next(c for c in pricing.catalog() if c["fuel"] == fuel)


def test_only_cars_that_plug_in_get_charging_options(client):
    ice = next(c for c in pricing.catalog() if c["fuel"] not in ("ev", "phev"))
    assert energy.charging_options(ice, _state(ice)) is None
    assert energy.charging_options(_car("phev"), _state(_car("phev")))["kwh_mes"] > 0


def test_ev_energy_and_the_ordering_of_options(client):
    car = _car("ev")
    out = energy.charging_options(car, _state(car), today=date(2026, 12, 1))
    o = {x["id"]: x for x in out["opcoes"]}
    assert out["kwh_mes"] == pytest.approx(1500 * car["kwh_100km"] / 100 * 1.1)
    assert o["publica"]["mensal"] > o["rede"]["mensal"] > o["assinatura_solar"]["mensal"]
    assert o["solar"]["investimento"] > 0 and o["solar"]["payback_anos"] > 0
    assert o["solar_bateria"]["investimento"] > o["solar"]["investimento"]
    assert out["melhor"] in o and all(x["disponivel"] for x in out["opcoes"])


def test_fio_b_schedule_raises_the_cost_of_rooftop_solar_over_time(client):
    car = _car("ev")
    st = _state(car)
    early = {x["id"]: x for x in energy.charging_options(car, st, today=date(2026, 1, 1))["opcoes"]}
    late = {x["id"]: x for x in energy.charging_options(car, st, today=date(2030, 1, 1))["opcoes"]}
    assert late["solar"]["mensal"] > early["solar"]["mensal"]
    assert late["solar_bateria"]["mensal"] == pytest.approx(early["solar_bateria"]["mensal"])  # battery avoids injecting


def test_without_home_charging_rooftop_options_are_not_chosen(client):
    car = _car("ev")
    out = energy.charging_options(car, _state(car, recarga=False))
    assert out["aviso"] and all(not x["disponivel"] for x in out["opcoes"] if x["casa"])
    assert next(x for x in out["opcoes"] if x["id"] == out["melhor"])["casa"] is False


def test_simulation_includes_energy_for_plug_ins_only(client):
    ev = _car("ev")
    assert client.post("/api/simulate", json={"car": ev["id"]}).json()["energy"]["opcoes"]
    ice = next(c for c in pricing.catalog() if c["fuel"] == "ice")
    assert client.post("/api/simulate", json={"car": ice["id"]}).json()["energy"] is None
