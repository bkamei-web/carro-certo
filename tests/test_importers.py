"""Open-data importers (Consumidor.gov.br, Latin NCAP, Inmetro PBEV, recalls) and YouTube links. Inputs are small
synthetic files laid out like the real ones; nothing here is real data."""
import copy
import json
import os
import tempfile
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "importers.db"))

import httpx  # noqa: E402
import pytest  # noqa: E402
from app import db, pricing  # noqa: E402
from app.reviews import importers, ranking, store, youtube  # noqa: E402

TODAY = date.today()
TABLES = ("safety_ratings", "recalls", "pbev_consumption", "consumer_reputation", "expert_reviews", "youtube_videos")


@pytest.fixture(autouse=True)
def clean():
    db.init_db()
    importers.init()
    youtube.init()

    def wipe():
        with db.session() as con:
            for t in TABLES:
                con.execute(f"DELETE FROM {t}")
        pricing.catalog.cache_clear()
    wipe()
    yield
    wipe()


def state(**pr):
    from app.main import DEFAULT_STATE
    st = copy.deepcopy(DEFAULT_STATE)
    st["p"]["pr"].update(pr)
    return st


# ---------------- Latin NCAP ----------------
NCAP_TEXT = """TODOS OS RESULTADOS
DESDE 2020
MARCA MODELO AIRBAGS ESTRELAS
CHEVROLET TRACKER * 6 91% 92% 54% 83%
MITSUBISHI L200 / TRITON
7 90% 91% 77% 92%
CABINE SIMPLES
HYUNDAI NOVO HB20 * 6 68% 75% 34% 65%
desde VIN XXXX
TOYOTA YARIS
6 66% 64% 54% 58%
SEDAN / HATCHBACK
KIA K4 * 6 92% 90% 77% 84%
FIAT ARGO / CRONOS 2 24% 10% 37% 7%
HYUNDAI HB20 2 19% 10% 43% 14%
até 02/06/2022 VIN YYYY
"""


def test_latin_ncap_parse_match_and_conflicts():
    rows = importers.parse_latin_ncap_text(NCAP_TEXT)
    names = [r["name"] for r in rows]
    assert names == ["CHEVROLET TRACKER", "MITSUBISHI L200 / TRITON CABINE SIMPLES", "HYUNDAI NOVO HB20", "TOYOTA YARIS SEDAN / HATCHBACK",
                     "KIA K4", "FIAT ARGO / CRONOS", "HYUNDAI HB20"]
    assert rows[0]["note"] == "patrocinado pela montadora" and "VIN XXXX" in rows[2]["note"] and "VIN YYYY" in rows[6]["note"]
    res = importers.import_latin_ncap(rows, today=TODAY)
    # Kia is not in the catalog; 'Yaris' must not match 'Yaris Cross'
    assert set(res["unmatched"]) == {"KIA K4", "TOYOTA YARIS SEDAN / HATCHBACK"}
    assert set(res["conflicts"]) == {"HYUNDAI NOVO HB20", "HYUNDAI HB20"}  # two results for the same model
    safety = importers.safety_for_all()
    # resolved by rule, nobody has to approve: the current-production result wins ('desde' over 'até', 'Novo X' over 'X')
    assert safety["hy-hb20-comfort"]["adult_pct"] == 68
    assert {"fiat-argo-drive", "fiat-cronos-drive"} <= set(safety) and importers.queue()["safety"] == []
    rejected = importers.queue("rejected")["safety"]
    assert [r["model"] for r in rejected] == ["Hb20"] and rejected[0]["reviewed_by"] == importers.AUTO


def test_a_person_rejection_survives_the_automatic_rules():
    importers.import_latin_ncap(importers.parse_latin_ncap_text(NCAP_TEXT), today=TODAY)
    argo = next(r for r in importers.queue("approved")["safety"] if r["model"].startswith("Argo"))
    importers.review("safety", argo["id"], False, "maria")
    importers.resolve_latest()
    assert "fiat-argo-drive" not in importers.safety_for_all()


