import pytest
from fastapi.testclient import TestClient
from app import buy, orders, pricing
from app.main import app, DEFAULT_STATE


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _car(brand="Chevrolet"):
    return next(c for c in pricing.catalog() if c["brand"] == brand)


def _order(client, car, **kw):
    body = {"state": {"car": car["id"], "p": {"uf": "SP"}}, "nome": "Ana Teste", "contato": "11 98888-7777",
            "cidade": "Campinas", "consent": True, **kw}
    return client.post("/api/orders", json=body)


def test_national_price_is_list_price_without_official_offer(client):
    car = _car()
    np = buy.national_price(car)
    assert np["preco"] <= car["price"] and np["origem"] in ("tabela", "oferta_oficial", "estimativa")


def test_default_state_has_no_haggling(client):
    assert DEFAULT_STATE["f"]["desc"] is None and DEFAULT_STATE["f"]["descVista"] == 0
    car = _car()
    st = {"f": {"desc": None}}
    assert pricing.neg_price(car, st) == buy.national_price(car)["preco"]
    assert pricing.neg_price(car, {"f": {"desc": 10}}) == pytest.approx(car["price"] * .9)


def test_order_without_partner_waits_for_team(client):
    r = _order(client, _car("Fiat"))
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["status"] == "sem_concessionaria" and o["preco"] == buy.national_price(_car("Fiat"))["preco"]
    assert o["tarefas"][0]["id"] == "aceite" and o["arrependimento_ate"]


def test_order_requires_consent_and_contact(client):
    assert _order(client, _car(), consent=False).status_code == 400
    assert _order(client, _car(), contato="abc123").status_code == 422


def test_dealer_flow_accept_refuse_and_expiry(client, monkeypatch):
    brand = "Volkswagen"
    a = orders.add_dealer({"nome": "Loja Longe", "marcas": brand, "uf": "RJ", "cidade": "Rio de Janeiro"})["id"]
    b = orders.add_dealer({"nome": "Loja Perto", "marcas": f"{brand}, Fiat", "uf": "SP", "cidade": "Campinas"})["id"]
    o = _order(client, _car(brand)).json()
    assert o["status"] == "aguardando_concessionaria" and o["concessionaria"]["nome"] == "Loja Perto"
    with orders.db.session() as con:
        tok = con.execute("SELECT token FROM order_offers WHERE order_id=? AND decision IS NULL", (o["id"],)).fetchone()[0]
    v = client.get(f"/api/dealer/offers/{tok}").json()
    assert "cliente" not in v and v["preco"] == o["preco"]
    # refusal moves the order to the next dealer (other state)
    assert client.post(f"/api/dealer/offers/{tok}", json={"aceito": False, "motivo": "sem estoque"}).status_code == 200
    o2 = client.get(f"/api/orders/{o['id']}").json()
    assert o2["concessionaria"]["nome"] == "Loja Longe"
    # deadline passes without answer: expires, and with no one left the team is called
    with orders.db.session() as con:
        con.execute("UPDATE order_offers SET deadline='2000-01-01T00:00:00+00:00' WHERE order_id=? AND decision IS NULL", (o["id"],))
    o3 = client.get(f"/api/orders/{o['id']}").json()
    assert o3["status"] == "sem_concessionaria"
    assert client.post(f"/api/dealer/offers/{tok}", json={"aceito": True}).status_code == 409


def test_dealer_accepts_then_sees_customer_and_marks_tasks(client):
    brand = "Renault"
    orders.add_dealer({"nome": "Renault Centro", "marcas": brand, "uf": "SP", "cidade": "Campinas"})
    o = _order(client, _car(brand), interesses=["seguro"]).json()
    with orders.db.session() as con:
        tok = con.execute("SELECT token FROM order_offers WHERE order_id=?", (o["id"],)).fetchone()[0]
    v = client.post(f"/api/dealer/offers/{tok}", json={"aceito": True}).json()
    assert v["cliente"]["nome"] == "Ana Teste"
    o2 = client.get(f"/api/orders/{o['id']}").json()
    assert o2["status"] == "aceito" and o2["tarefas"][0]["status"] == "feito"
    r = client.post(f"/api/dealer/offers/{tok}/tasks/entrega")
    assert r.status_code == 200
    assert client.get(f"/api/orders/{o['id']}").json()["status"] == "entregue"
    assert client.post(f"/api/dealer/offers/{tok}/tasks/nada").status_code == 422


def test_trade_in_is_computed_on_the_server(client):
    st = {"car": _car()["id"], "u": {**DEFAULT_STATE["u"]}}
    o = client.post("/api/orders", json={"state": st, "nome": "Bia", "contato": "bia@exemplo.com.br", "cidade": "Santos",
                                         "consent": True}).json()
    t = o["troca"]
    assert t and t["valor"] > 0 and t["valor_liquido"] <= t["valor"]
    assert o["a_pagar"] == pytest.approx(o["total"] - t["valor_liquido"])
    o2 = client.post("/api/orders", json={"state": st, "nome": "Bia", "contato": "bia@exemplo.com.br", "cidade": "Santos",
                                          "consent": True, "com_troca": False}).json()
    assert o2["troca"] is None


def test_cancel(client):
    o = _order(client, _car("Fiat")).json()
    assert client.post(f"/api/orders/{o['id']}/cancel").json()["status"] == "cancelado"
    assert client.post(f"/api/orders/{o['id']}/cancel").status_code == 409
    assert client.get("/api/orders/nao-existe").status_code == 404


def test_pages_are_served(client):
    assert client.get("/pedido/abc").status_code == 200 and client.get("/concessionaria/abc").status_code == 200


def test_admin_edits_and_deactivates_dealer(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "t")
    h = {"x-admin-token": "t"}
    brand = "Toyota"
    base = {"nome": "Toyota Norte", "marcas": brand, "uf": "SP", "cidade": "Campinas"}
    a = client.post("/api/admin/dealers", json=base, headers=h).json()["id"]
    b = client.post("/api/admin/dealers", json={**base, "nome": "Toyota Sul", "cidade": "Sorocaba"}, headers=h).json()["id"]
    r = client.put(f"/api/admin/dealers/{a}", json={**base, "nome": "Toyota Norte Matriz", "whatsapp": "5519988887777"}, headers=h)
    assert r.status_code == 200 and r.json()["pedidos_redirecionados"] == 0
    d = next(x for x in client.get("/api/admin/dealers", headers=h).json() if x["id"] == a)
    assert d["nome"] == "Toyota Norte Matriz" and d["whatsapp"] == "5519988887777" and d["created_at"]
    o = _order(client, _car(brand)).json()
    assert o["concessionaria"]["nome"] == "Toyota Norte Matriz"
    r = client.put(f"/api/admin/dealers/{a}", json={**base, "ativo": False}, headers=h).json()
    assert r["pedidos_redirecionados"] == 1
    assert client.get(f"/api/orders/{o['id']}").json()["concessionaria"]["nome"] == "Toyota Sul"
    assert client.put("/api/admin/dealers/nao-existe", json=base, headers=h).status_code == 404
    assert client.put(f"/api/admin/dealers/{b}", json={**base, "uf": "XX"}, headers=h).status_code == 422
