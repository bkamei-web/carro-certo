"""Plate lookup and multi-bank pre-analysis (mock providers), with LGPD guarantees."""
import copy
import json
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "integ.db"))

import httpx2  # noqa: E402
import anthropic  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import db  # noqa: E402
from app.config import DB_PATH  # noqa: E402
from app.integrations import privacy, vehicle  # noqa: E402
from app.main import app  # noqa: E402

CPF = "52998224725"          # valid test CPF (check digits OK), not a real person
CPF_FMT = "529.982.247-25"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _state():
    from app.agent import _default_state
    st = _default_state()
    st["_sid"] = "test-session"
    st["car"] = "gm-tracker-lt"
    return st


def test_validation_helpers():
    assert privacy.cpf_valid(CPF) and privacy.cpf_valid(CPF_FMT)
    assert not privacy.cpf_valid("11111111111") and not privacy.cpf_valid("52998224724")
    assert privacy.normalize_plate("abc-1d23") == "ABC1D23" and privacy.normalize_plate("ABC1234") == "ABC1234"
    assert privacy.normalize_plate("AB12345") is None
    vault = {}
    out = privacy.redact_cpfs(f"meu cpf é {CPF_FMT} e o telefone 11999998888", vault)
    assert CPF_FMT not in out and "***.***.***-25" in out and "11999998888" in out
    assert privacy.decrypt(vault["cpf"]) == CPF


def test_plate_lookup_and_verified_valuation(client):
    rep = vehicle.lookup("LEI-1L00")
    assert rep.history_code() == "leilao" and rep.debts_total == 180 and vehicle.resolve_family(rep) == "gm-onix"
    assert vehicle.lookup("LEI1L00").consulted_at == rep.consulted_at  # cached
    with pytest.raises(ValueError):
        vehicle.lookup("12345")
    from app.valuation import engine
    clean = engine.value_used("gm-onix", 2019, 70000, "SP")
    flagged = engine.value_used("gm-onix", 2019, 70000, "SP", history="leilao", debts=180, history_verified=True)
    assert flagged["market_value"] < clean["market_value"] * 0.8
    assert flagged["channels"]["private_sale"]["net"] == flagged["channels"]["private_sale"]["value"] - 450 - 180
    assert any("verificado pela placa" in a["label"] for a in flagged["adjustments"])


def test_agent_plate_tool_requires_consent_and_blocks_theft():
    from app.agent import run_tool
    st = _state()
    out = json.loads(run_tool(st, "consultar_placa", {"placa": "CRT2C26", "consentimento": False})[0])
    assert "erro" in out and st["u"]["tem"] is None
    out = json.loads(run_tool(st, "consultar_placa", {"placa": "GRV5A00", "consentimento": True})[0])
    assert out["gravame"] and out["aviso_gravame"] and st["u"]["family_id"] == "tyt-corolla" and st["u"]["debitos"] == 3540
    assert st["u"]["dono"] is True  # 1 owner on the plate record
    run_tool(st, "consultar_placa", {"placa": "LEI1L00", "consentimento": True})
    assert st["u"]["dono"] is False and st["u"]["hist"] == "leilao"  # 3 owners, auction record
    st = _state()
    run_tool(st, "consultar_placa", {"placa": "ROU8B00", "consentimento": True})
    st["u"]["km"] = 80000
    assert "roubo" in json.loads(run_tool(st, "avaliar_usado", {})[0])["erro"]