def test_latin_ncap_changes_safety_attribute_and_warns():
    before = {r["id"]: r for r in pricing.recommend(state())}
    importers.import_latin_ncap(importers.parse_latin_ncap_text(NCAP_TEXT), today=TODAY)
    after = {r["id"]: r for r in pricing.recommend(state())}
    argo, tracker = after["fiat-argo-drive"], after["gm-tracker-lt"]
    seg = next(a for a in argo["explain"]["attributes"] if a["nome"] == "Segurança")
    assert seg["nivel"] == "fraco" and "Latin NCAP" in seg["detalhe"]
    assert any("proteção a adultos de só 24%" in w for w in argo["warn"])
    assert argo["score"] < before["fiat-argo-drive"]["score"]
    assert tracker["safety_test"]["adult_pct"] == 91 and not any("Latin NCAP" in w for w in tracker["warn"])
    assert importers.ncap_score({"adult_pct": 91, "child_pct": 92, "vru_pct": 54, "assist_pct": 83}) == pytest.approx(82.2)


# ---------------- Inmetro PBEV ----------------
def pbev_row(*rows):
    """One pdfplumber table row: each cell holds several vehicles separated by newlines, 33 columns."""
    cols = [[] for _ in range(33)]
    for r in rows:
        vals = {1: r["brand"], 2: r["model"], 3: r["version"], 4: r["engine"], 5: r["prop"], 21: r.get("gc", "\\"), 22: r.get("gh", "\\"),
                28: r.get("mj", "1,50"), 29: r.get("rng", "\\")}
        for i in range(33):
            cols[i].append(vals.get(i, "x"))
    return [["\n".join(c) for c in cols]]


def test_pbev_import_applies_strong_matches_only():
    table = pbev_row({"brand": "FIAT", "model": "MOBI", "version": "LIKE 1.0", "engine": "1.0-6V", "prop": "Combustão", "gc": "14,5", "gh": "15,8"},
                     {"brand": "CHEVROLET", "model": "ONIX", "version": "LT", "engine": "1.0T - 12V", "prop": "Combustão", "gc": "12,1", "gh": "15,3"},
                     {"brand": "BYD", "model": "DOLPHIN MINI", "version": "GS", "engine": "Elétrico", "prop": "Elétrico", "mj": "0,41", "rng": "280"},
                     {"brand": "VVWW", "model": "UNKNOWN", "version": "X", "engine": "1.0", "prop": "Combustão", "gc": "10,0", "gh": "11,0"})
    rows = list(importers.parse_pbev_tables([table]))
    assert len(rows) == 4 and rows[2]["mj_km"] == 0.41
    res = importers.import_pbev(rows, "pbev-teste.pdf", today=TODAY)
    assert res["approved"] >= 2 and res["unmatched"] == 1
    mobi = pricing.car_by_id("fiat-mobi-like")
    assert (mobi["kml_city"], mobi["kml_hwy"], mobi["consumption_source"]) == (14.5, 15.8, "inmetro_pbev")
    mini = pricing.car_by_id("byd-dolphinmini-gs")
    assert mini["kwh_100km"] == pytest.approx(11.4) and mini["ev_range_km"] == 280 and mini["consumption_source"] == "inmetro_pbev"
    assert importers._undouble("VVWW") == "VW" and importers._undouble("AAUUDDII") == "AUDI" and importers._undouble("FIAT") == "FIAT"


# ---------------- Consumidor.gov.br ----------------
def cgov_csv(rows):
    head = "Região;UF;Cidade;Sexo;Faixa Etária;Data Abertura;Data Resposta;Data Finalização;Tempo Resposta;Nome Fantasia;Segmento de Mercado;" \
           "Área;Assunto;Grupo Problema;Problema;Como Comprou Contratou;Procurou Empresa;Respondida;Situação;Avaliação Reclamação;Nota do Consumidor"
    d = (TODAY - timedelta(days=40)).strftime("%d/%m/%Y")
    lines = [head] + [f"SE;SP;São Paulo;M;entre 31 a 40 anos;{d};{d};{d};3;{name};{seg};{area};x;x;x;Loja física;S;{resp};Finalizada avaliada;{ev};{nota}"
                      for name, seg, area, resp, ev, nota in rows]
    return "\n".join(lines).encode("latin-1").decode("latin-1")


