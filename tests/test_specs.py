"""Official spec sheets: validation against the document text, mapping to catalog trims, effect on the score,
collection (official domains only, never around a refusal), API and agent. All documents here are synthetic."""
import copy
import json
import os
import tempfile
from datetime import date

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "specs.db"))

import httpx  # noqa: E402
import pytest  # noqa: E402
from app import db, pricing  # noqa: E402
from app.specs import collect, extract, score, store  # noqa: E402
from app.specs.fields import FIELDS  # noqa: E402

TODAY = date.today()
SHEET = """FICHA TÉCNICA HYUNDAI CRETA 2027
Versões: Comfort | Limited | Platinum
Comprimento (mm) 4.330 Largura (mm) 1.790 Altura (mm) 1.635 Entre-eixos 2,61 m
Porta-malas (litros) 422  Peso em ordem de marcha (kg) 1.275  Potência máxima (cv) 120  Torque 17,5 kgfm
Central multimídia 10,25"  Painel de instrumentos digital 10,25"  Carregador de celular por indução
Android Auto e Apple CarPlay sem fio  Airbags 6  Frenagem autônoma de emergência  Alerta de ponto cego
"""


def S(v, unit=None, ev=None, img=False):
    return {"value": v, "unit": unit, "evidence": ev, "from_image": img}


def blank():
    return {k: S(None) for k in FIELDS}


def creta_extraction():
    common = {"length_mm": S(4330, "mm", "Comprimento (mm) 4.330"), "width_mm": S(1790, "mm"), "height_mm": S(1635, "mm"),
              "wheelbase_mm": S(2.61, "m", "Entre-eixos 2,61 m"), "trunk_l": S(422, "L"), "curb_weight_kg": S(1275, "kg")}
    limited = {**blank(), **common, "hp": S(120, "cv"), "torque_nm": S(17.5, "kgfm"), "screen_in": S(10.25, "pol"),
               "cluster_in": S(10.25, "pol"), "wireless_charger": S(True, None, "Carregador de celular por indução", True),
               "wireless_mirroring": S(True, None, "Android Auto e Apple CarPlay sem fio", True), "airbags": S(6),
               "aeb": S(True, None, "Frenagem autônoma de emergência", True), "blind_spot": S(True, None, "Alerta de ponto cego", True),
               "accel_0_100_s": S(9.1, "s", "0 a 100 em 9,1 s"),                 # not in the text: must be dropped
               "adaptive_cruise": S(True, None, "Piloto automático adaptativo")}  # label not in the text: dropped
    return {"is_spec_sheet": True, "brand": "Hyundai", "model": "Creta", "model_year": 2027, "notes": "",
            "versions": [{"name": "Limited", "specs": limited}]}


@pytest.fixture(autouse=True)
def clean():
    db.init_db()
    store.init()
    with db.session() as con:
        con.execute("DELETE FROM spec_values")
        con.execute("DELETE FROM spec_docs")
    pricing.catalog.cache_clear()
    yield
    with db.session() as con:
        con.execute("DELETE FROM spec_values")
        con.execute("DELETE FROM spec_docs")
    pricing.catalog.cache_clear()


def test_validation_rules():
    assert store.validate("length_mm", S(4330, "mm"), SHEET) == (4330, "texto")
    assert store.validate("wheelbase_mm", S(2.61, "m"), SHEET) == (2610, "texto")          # meters to mm
    assert store.validate("torque_nm", S(17.5, "kgfm"), SHEET)[0] == pytest.approx(171.62)  # kgfm to N·m
    assert store.validate("hp", S(150, "cv"), SHEET) is None                                # not in the document
    assert store.validate("airbags", S(60), SHEET + " 60") is None                         # implausible
    assert store.validate("aeb", S(True, None, "Frenagem autônoma de emergência", True), SHEET) == (True, "imagem")
    assert store.validate("aeb", S(True, None, "Frenagem inventada"), SHEET) is None
    assert "1.275" in store.number_variants(1275) and "2,61" in store.number_variants(2.61)
    assert not store.found_in_text(275, "Peso 1.275 kg")  # 275 is part of 1.275, not a value of its own


