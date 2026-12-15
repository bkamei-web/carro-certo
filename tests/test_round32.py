"""Round 32, Fase A — funnel instrumentation (audit Seção 4).

Pins the privacy-light contract:
1. POST /api/eventos accepts ONLY {evento, dimensao} from the closed
   list of 12 events (app/eventos.py EVENTOS); anything else is
   silently discarded — the response is 204 either way, so nothing
   about acceptance leaks, and extra fields (e-mail, IP, profile) are
   never stored because the table has no column for them.
2. Aggregation is server-side and daily: eventos_dia(evento, dimensao,
   dia, n) with an atomic increment — no raw events, no identifiers.
3. GET /api/admin/eventos sits behind the existing admin token.
4. pedido_enviado / alerta_criado are counted server-side at the
   existing POST /api/orders and POST /api/alerts success paths, with
   those endpoints' payloads unchanged.
5. The front-end beacons fire the 10 client events from the closed
   list and introduce no cookie/localStorage tracking.
"""
import os
import tempfile
from datetime import date

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import db, eventos
from app.main import app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
TODAY = date.today().isoformat()
TOKEN = {"x-admin-token": "test-token"}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def clean():
    with db.session() as con:
        eventos.ensure_schema(con)
        con.execute("DELETE FROM eventos_dia")
    yield


def _count(evento, dimensao=""):
    with db.session() as con:
        row = con.execute(
            "SELECT n FROM eventos_dia WHERE evento=? AND dimensao=? AND dia=?",
            (evento, dimensao, TODAY)).fetchone()
    return row[0] if row else 0


# ---------------- closed list ----------------

def test_closed_list_has_exactly_the_12_spec_events():
    assert set(eventos.EVENTOS) == {
        "inicio_view", "rapido_envio", "completo_inicio", "wizard_passo",
        "simulate_ok", "carros_view", "refino_resposta", "plano_view",
        "escolher", "reserva_inicio", "pedido_enviado", "alerta_criado"}
    assert eventos.EVENTOS["wizard_passo"] == {"voce", "uso", "mes", "prio"}
    assert eventos.EVENTOS["simulate_ok"] == {"rapido", "completo", "refino"}
    assert eventos.EVENTOS["carros_view"] == {"rapido", "completo", "refino"}
    assert eventos.EVENTOS["refino_resposta"] == {"troca", "entrada", "lugares", "uso", "renda"}


def test_registrar_accepts_every_spec_combination(clean):
    with db.session() as con:
        for evento, dims in eventos.EVENTOS.items():
            for d in dims:
                assert eventos.registrar(con, evento, d), (evento, d)
    for evento, dims in eventos.EVENTOS.items():
        for d in dims:
            assert _count(evento, d) == 1


def test_registrar_rejects_anything_off_list(clean):
    bad = [
        ("clique", ""), ("", ""), ("INICIO_VIEW", ""), (None, ""), (123, ""),
        ("inicio_view", "rapido"),          # dimension on a dimension-less event
        ("wizard_passo", "plano"),          # real step, but not a question step
        ("wizard_passo", ""),               # question step requires its dimension
        ("simulate_ok", "exemplo"),         # not a funnel mode
        ("refino_resposta", "prio"),
        ("pedido_enviado", "x"),
        ("inicio_view", None if False else "email@exemplo.com"),
    ]
    with db.session() as con:
        for evento, d in bad:
            assert not eventos.registrar(con, evento, d), (evento, d)
        assert eventos.contadores(con) == []


# ---------------- aggregation ----------------

def test_aggregation_increments_atomically_by_day(clean):
    with db.session() as con:
        for _ in range(3):
            eventos.registrar(con, "inicio_view")
        for _ in range(2):
            eventos.registrar(con, "wizard_passo", "prio")
        eventos.registrar(con, "wizard_passo", "voce")
    assert _count("inicio_view") == 3
    assert _count("wizard_passo", "prio") == 2
    assert _count("wizard_passo", "voce") == 1
    with db.session() as con:
        rows = eventos.contadores(con)
    assert len(rows) == 3  # one row per (evento, dimensao, dia) — never per visit
    assert all(r["dia"] == TODAY for r in rows)


def test_table_stores_no_personal_data(clean):
    with db.session() as con:
        eventos.ensure_schema(con)
        cols = [r[1] for r in con.execute("PRAGMA table_info(eventos_dia)")]
    assert cols == ["evento", "dimensao", "dia", "n"]