def test_consumidor_gov_is_out_of_the_score_by_default():
    rows = [("Hyundai", "Fabricantes", "Veículos", "S", "Resolvida", "5")] * 20
    importers.import_consumidor_gov(cgov_csv(rows), today=TODAY)
    assert "Hyundai" not in ranking.build()["brands"]


def test_consumidor_gov_aggregates_automakers_only(monkeypatch):
    monkeypatch.setattr(ranking, "CONSUMER_SOURCES_IN_SCORE", {"reclame_aqui", "consumidor_gov"})
    auto = "Fabricantes - Eletroeletrônicos, Produtos de Telefonia e Informática, Automóveis"
    rows = [("Hyundai", auto, "Veículos", "S", "Resolvida", "5")] * 30 + [("Hyundai", auto, "Veículos", "S", "Não Resolvida", "1")] * 10 \
        + [("Hyundai", auto, "Veículos", "N", "Não Avaliada", "")] * 5 \
        + [("Banco Hyundai Capital", "Bancos, Financeiras e Administradoras de Cartão", "Serviços Financeiros", "S", "Resolvida", "5")] * 50
    res = importers.import_consumidor_gov(cgov_csv(rows), today=TODAY)
    assert res["Hyundai"]["status"] == "approved"
    row = store.queue("approved")["consumer"][0]
    assert row["source"] == "consumidor_gov" and row["complaints"] == 45 and row["evaluated"] == 40  # the bank stays out
    assert row["solved_pct"] == 75 and row["answered_pct"] == pytest.approx(88.9, abs=.1)
    # index: (88.9*2 + consumer 0-10 (mean 4 of 1-5 -> 7.5) *10*3 + 75*3) / 80
    assert row["ra_score"] == pytest.approx(importers.cgov_score(40 / 45 * 100, 4.0, 75), abs=.01)
    b = ranking.build()["brands"]["Hyundai"]
    assert b["fontes"][0]["fonte"] == "Consumidor.gov.br" and b["fonte"] == "Consumidor.gov.br"
    with pytest.raises(ValueError):
        list(importers.parse_consumidor_gov("a;b;c\n1;2;3"))


def test_two_consumer_sources_are_combined(monkeypatch):
    monkeypatch.setattr(ranking, "CONSUMER_SOURCES_IN_SCORE", {"reclame_aqui", "consumidor_gov"})
    rows = [("Hyundai", "Fabricantes", "Veículos", "S", "Resolvida", "5")] * 20
    importers.import_consumidor_gov(cgov_csv(rows), today=TODAY)
    store.upsert("consumer", {"source": "reclame_aqui", "brand": "Hyundai", "period_start": (TODAY - timedelta(days=200)).isoformat(),
                              "period_end": (TODAY - timedelta(days=30)).isoformat(), "consumer_score": 5, "answered_pct": 100, "solved_pct": 60,
                              "would_return_pct": 50, "evaluated": 20, "source_url": "https://www.reclameaqui.com.br/empresa/x/"}, "feed")
    b = ranking.build()["brands"]["Hyundai"]
    assert {f["fonte"] for f in b["fontes"]} == {"Reclame Aqui", "Consumidor.gov.br"}
    assert min(f["nota"] for f in b["fontes"]) < b["nota"] < max(f["nota"] for f in b["fontes"])


# ---------------- recalls ----------------
def test_recalls_become_alerts():
    d = (TODAY - timedelta(days=100)).strftime("%d/%m/%Y")
    old = (TODAY - timedelta(days=5 * 365)).strftime("%d/%m/%Y")
    text = f"Fornecedor;Produto;Data de Início;Quantidade;Defeito;Risco\nGM;Tracker;{d};12.345;Fixação do cinto;Lesões\nGM;Tracker;{old};100;x;y\n"
    assert importers.import_recalls(text, today=TODAY) == {"approved": 2, "skipped": 0}
    tracker = {r["id"]: r for r in pricing.recommend(state())}["gm-tracker-lt"]
    assert any(w.startswith("1 recall nos últimos 3 anos") for w in tracker["warn"])
    assert importers.recalls_for(pricing.car_by_id("gm-tracker-lt"))[0]["units"] == 12345
    with pytest.raises(ValueError):
        importers.import_recalls("x;y\n1;2\n")