def test_sheet_maps_to_the_named_trim_and_body_values_to_every_trim():
    res = store.save_document({"url": "https://www.hyundai.com.br/ficha-creta.pdf", "brand": "Hyundai", "model": "Creta", "kind": "pdf"},
                              creta_extraction(), SHEET, TODAY)
    assert res["values_dropped"] == 2
    sp = store.specs_for_all()
    lim, comf = sp["hy-creta-limited"], sp["hy-creta-comfort"]
    assert lim["screen_in"]["value"] == 10.25 and lim["wheelbase_mm"]["value"] == 2610 and "accel_0_100_s" not in lim
    assert "adaptive_cruise" not in lim
    assert comf["length_mm"]["value"] == 4330 and "screen_in" not in comf  # body size yes, Limited's equipment no
    car = pricing.car_by_id("hy-creta-limited")
    assert car["hp"] == 120 and car["trunk_l"] == 422 and car["spec"]["airbags"]["value"] == 6


def test_pickup_bed_goes_to_cargo_not_trunk():
    ext = {"is_spec_sheet": True, "brand": "BYD", "model": "Shark", "model_year": 2026, "notes": "", "versions": [{"name": "GS", "specs": {
        **blank(), "cargo_l": S(1200, "l"), "trunk_l": S(1200, "l")}}]}
    store.save_document({"url": "https://www.byd.com/x.pdf", "brand": "BYD", "model": "Shark", "kind": "pdf"}, ext, "Volume da caçamba (l) 1.200", TODAY)
    sp = store.specs_for_all()["byd-shark"]
    assert "trunk_l" not in sp and sp["cargo_l"]["value"] == 1200
    assert pricing.car_by_id("byd-shark")["trunk_l"] == 1200


def _state():
    from app.main import DEFAULT_STATE
    return copy.deepcopy(DEFAULT_STATE)


def test_sheet_changes_tech_safety_space_and_explains_it():
    before = {r["id"]: r for r in pricing.recommend(_state())}["hy-creta-limited"]
    store.save_document({"url": "https://www.hyundai.com.br/ficha-creta.pdf", "brand": "Hyundai", "model": "Creta", "kind": "pdf"},
                        creta_extraction(), SHEET, TODAY)
    r = {r["id"]: r for r in pricing.recommend(_state())}["hy-creta-limited"]
    attrs = {a["nome"]: a for a in r["explain"]["attributes"]}
    assert 'multimídia de 10,25"' in attrs["Tecnologia e conforto"]["detalhe"] and "ficha oficial" in attrs["Tecnologia e conforto"]["detalhe"]
    assert attrs["Segurança"]["detalhe"].startswith("6 airbags, frenagem automática")
    assert "entre-eixos de 2,61 m" in attrs["Espaço"]["detalhe"]
    assert r["spec"]["screen_in"] == 10.25 and r["spec_source"].endswith("ficha-creta.pdf")
    assert "estimativa" in {a["nome"]: a for a in before["explain"]["attributes"]}["Tecnologia e conforto"]["detalhe"]
    e = r["explain"]
    assert e["priority_score"] + sum(a["pontos"] for a in e["adjustments"]) == r["score"]


def test_score_helpers():
    sp = {k: {"value": v} for k, v in {"screen_in": 7.0, "wired_mirroring": True, "wireless_mirroring": False}.items()}
    s, txt = score.tech(sp)
    assert s == pytest.approx((.3 * .5 + .2 * .5) / .5) and "espelhamento com cabo" in txt
    assert score.tech({}) is None and score.safety({"aeb": {"value": True}}) is None  # airbags needed for a safety score
    assert score.performance_extra({"curb_weight_kg": {"value": 1100}}, 110)[0] == pytest.approx(6 / 11)


def fake_claude(responses):
    import httpx2
    queue = list(responses)

    def handler(req):
        body = json.loads(req.content)
        p = queue.pop(0)
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": body["model"],
                                         "content": [{"type": "text", "text": p if isinstance(p, str) else json.dumps(p)}],
                                         "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
    import anthropic
    return anthropic.Anthropic(api_key="x", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))


