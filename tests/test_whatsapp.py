import hashlib
import hmac
import json
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "wa.db"))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import whatsapp  # noqa: E402
from app.main import app  # noqa: E402

SECRET = "app-secret"


class FakeAgent:
    def __init__(self):
        self.calls = []

    def reply(self, sid, text):
        self.calls.append((sid, text))
        return "## Recomendação\n**Song Pro GS**: R$ 199.990\n- híbrido plug-in\n- 520 L"


@pytest.fixture()
def wa(monkeypatch):
    for k, v in {"WHATSAPP_APP_SECRET": SECRET, "WHATSAPP_VERIFY_TOKEN": "vt", "WHATSAPP_PHONE_NUMBER_ID": "123",
                 "WHATSAPP_TOKEN": "tok"}.items():
        monkeypatch.setenv(k, v)
    sent, agent = [], FakeAgent()
    monkeypatch.setattr(whatsapp, "_post", lambda p: sent.append(p))
    monkeypatch.setattr(whatsapp, "_agent", agent)
    monkeypatch.setattr(whatsapp._pool, "submit", lambda fn, *a: fn(*a))  # run synchronously
    with TestClient(app) as c:
        yield c, sent, agent


def _payload(mid, text=None, mtype="text", wa_id="5541999990000"):
    m = {"from": wa_id, "id": mid, "timestamp": "1763700000", "type": mtype}
    if mtype == "text":
        m["text"] = {"body": text}
    elif mtype == "audio":
        m["audio"] = {"id": "media1"}
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"display_phone_number": "554100000000", "phone_number_id": "123"},
        "contacts": [{"profile": {"name": "Ana"}, "wa_id": wa_id}], "messages": [m]}}]}]}


def _post(c, payload, secret=SECRET):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/webhooks/whatsapp", content=raw, headers={"content-type": "application/json", "x-hub-signature-256": sig})


def test_verification_handshake(wa):
    c, _, _ = wa
    ok = c.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "vt", "hub.challenge": "42"})
    assert ok.status_code == 200 and ok.text == "42"
    assert c.get("/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "42"}).status_code == 403


def test_rejects_bad_signature(wa):
    c, sent, agent = wa
    assert _post(c, _payload("wamid.bad", "oi"), secret="wrong").status_code == 401
    assert not agent.calls and not sent


def test_text_message_flow_and_dedup(wa):
    c, sent, agent = wa
    p = _payload("wamid.1", "Quero um SUV até 200 mil")
    assert _post(c, p).status_code == 200
    assert _post(c, p).status_code == 200  # Meta redelivery
    assert len(agent.calls) == 1
    sid, text = agent.calls[0]
    assert text == "Quero um SUV até 200 mil" and sid.startswith("wa:") and "5541999990000" not in sid
    assert sent[0] == {"messaging_product": "whatsapp", "status": "read", "message_id": "wamid.1", "typing_indicator": {"type": "text"}}
    body = sent[1]["text"]["body"]
    assert sent[1]["to"] == "5541999990000" and sent[1]["type"] == "text"
    assert body == "*Recomendação*\n*Song Pro GS*: R$ 199.990\n• híbrido plug-in\n• 520 L"


def test_non_text_and_commands(wa):
    c, sent, agent = wa
    _post(c, _payload("wamid.2", mtype="audio"))
    assert sent[-1]["text"]["body"].startswith("Por enquanto eu só leio")
    _post(c, _payload("wamid.3", "Apagar meus dados"))
    assert "apaguei" in sent[-1]["text"]["body"] and not agent.calls


def test_status_updates_ignored(wa):
    c, sent, agent = wa
    p = {"entry": [{"changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "123"},
                                                                 "statuses": [{"id": "wamid.9", "status": "delivered"}]}}]}]}
    assert _post(c, p).status_code == 200 and not sent and not agent.calls


def test_split_long_reply():
    text = "\n\n".join(["parágrafo " + "x" * 1500] * 6)
    parts = whatsapp.split_message(text)
    assert len(parts) > 1 and all(len(p) <= whatsapp.MAX_LEN for p in parts)
    assert whatsapp.split_message("y" * 9000)[0] and all(len(p) <= whatsapp.MAX_LEN for p in whatsapp.split_message("y" * 9000))