# ---------------- YouTube ----------------
def test_youtube_links_are_curated_fresh_and_never_scored(monkeypatch, tmp_path):
    (tmp_path / "youtube_channels.json").write_text(json.dumps({"channels": [
        {"name": "Revista Teste", "id": "UCok", "verified": True}, {"name": "Não conferido", "id": "UCnope", "verified": False}]}))
    monkeypatch.setattr(youtube, "DATA_DIR", tmp_path)
    recent = (TODAY - timedelta(days=200)).isoformat() + "T10:00:00Z"
    too_old = (TODAY - timedelta(days=5 * 365)).isoformat() + "T10:00:00Z"
    calls = []

    def item(vid, title, when):
        return {"snippet": {"title": title, "publishedAt": when, "resourceId": {"videoId": vid}}}

    def handler(req):
        calls.append((req.url.path, dict(req.url.params)))
        path = req.url.path
        if path.endswith("/channels"):
            assert req.url.params["id"] == "UCok"  # unverified channels are never queried
            return httpx.Response(200, json={"items": [{"id": "UCok", "contentDetails": {"relatedPlaylists": {"uploads": "UUok"}}}]})
        if path.endswith("/playlistItems"):
            if "pageToken" not in req.url.params:
                return httpx.Response(200, json={"nextPageToken": "p2", "items": [
                    item("v1", "Avaliação Chevrolet Tracker Premier: vale a pena?", recent),
                    item("v2", "Tracker: preço e lançamento", recent),                                  # not a review
                    item("v3", "Comparativo: Nissan Kicks x Honda HR-V", recent)]})                     # both models
            return httpx.Response(200, json={"nextPageToken": "p3", "items": [item("v4", "Avaliação Chevrolet Onix antigo", too_old)]})
        if path.endswith("/videos"):
            return httpx.Response(200, json={"items": [{"id": "v1", "statistics": {"viewCount": "1234"}}]})
        raise AssertionError(f"unexpected call {path}")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    res = youtube.fetch_all(client=client, key="k", today=TODAY)
    assert res["saved"] == 3 and res["por_canal"]["Revista Teste"] == {"paginas": 2, "videos": 3}
    assert not any(p.endswith("/search") for p, _ in calls)  # the uploads playlist is read; search quota is not used
    assert len([p for p, _ in calls if p.endswith("/playlistItems")]) == 2  # stops at videos older than 4 years
    car = pricing.car_by_id("gm-tracker-lt")
    assert youtube.videos_for(car) == [{"titulo": "Avaliação Chevrolet Tracker Premier: vale a pena?", "canal": "Revista Teste",
                                        "publicado_em": recent[:10], "visualizacoes_no_youtube": 1234,
                                        "link": "https://www.youtube.com/watch?v=v1"}]
    assert youtube.videos_for(pricing.car_by_id("honda-hrv-ex"))[0]["link"].endswith("v3")  # a comparison counts for both
    assert ranking.build()["cars"].get("gm-tracker-lt") is None  # videos alone never create a reputation
    later = datetime.now(timezone.utc) + timedelta(days=31)
    assert youtube.videos_for(car, now=later) == [] and youtube.purge_stale(now=later) == 3  # 30-day rule
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        youtube.fetch_all(client=client)


def test_youtube_handles_are_accepted_only_when_the_name_matches(monkeypatch, tmp_path):
    (tmp_path / "youtube_channels.json").write_text(json.dumps({"channels": [
        {"name": "Auto Super", "handle": "@autosuperbr", "resolve": True, "match": "auto super"},
        {"name": "Carro Chefe", "handle": "@carrochefe", "resolve": True, "match": "carro chefe"},
        {"name": "Sumiu", "handle": "@naoexiste", "resolve": True}]}))
    monkeypatch.setattr(youtube, "DATA_DIR", tmp_path)
    titles = {"@autosuperbr": ("UCauto", "Autosuper"), "@carrochefe": ("UCoutro", "Receitas do Chef")}

    def handler(req):
        h = req.url.params.get("forHandle")
        if h in titles:
            cid, title = titles[h]
            return httpx.Response(200, json={"items": [{"id": cid, "snippet": {"title": title}}]})
        return httpx.Response(200, json={})
    found, notes = youtube.resolve_handles(httpx.Client(transport=httpx.MockTransport(handler)), "k")
    assert found == {"UCauto": "Auto Super"}  # 'Auto Super' matches 'Autosuper'; a chef's channel on that @ does not
    assert any("não confere" in n and "Carro Chefe" in n for n in notes) and any("Sumiu" in n for n in notes)