def test_collect_uses_official_sites_only_and_never_works_around_a_refusal(monkeypatch):
    monkeypatch.setattr(collect, "robots_allows", lambda url: True)
    blog = {"url": "https://blog-de-carros.com/creta.pdf", "kind": "pdf", "model_year": 2027, "publisher": "terceiro"}
    aggregator = {"url": "https://www.carrosnaweb.com.br/creta.pdf", "kind": "pdf", "model_year": 2027, "publisher": "montadora"}
    # official pass finds only a blog; the web-wide pass refuses third-party documents and the aggregator blocklist
    client = fake_claude(["achados", {"sources": [blog]}, "achados", {"sources": [blog, aggregator]}])
    assert collect.collect_model("Hyundai", "Creta", ["hyundai.com.br"], client=client) == {"status": "nao_encontrado"}
    calls = []
    http = httpx.Client(transport=httpx.MockTransport(lambda req: calls.append(str(req.url)) or httpx.Response(403)))
    client = fake_claude(["achados", {"sources": [{"url": "https://www.hyundai.com.br/a.pdf", "kind": "pdf", "model_year": 2027, "publisher": "montadora"},
                                                   {"url": "https://www.hyundai.com.br/b.pdf", "kind": "pdf", "model_year": 2026, "publisher": "montadora"}]}])
    assert collect.collect_model("Hyundai", "Creta", ["hyundai.com.br"], client=client, http=http) == {"status": "bloqueado"}
    assert calls == ["https://www.hyundai.com.br/a.pdf"]  # stops at the first refusal
    cov = {(m["marca"], m["modelo"]): m for m in store.coverage()}
    assert cov[("Hyundai", "Creta")]["ultimo_documento"]["status"] == "bloqueado"


def to_wire(ext):
    """The internal extraction as Claude returns it: lists of the fields found, no nulls."""
    out = {**ext, "versions": []}
    for v in ext["versions"]:
        nums, feats = [], []
        for k, sp in v["specs"].items():
            if sp is None or sp.get("value") is None:
                continue
            base = {"field": k, "evidence": sp.get("evidence") or "", "from_image": bool(sp.get("from_image"))}
            if FIELDS[k][2] == "bool":
                feats.append({**base, "has": sp["value"]})
            else:
                nums.append({**base, "value": sp["value"], "unit": sp.get("unit") or ""})
        out["versions"].append({"name": v["name"], "numbers": nums, "features": feats})
    return out


def _unions(x):
    if isinstance(x, dict):
        return ("anyOf" in x or "oneOf" in x or isinstance(x.get("type"), list)) + sum(_unions(v) for v in x.values())
    return sum(_unions(v) for v in x) if isinstance(x, list) else 0


def test_schemas_stay_within_the_api_union_limit():
    # The API refuses schemas with more than 16 nullable/union parameters (it failed in production with 87).
    assert _unions(extract.SCHEMA) == 0 and _unions(extract.SOURCES_SCHEMA) == 0
    back = extract.to_internal(to_wire(creta_extraction()))
    orig = creta_extraction()
    assert back["versions"][0]["specs"]["cluster_in"]["value"] == orig["versions"][0]["specs"]["cluster_in"]["value"]


def test_web_wide_pass_takes_the_automakers_own_sheet_hosted_elsewhere(monkeypatch):
    monkeypatch.setattr(collect, "robots_allows", lambda url: True)
    monkeypatch.setattr(extract, "pdf_to_inputs", lambda b: (SHEET, []))
    press = {"url": "https://media.exemplo-imprensa.com/creta-ficha.pdf", "kind": "pdf", "model_year": 2027, "publisher": "montadora"}
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, content=b"%PDF-1.4 ficha")))
    client = fake_claude(["achados", {"sources": []}, "achados", {"sources": [press]}, to_wire(creta_extraction())])
    res = collect.collect_model("Hyundai", "Creta", ["hyundai.com.br"], client=client, http=http)
    assert res["status"] == "ok" and res["values_kept"] > 0


def test_process_reads_the_sheet_with_claude(monkeypatch):
    monkeypatch.setattr(extract, "pdf_to_inputs", lambda b: (SHEET, []))
    client = fake_claude([to_wire(creta_extraction())])
    res = collect.process("Hyundai", "Creta", "upload:creta.pdf", "pdf", b"%PDF-1.4", client=client)
    assert res["status"] == "ok" and res["values_kept"] > 0
    assert pricing.car_by_id("hy-creta-limited")["spec"]["cluster_in"]["value"] == 10.25


