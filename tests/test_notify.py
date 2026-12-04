import pytest
from fastapi.testclient import TestClient
from app import notify, orders, pricing
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_phone_and_email_parsing():
    assert notify.phone_e164("(19) 99999-8888") == "5519999998888"
    assert notify.phone_e164("+55 11 3333-4444") == "551133334444"
    assert notify.phone_e164("123") is None
    assert notify.is_email("loja@exemplo.com.br") and not notify.is_email("loja@exemplo")


def test_nothing_configured_says_why(monkeypatch):
    for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID"):
        monkeypatch.delenv(k, raising=False)
    res = notify.notify(["11999998888", "a@b.com"], "s", "t")
    assert [r[1] for r in res] == [False, False]
    assert "não configurado" in notify.describe(res)
    assert notify.notify([None, ""], "s", "t")[0][0] == "nenhum"


class FakeSMTP:
    sent = []

    def __init__(self, *a, **k): pass
    def starttls(self, **k): pass
    def login(self, u, p): self.user = u
    def send_message(self, m): FakeSMTP.sent.append(m)
    def __enter__(self): return self
    def __exit__(self, *a): pass


def test_email_is_sent(monkeypatch):
    for k, v in {"SMTP_HOST": "smtp.x", "SMTP_USER": "u", "SMTP_PASSWORD": "p", "EMAIL_FROM": "Carro Certo <p@x.com>"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(notify.smtplib, "SMTP", FakeSMTP)
    ch, ok, _ = notify.send_email("loja@x.com", "Assunto", "Texto")
    assert ch == "email" and ok and FakeSMTP.sent[-1]["To"] == "loja@x.com"


class R:
    def __init__(self, code, body=None): self.status_code, self._b = code, body or {}
    def json(self): return self._b


def test_whatsapp_template_and_error(monkeypatch):
    monkeypatch.setenv("WHATSAPP_TOKEN", "t"); monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "1")
    sent = []
    monkeypatch.setattr("app.whatsapp._post", lambda p: sent.append(p) or R(200))
    ch, ok, d = notify.send_whatsapp("19 99999-8888", "x", "novo_pedido", ["Onix", "4", "https://l"])
    assert ok and sent[-1]["type"] == "template" and sent[-1]["to"] == "5519999998888"
    assert [p["text"] for p in sent[-1]["template"]["components"][0]["parameters"]] == ["Onix", "4", "https://l"]
    monkeypatch.setattr("app.whatsapp._post", lambda p: R(400, {"error": {"code": 131047, "message": "Re-engagement message"}}))
    ch, ok, d = notify.send_whatsapp("19 99999-8888", "x")
    assert not ok and "131047" in d


def test_order_records_notice_for_admin_only(client, monkeypatch):
    for k in ("SMTP_HOST", "WHATSAPP_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("RAILWAY_PUBLIC_DOMAIN", "carrocerto.up.railway.app")
    monkeypatch.setattr(orders, "PUBLIC_URL", "")
    brand = "Honda"
    did = orders.add_dealer({"nome": "Honda Teste", "marcas": brand, "uf": "SP", "cidade": "Campinas", "email": "honda@teste.com"})["id"]
    car = next(c for c in pricing.catalog() if c["brand"] == brand)
    o = client.post("/api/orders", json={"state": {"car": car["id"]}, "nome": "Ana", "contato": "11988887777", "cidade": "Campinas",
                                         "consent": True}).json()
    assert not any(h["what"].startswith("Aviso") for h in o["historico"])
    with orders.db.session() as con:
        ev = [r[0] for r in con.execute("SELECT what FROM order_events WHERE order_id=?", (o["id"],))]
    assert any(e.startswith("Aviso à Honda Teste: e-mail não enviado") for e in ev)
    assert orders.public_url() == "https://carrocerto.up.railway.app"
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "t")
    h = {"x-admin-token": "t"}
    st = client.get("/api/admin/notify", headers=h).json()
    assert st["email"] is False and st["link_base"] == "https://carrocerto.up.railway.app"
    assert "não configurado" in client.post(f"/api/admin/orders/{o['id']}/notify", headers=h).json()["resultado"]
    assert "não configurado" in client.post(f"/api/admin/dealers/{did}/test", headers=h).json()["resultado"]
    last = next(r for r in client.get("/api/admin/orders", headers=h).json() if r["id"] == o["id"])
    assert last["ultimo_aviso"]["what"].startswith("Aviso à Honda Teste")


def test_brevo_preferred_and_railway_smtp_block_explained(monkeypatch):
    monkeypatch.setenv("EMAIL_FROM", "Carro Certo <pedidos@x.com>")
    monkeypatch.setenv("BREVO_API_KEY", "k")
    sent = []
    monkeypatch.setattr("httpx.post", lambda url, **kw: sent.append((url, kw)) or R(201, {}))
    ch, ok, d = notify.send_email("loja@y.com", "Assunto", "Texto")
    assert ok and "brevo" in d and sent[-1][0].endswith("/v3/smtp/email")
    body = sent[-1][1]["json"]
    assert body["sender"] == {"name": "Carro Certo", "email": "pedidos@x.com"} and body["to"] == [{"email": "loja@y.com"}]
    monkeypatch.setattr("httpx.post", lambda url, **kw: R(401, {"message": "Key not found"}))
    assert "Key not found" in notify.send_email("loja@y.com", "a", "b")[2]
    monkeypatch.delenv("BREVO_API_KEY")
    for k, v in {"SMTP_HOST": "smtp.gmail.com", "SMTP_USER": "u", "SMTP_PASSWORD": "p"}.items():
        monkeypatch.setenv(k, v)

    def blocked(*a, **k):
        raise OSError(101, "Network is unreachable")
    monkeypatch.setattr(notify.smtplib, "SMTP", blocked)
    ch, ok, d = notify.send_email("loja@y.com", "a", "b")
    assert not ok and "BREVO_API_KEY" in d
