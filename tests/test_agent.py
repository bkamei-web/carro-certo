"""Agent tests with the real Anthropic SDK over a fake HTTP transport (no API key or network needed).
The scripted 'model' replies exercise the tool loop end to end against the real backend."""
import json
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "agent.db"))

import httpx2  # noqa: E402
import anthropic  # noqa: E402
import pytest  # noqa: E402
from app import db  # noqa: E402
from app.agent import CarroCertoAgent, load_session, MODEL  # noqa: E402
from app.valuation import synthetic  # noqa: E402


def _msg(content, stop):
    return {"id": "msg_test", "type": "message", "role": "assistant", "model": MODEL, "content": content,
            "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 10}}


def _tool(i, name, inp):
    return {"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": inp}


SCRIPT = [
    _msg([{"type": "thinking", "thinking": "", "signature": "sig1"},
          _tool(1, "atualizar_dados", {"p": {"uf": "PR", "uso": "cidade", "kmMes": 900, "pessoas": 4, "orc": 160000, "cash": 40000,
                                             "corp": ["suv"], "comb": "eletrificado", "recarga": True},
                                       "u": {"marca": "Chevrolet", "modelo": "Onix LT", "ano": 2021, "km": 55000}})], "tool_use"),
    _msg([_tool(2, "recomendar_carros", {"quantidade": 3}), _tool(3, "avaliar_usado", {})], "tool_use"),
    _msg([{"type": "text", "text": "Recomendo três SUVs eletrificados. Seu Onix vale cerca de R$ X no mercado."}], "end_turn"),
    _msg([_tool(4, "atualizar_dados", {"car_id": "byd-songpro-gs"}), _tool(5, "simular_pagamento_e_custos", {})], "tool_use"),
    _msg([_tool(6, "comparar_propostas", {"propostas": [{"loja": "A", "preco": 192000, "aval": 60000, "taxa": 1.9, "prazo": 36},
                                                        {"loja": "B", "preco": 186000, "aval": 55000, "taxa": 1.9, "prazo": 36, "emplac": True}]}),
          _tool(7, "buscar_catalogo", {"texto": "haval"})], "tool_use"),
    _msg([{"type": "text", "text": "A proposta B sai mais barata no custo real."}], "end_turn"),
]


@pytest.fixture(scope="module")
def harness():
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            synthetic.generate()
    sent = []
    script = iter(SCRIPT)

    def handler(request: httpx2.Request):
        sent.append({"body": json.loads(request.content), "headers": dict(request.headers)})
        return httpx2.Response(200, json=next(script))

    client = anthropic.Anthropic(api_key="test", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    return CarroCertoAgent(client), sent


def test_request_shape(harness):
    agent, sent = harness
    reply = agent.reply("sess-1", "Moro em Curitiba, quero um SUV híbrido ou elétrico até 160 mil, tenho um Onix 2021 na troca")
    assert reply.startswith("Recomendo")
    body, headers = sent[0]["body"], sent[0]["headers"]
    assert body["model"] == "claude-opus-5-5"
    assert body["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in headers["anthropic-beta"]
    assert body["cache_control"] == {"type": "ephemeral"} and body["output_config"]["effort"]
    assert "thinking" not in body and "tool_choice" not in body          # Opus 5.5: thinking always on, no forced tools
    assert [t["name"] for t in body["tools"]][0] == "atualizar_dados"


def test_tool_results_and_history(harness):
    _, sent = harness
    # 2nd request carries the tool_result of atualizar_dados; thinking block replayed unchanged
    msgs = sent[1]["body"]["messages"]
    assert msgs[1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig1"}
    res = json.loads(msgs[2]["content"][0]["content"])
    assert res["usado"]["family_id"] == "gm-onix" and res["perfil"]["uf"] == "PR"
    # 3rd request: recommendations + market valuation (parallel results in ONE user message)
    results = sent[2]["body"]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["toolu_2", "toolu_3"]
    recs = json.loads(results[0]["content"])["recomendacoes"]
    assert len(recs) == 3 and all(r["motorizacao"] in ("Híbrido", "Híbrido flex", "Híbrido plug-in", "Elétrico") for r in recs)
    val = json.loads(results[1]["content"])
    assert val["canais"]["private_sale"]["valor"] > val["canais"]["dealer_tradein"]["valor"] and val["dados_sinteticos_demo"]


def test_second_turn_simulation_and_quotes(harness):
    agent, sent = harness
    reply = agent.reply("sess-1", "Gostei do Song Pro GS. Quanto fica a parcela? Recebi duas propostas: A e B.")
    assert "B" in reply
    sim = json.loads(sent[4]["body"]["messages"][-1]["content"][1]["content"])
    assert sim["carro"].startswith("BYD Song Pro") and {o["id"] for o in sim["opcoes_pagamento"]} >= {"vista", "cdc"}
    assert sim["ipva_aliquota_pct"] == 1.9                                 # PR
    ranking = json.loads(sent[5]["body"]["messages"][-1]["content"][0]["content"])["ranking"]
    assert ranking[0]["loja"] == "B"
    state, messages = load_session("sess-1")
    assert state["car"] == "byd-songpro-gs" and messages[0]["role"] == "user" and len(messages) == 12


def test_tool_errors_are_returned_not_raised():
    from app.agent import run_tool, _default_state
    out, err = run_tool(_default_state(), "comparar_custo_total", {"car_ids": ["nao-existe"]})
    assert not err and "erro" in out
    out, err = run_tool(_default_state(), "avaliar_usado", {})
    assert "Faltam dados" in out
