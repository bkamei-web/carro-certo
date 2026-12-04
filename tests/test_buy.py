import pytest
from fastapi.testclient import TestClient
from app import buy, pricing
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_every_store_has_a_source_and_a_known_type():
    for s in buy.stores():
        assert s["fonte"].startswith("https://") and s["url"].startswith("https://") and s["tipo"] in buy.ORDER


def test_options_for_a_brand_with_and_without_online_channel():
    cars = pricing.catalog()
    renault = next(c for c in cars if c["brand"] == "Renault")
    out = buy.options(renault)
    assert out["opcoes"][0]["url"] == "https://loja.renault.com.br" and out["opcoes"][0]["tipo"] == "compra_online"
    byd = next((c for c in cars if c["brand"] == "BYD" and c["model"] == "Seal"), None)
    if byd:
        assert buy.options(byd)["opcoes"][0]["url"].endswith("order-seal")
    known = {s["brand"] for s in buy.stores()}
    other = next(c for c in cars if c["brand"] not in known)
    assert buy.options(other)["opcoes"] == [] and buy.options(other)["aviso"]


def test_buy_endpoint(client):
    car = next(c for c in pricing.catalog() if c["brand"] == "Volkswagen")
    r = client.get(f"/api/buy/{car['id']}").json()
    assert r["opcoes"][0]["tipo"] == "reserva_marketplace"
    assert client.get("/api/buy/nao-existe").status_code == 404