def test_youtube_channel_file_has_the_top_ten():
    names = {c["name"] for c in json.loads((youtube.DATA_DIR / "youtube_channels.json").read_text(encoding="utf-8"))["channels"]}
    assert {"Opinião Sincera", "Acelerados", "Carro Chefe", "Auto Super", "AutoPapo", "Project Car Brasil",
            "Mundo Sobre Rodas", "Webmotors", "DR Auto Mecânica", "Quatro Rodas"} <= names


@pytest.mark.parametrize("title, expected", [
    ("AVALIAÇÃO do novo Chevrolet Onix Plus Premier", ["Onix Plus"]),
    ("MELHOR QUE RENEGADE? Avaliação Renault Duster Iconic Plus 1.3 2025 - Motor, espaço, preço", ["Duster"]),
    ("Andamos na Nova Chevrolet Montana 1.2 Turbo Premier: melhor que Fiat Strada e Toro?", ["Montana"]),
    ("TESTAMOS O BYD YUAN PRO: SUV ELÉTRICO COM PREÇO DE VW T-CROSS E HYUNDAI CRETA VALE A PENA?", ["Yuan Pro"]),
    ("TOYOTA SW4 DIAMOND: VALE A PENA PAGAR R$ 433 MIL NO SUV DA HILUX?", ["SW4"]),
    ("DIRIGIMOS O C16, O COMMANDER ELÉTRICO DA LEAPMOTOR, QUE VIRÁ PARA O BRASIL", []),
    ("COMPARATIVO DA QUATRO RODAS COLOCA EX2 E DOLPHIN MINI LADO A LADO", ["Dolphin Mini"]),  # 'EX2' is short: needs 'Geely'
    ("Teste: Fiat 208? não; Peugeot 208 Active 2026", ["208"]),
    ("O que Mudou no Novo Ford Territory 2026 e Vale a Pena?", ["Territory"]),
    ("TERA, POLO ou NIVUS? Qual Volkswagen levar pelo mesmo dinheiro em 2025? Comparativo", ["Nivus", "Polo", "Tera"]),
])
def test_youtube_title_matching(title, expected):
    from app.offers.store import _norm
    models = sorted({(c["brand"], c["model"]) for c in pricing.catalog()}, key=lambda bm: -len(bm[1]))
    other = importers.KNOWN_BRANDS | {_norm(c["brand"]) for c in pricing.catalog()}
    got = sorted(m for _, m in youtube.models_in_title(title, models, other))
    assert got == sorted(m for m in expected if any(cm == m for _, cm in models))


def test_admin_import_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main, "ADMIN_TOKEN", "t")
    c = TestClient(main.app)
    d = (TODAY - timedelta(days=10)).isoformat()
    csv_text = f"marca;modelo;data_inicio;defeito\nVolkswagen;Polo;{d};Freio\n".encode("latin-1")
    r = c.post("/api/admin/reviews/import/recalls", files={"file": ("r.csv", csv_text)}, headers={"x-admin-token": "t"})
    assert r.status_code == 200 and r.json()["approved"] == 1
    assert c.post("/api/admin/reviews/import/recalls", files={"file": ("r.csv", b"a;b\n1;2")}, headers={"x-admin-token": "t"}).status_code == 422
    body = c.get("/api/reviews/vw-polo-track").json()
    assert body["recalls_36m"][0]["defect"] == "Freio" and body["videos"] == [] and body["consumption_source"] == "estimate"
    q = c.get("/api/admin/reviews?status=approved", headers={"x-admin-token": "t"}).json()
    assert {"consumer", "expert", "safety", "recall", "pbev"} <= set(q)