def test_agent_pre_analysis_flow_and_cpf_erasure():
    from app.agent import run_tool, _sim
    st = _state()
    assert "CPF não recebido" in json.loads(run_tool(st, "pre_analise_credito", {"consentimento": True, "renda_mensal": 15000})[0])["erro"]
    privacy.redact_cpfs(CPF_FMT, st.setdefault("_vault", {}))
    assert "erro" in json.loads(run_tool(st, "pre_analise_credito", {"consentimento": False, "renda_mensal": 15000})[0])
    out = json.loads(run_tool(st, "pre_analise_credito", {"consentimento": True, "renda_mensal": 30000})[0])
    assert out["cpf"] == "***.***.***-25" and out["resultados"] and "não é aprovação" in out["aviso"]
    assert "cpf" not in st["_vault"]  # erased after use
    assert CPF not in json.dumps(out) and CPF not in json.dumps(st)
    if out["melhor_pre_aprovacao"]:
        j = _sim(st)
        assert "pré-análise" in j["rates"]["used"]["taxa"]
        assert abs(j["rates"]["effective"]["taxa"] - out["melhor_pre_aprovacao"]["rate_month_pct"]) < 1e-9


def test_api_endpoints_and_no_cpf_at_rest(client):
    assert client.post("/api/vehicle/lookup", json={"plate": "CRT2C26", "consent": False}).status_code == 400
    j = client.post("/api/vehicle/lookup", json={"plate": "CRT2C26", "consent": True}).json()
    assert j["family_id"] == "hy-hb20" and j["history_code"] == "nenhum" and j["plate_masked"] == "CRT-2***"
    assert client.post("/api/credit/pre-analysis", json={"consent": True, "cpf": "12345678900", "monthly_income": 10000,
                                                         "car_id": "gm-tracker-lt", "down_payment": 50000, "term_months": 48}).status_code == 422
    j = client.post("/api/credit/pre-analysis", json={"consent": True, "cpf": CPF_FMT, "monthly_income": 20000, "car_id": "gm-tracker-lt",
                                                      "down_payment": 60000, "term_months": 48}).json()
    assert j["cpf"] == "***.***.***-25" and len(j["results"]) >= 1 and j["demo"]
    db_bytes = b"".join(open(f, "rb").read() for f in [str(DB_PATH), str(DB_PATH) + "-wal"] if os.path.exists(f))
    assert CPF.encode() not in db_bytes and CPF_FMT.encode() not in db_bytes
    with db.session() as con:
        purposes = {r[0] for r in con.execute("SELECT purpose FROM consents")}
    assert {"consulta_veicular", "pre_analise_credito"} <= purposes


def test_vehicle_lookup_provider_failure_is_not_a_name_error(client, monkeypatch):
    """Audit #3: ProviderNotConfigured is a RuntimeError subclass, so the
    generic handler used to swallow it — and then NameError on `kind`.
    An unconfigured provider is a 503; any other failure is a 500 that
    says what failed."""

    def _raise(exc):
        def _lookup(plate):
            raise exc
        return _lookup

    monkeypatch.setattr(vehicle, "lookup", _raise(vehicle.ProviderNotConfigured("no provider")))
    assert client.post("/api/vehicle/lookup", json={"plate": "CRT2C26", "consent": True}).status_code == 503
    monkeypatch.setattr(vehicle, "lookup", _raise(RuntimeError("boom")))
    r = client.post("/api/vehicle/lookup", json={"plate": "CRT2C26", "consent": True})
    assert r.status_code == 500 and "consulta veicular" in r.json()["detail"]


def test_cpf_never_reaches_claude_or_history():
    from app.agent import CarroCertoAgent, load_session
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                                          "content": [{"type": "text", "text": "Recebi seu CPF protegido."}], "stop_reason": "end_turn",
                                          "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
    c = anthropic.Anthropic(api_key="t", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    CarroCertoAgent(c).reply("sess-cpf", f"Meu CPF é {CPF_FMT}, pode fazer a pré-análise")
    assert CPF_FMT not in sent[0] and CPF not in sent[0] and "***.***.***-25" in sent[0]
    state, messages = load_session("sess-cpf")
    assert CPF not in json.dumps(messages) and CPF_FMT not in json.dumps(messages)
    assert privacy.decrypt(state["_vault"]["cpf"]) == CPF  # kept encrypted until the pre-analysis is sent