# ---------------- endpoint ----------------

def test_endpoint_counts_valid_and_discards_the_rest(client, clean):
    r = client.post("/api/eventos", json={"evento": "inicio_view"})
    assert r.status_code == 204
    assert _count("inicio_view") == 1
    # off-list event, wrong dimension, extra personal fields, malformed
    # bodies: all answered the same 204 and none is counted or stored
    for body in ({"evento": "scroll", "dimensao": ""},
                 {"evento": "wizard_passo", "dimensao": "reserva"},
                 {"evento": "inicio_view", "email": "ana@exemplo.com", "ip": "1.2.3.4"},
                 {"evento": 42},
                 {"dimensao": "prio"},
                 {}):
        r = client.post("/api/eventos", json=body)
        assert r.status_code == 204, body
    r = client.post("/api/eventos", content="{not json",
                    headers={"content-type": "application/json"})
    assert r.status_code == 204
    # exactly two counts: the first valid POST, plus the extra-fields
    # body (a valid event — its personal fields were ignored, not stored)
    with db.session() as con:
        rows = eventos.contadores(con)
    assert rows == [{"evento": "inicio_view", "dimensao": "", "dia": TODAY, "n": 2}]
    # nothing personal anywhere in the table
    assert "ana@exemplo.com" not in str(rows) and "1.2.3.4" not in str(rows)


def test_admin_eventos_requires_the_admin_token(client, clean, monkeypatch):
    # the suite's import order decides which env token app.config saw
    # first; pin the module value like the other admin-endpoint tests do
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-token")
    client.post("/api/eventos", json={"evento": "plano_view"})
    assert client.get("/api/admin/eventos").status_code == 403
    assert client.get("/api/admin/eventos",
                      headers={"x-admin-token": "wrong"}).status_code == 403
    r = client.get("/api/admin/eventos", headers=TOKEN)
    assert r.status_code == 200
    assert r.json()["eventos"] == [
        {"evento": "plano_view", "dimensao": "", "dia": TODAY, "n": 1}]


# ---------------- server-side success-path counting ----------------

def test_alert_success_counts_alerta_criado(client, clean):
    r = client.post("/api/alerts", json={
        "email": "ana@exemplo.com", "family_id": "byd-dolphinmini",
        "cidade": "Campinas", "uf": "SP"})
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and "modelo" in r.json()  # payload unchanged
    assert _count("alerta_criado") == 1
    r = client.post("/api/alerts", json={
        "email": "invalido", "family_id": "byd-dolphinmini"})
    assert r.status_code == 422
    assert _count("alerta_criado") == 1  # failures never count


def test_order_success_counts_pedido_enviado(client, clean):
    from app import pricing
    car = next(c for c in pricing.catalog() if c["brand"] == "Fiat")
    body = {"state": {"car": car["id"], "p": {"uf": "SP"}},
            "nome": "Ana Teste", "contato": "11 98888-7777",
            "cidade": "Campinas", "consent": True}
    r = client.post("/api/orders", json=body)
    assert r.status_code == 200, r.text
    assert r.json().get("id")  # payload unchanged: the order itself
    assert _count("pedido_enviado") == 1
    r = client.post("/api/orders", json={**body, "consent": False})
    assert r.status_code == 400
    assert _count("pedido_enviado") == 1


# ---------------- front-end beacons ----------------

def test_frontend_fires_only_closed_list_client_events():
    client_events = ["inicio_view", "rapido_envio", "completo_inicio",
                     "wizard_passo", "simulate_ok", "carros_view",
                     "refino_resposta", "plano_view", "escolher",
                     "reserva_inicio"]
    for e in client_events:
        assert f"'{e}'" in PAGE, e
    # the two server facts are NOT fired from the browser
    assert "'pedido_enviado'" not in PAGE and "'alerta_criado'" not in PAGE
    assert "sendBeacon" in PAGE and "/eventos" in PAGE


def test_frontend_beacon_adds_no_tracking_storage():
    fn = PAGE.split("function funnel(evento,dimensao)")[1][:400]
    assert "localStorage" not in fn and "cookie" not in fn
    # the only localStorage write in the page remains the buyer's own state
    assert PAGE.count("localStorage.setItem") == 1
    assert "carrocerto.v6" in PAGE