def test_api_and_agent(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main, agent
    store.save_document({"url": "https://www.hyundai.com.br/ficha-creta.pdf", "brand": "Hyundai", "model": "Creta", "kind": "pdf"},
                        creta_extraction(), SHEET, TODAY)
    c = TestClient(main.app)
    body = c.get("/api/specs/hy-creta-limited").json()
    assert any(f["campo"] == "screen_in" and f["valor"] == 10.25 for f in body["ficha"]) and not body["sem_ficha_oficial"]
    assert c.get("/api/specs/nope").status_code == 404
    monkeypatch.setattr(main, "ADMIN_TOKEN", "t")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = c.post("/api/admin/specs/upload", files={"file": ("f.pdf", b"%PDF-1.4")}, data={"brand": "Hyundai", "model": "Creta"}, headers={"x-admin-token": "t"})
    assert r.status_code == 400
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")
    r = c.post("/api/admin/specs/upload", files={"file": ("f.pdf", b"nao e pdf")}, data={"brand": "Hyundai", "model": "Creta"}, headers={"x-admin-token": "t"})
    assert r.status_code == 422
    assert any(m["modelo"] == "Creta" for m in c.get("/api/admin/specs/coverage", headers={"x-admin-token": "t"}).json()["modelos"])
    out = json.loads(agent.run_tool(agent._default_state(), "ficha_tecnica", {"car_ids": ["hy-creta-limited", "gm-tracker-lt"]})[0])
    a, b = out["versoes"]
    assert a["ficha_oficial"]["Tela da multimídia"] == "10.25 pol." and a["fonte"].endswith("ficha-creta.pdf")
    assert b["ficha_oficial"] is None and b["estimativas_do_catalogo"]["potencia_cv"] > 0


def test_collect_links_reads_pdfs_and_follows_index_pages(monkeypatch):
    monkeypatch.setattr(collect, "robots_allows", lambda url: True)
    monkeypatch.setattr(extract, "pdf_to_inputs", lambda b: (SHEET, []))
    page = '<a href="/uploads/br/attachment/1/ficha-creta-my27.pdf">Ficha</a> <a href="https://outro.site/x.pdf">x</a>'

    def handler(req):
        if req.url.path.endswith(".pdf"):
            return httpx.Response(200, content=b"%PDF-1.4 ficha")
        return httpx.Response(200, text=page)
    http = httpx.Client(transport=httpx.MockTransport(handler))
    entries = [{"brand": "Hyundai", "model": "Creta", "url": "https://media.exemplo.com/br-pt/hyundai/creta"}]
    out = collect.collect_links(entries, client=fake_claude([to_wire(creta_extraction())]), http=http)
    assert list(out) == ["https://media.exemplo.com/uploads/br/attachment/1/ficha-creta-my27.pdf"]  # other site ignored
    assert next(iter(out.values())).startswith("ok")
    # second run skips what was already read, without calling Claude
    assert collect.collect_links(entries, client=fake_claude([]), http=http) == {
        "https://media.exemplo.com/uploads/br/attachment/1/ficha-creta-my27.pdf": "já lida"}


def test_collect_links_respects_robots_and_refusals(monkeypatch):
    monkeypatch.setattr(collect, "robots_allows", lambda url: "proibido" not in url)
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(403)))
    entries = [{"brand": "Hyundai", "model": "Creta", "url": "https://a.com/proibido/f.pdf"},
               {"brand": "Hyundai", "model": "Creta", "url": "https://b.com/f1.pdf"},
               {"brand": "Hyundai", "model": "Creta", "url": "https://b.com/f2.pdf"}]
    out = collect.collect_links(entries, client=fake_claude([]), http=http)
    assert out == {"https://a.com/proibido/f.pdf": "robots", "https://b.com/f1.pdf": "bloqueado",
                   "https://b.com/f2.pdf": "bloqueado (site recusou antes)"}


def test_spec_links_file_uses_catalog_models():
    import csv
    from app.config import DATA_DIR
    models = {(r["brand"], r["model"]) for r in csv.DictReader(open(DATA_DIR / "catalog_new.csv", encoding="utf-8"))}
    assert all((e["brand"], e["model"]) in models for e in collect.links())


def test_coverage_lists_every_refused_link_until_read(monkeypatch):
    store.init()
    a, b = "https://media.exemplo.com/a.pdf", "https://media.exemplo.com/b.pdf"
    for u in (a, b):
        store.record_failure({"url": u, "brand": "Hyundai", "model": "Creta", "kind": "pdf"}, "bloqueado", "x")
    row = next(m for m in store.coverage() if m["modelo"] == "Creta")
    assert set(row["baixar"]) >= {a, b}
    monkeypatch.setattr(extract, "pdf_to_inputs", lambda raw: (SHEET, []))
    collect.process("Hyundai", "Creta", a, "pdf", b"%PDF", client=fake_claude([to_wire(creta_extraction())]))
    row = next(m for m in store.coverage() if m["modelo"] == "Creta")
    assert a not in row["baixar"] and b in row["baixar"]