def test_admin_page_is_served_and_actions_need_the_token(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    c = TestClient(main.app)
    r = c.get("/admin")
    assert r.status_code == 200 and "Carro Certo · Administração" in r.text and r.headers["x-robots-tag"] == "noindex"
    monkeypatch.setattr(main, "ADMIN_TOKEN", "t")
    assert c.get("/api/admin/reviews").status_code == 403
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    assert c.post("/api/admin/reviews/youtube", headers={"x-admin-token": "t"}).status_code == 400



def test_pbev_keeps_newest_model_year_same_engine_and_powertrain():
    table = pbev_row(
        {"brand": "JEEP", "model": "RENEGADE", "version": "SPORT T270", "engine": "1.3T-16V", "prop": "Combustão", "gc": "10,2", "gh": "11,5"},
        {"brand": "JEEP", "model": "RENEGADE", "version": "SPORT T270 (MY27)", "engine": "1.3T-16V", "prop": "Combustão", "gc": "10,9", "gh": "12,0"},
        {"brand": "CHEVROLET", "model": "ONIX", "version": "MT", "engine": "1.0T - 12V", "prop": "Combustão", "gc": "13,7", "gh": "17,7"},
        {"brand": "CHEVROLET", "model": "ONIX", "version": "MT", "engine": "1.0 - 12 V", "prop": "Combustão", "gc": "13,5", "gh": "16,3"},
        {"brand": "VVWW", "model": "NIVUS", "version": "GTS 1.4TSI", "engine": "1.4-16V", "prop": "Combustão", "gc": "11,6", "gh": "14,2"},
        {"brand": "VW", "model": "NIVUS", "version": "COMFORTLINE TSI", "engine": "1.0-12V", "prop": "Combustão", "gc": "12,4", "gh": "14,8"},
        {"brand": "TOYOTA", "model": "COROLLA", "version": "GLI HEV", "engine": "1.8 16V", "prop": "Híbrido", "gc": "17,5", "gh": "15,2"},
        {"brand": "TOYOTA", "model": "COROLLA", "version": "GLI", "engine": "2.0-16V", "prop": "Combustão", "gc": "11,6", "gh": "14,6"},
        {"brand": "RENAULT", "model": "KARDIAN", "version": "EVO AT", "engine": "1.0 12V", "prop": "Combustão", "gc": "12,7", "gh": "14,7"})
    importers.import_pbev(list(importers.parse_pbev_tables([table])), "t.pdf", today=TODAY)
    car = pricing.car_by_id
    assert (car("jeep-renegade-sport")["kml_city"], car("jeep-renegade-sport")["kml_hwy"]) == (10.9, 12.0)  # MY27 over no year
    assert car("gm-onix-base")["kml_hwy"] == 16.3  # aspirated engine for 'Onix 1.0 MT'
    assert car("vw-nivus-comfortline")["kml_city"] == 12.4  # '170 TSI' is a 1.0: never the GTS 1.4
    assert car("tyt-corolla-xei")["kml_city"] == 11.6 and car("tyt-corolla-gli-hev")["kml_city"] == 17.5  # hybrid row stays on the hybrid
    kardians = [c for c in pricing.catalog() if c["model"] == "Kardian"]
    assert kardians and all(c["consumption_source"] == "inmetro_pbev" for c in kardians)  # one row, every trim with that engine
    assert importers.model_year("PREM DM (MY27)") == 27 and importers.model_year("GTS (MY 2026)") == 26 and importers.model_year("X") == 0
    assert importers._displacement("Highline 250 TSI") == "1.4" and importers._displacement("Toro Freedom T270") == "1.3"



def test_admin_resolve_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main, "ADMIN_TOKEN", "t")
    importers.import_latin_ncap(importers.parse_latin_ncap_text(NCAP_TEXT), today=TODAY)
    r = TestClient(main.app).post("/api/admin/reviews/resolve", headers={"x-admin-token": "t"}).json()
    assert r["seguranca_aprovados"] >= 4 and r["seguranca_rejeitados"] == 1
