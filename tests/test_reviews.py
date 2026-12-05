"""Review ranking: validation, the scoring rules, the effect on the recommendation score, API, agent tool and collector.
All review data here is synthetic and only exists in a temporary database."""
import copy
import json
import os
import re
import tempfile
from datetime import date, timedelta

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "reviews.db"))

import pytest  # noqa: E402
from app import db, pricing  # noqa: E402
from app.reviews import ranking, store, collect  # noqa: E402

TODAY = date.today()  # all dates are relative, so the tests do not expire
ago = lambda days: (TODAY - timedelta(days=days)).isoformat()  # noqa: E731
RA = "https://www.reclameaqui.com.br/empresa/x/"


@pytest.fixture(autouse=True)
def clean_db():
    db.init_db()
    pricing.catalog.cache_clear()
    store.init()
    with db.session() as con:
        con.execute("DELETE FROM consumer_reputation")
        con.execute("DELETE FROM expert_reviews")
    yield
    with db.session() as con:  # the test DB is shared across files: leave no review data behind
        con.execute("DELETE FROM consumer_reputation")
        con.execute("DELETE FROM expert_reviews")


def consumer(**kw):
    base = {"source": "reclame_aqui", "brand": "Hyundai", "period_start": ago(214), "period_end": ago(30), "consumer_score": 7.5,
            "answered_pct": 100, "solved_pct": 85, "would_return_pct": 75, "complaints": 2000, "evaluated": 1000, "source_url": RA, "synthetic": 1}
    base.update(kw)
    return base


def expert(**kw):
    base = {"source": "quatrorodas", "brand": "Hyundai", "model": "Creta", "version": None, "review_type": "avaliacao", "score_raw": 8,
            "score_scale": 10, "published_on": ago(90), "verdict": "x", "pros": ["a"], "cons": ["b"],
            "url": "https://quatrorodas.abril.com.br/x/", "synthetic": 1}
    base.update(kw)
    return base


def test_reclame_aqui_formula_and_validation():
    # (IR*2 + MA*10*3 + IS*3 + IN*2) / 100
    assert store.ra_formula(100, 7.5, 85, 75) == pytest.approx(8.3)  # (200 + 225 + 255 + 150) / 100
    assert store.upsert("consumer", consumer(), "feed", TODAY)["status"] == "approved"
    row = store.queue("approved")["consumer"][0]
    assert row["ra_score"] == pytest.approx(8.3)
    # published score that does not add up -> review; unknown brand / future period -> invalid
    assert store.upsert("consumer", consumer(brand="Toyota", ra_score=9.5), "feed", TODAY)["status"] == "needs_review"
    assert store.upsert("consumer", consumer(brand="Marca Inexistente"), "feed", TODAY)["status"] == "invalid"
    assert store.upsert("consumer", consumer(period_end=(TODAY + timedelta(days=60)).isoformat()), "feed", TODAY)["status"] == "invalid"
    # anything found by web search waits for a person
    assert store.upsert("consumer", consumer(brand="Fiat"), "search", TODAY)["status"] == "needs_review"


def test_expert_matching_by_version_and_model():
    row, _ = store.validate_expert(expert(model="Tracker", brand="Chevrolet", version="Premier"), TODAY)
    assert json.loads(row["model_ids"]) == ["gm-tracker-premier"] and row["version_match"] == 1
    row, _ = store.validate_expert(expert(model="HB20", version=None), TODAY)
    ids = json.loads(row["model_ids"])
    assert ids and all(i.startswith("hy-hb20-") for i in ids) and "hy-hb20s-comfortplus" not in ids and row["version_match"] == 0
    # versions match on whole words: 'AT' is the gearbox of the Platinum, not the 'at' inside 'Platinum'
    assert store.match_catalog("Hyundai", "HB20", "AT") == (["hy-hb20-limited-tgdi", "hy-hb20-platinum"], 1)
    assert store.match_catalog("Hyundai", "Creta", "Limited") == (["hy-creta-limited"], 1)
    assert store.match_catalog("Hyundai", "Creta", "Ultimate")[1] == 0  # unknown version: whole model
    assert store.validate_expert(expert(score_raw=None, position=None), TODAY)[0] is None  # no score, no place
    assert store.validate_expert(expert(score_raw=11), TODAY)[0] is None
    assert store.validate_expert(expert(url="https://outro-site.com/x"), TODAY)[1]  # off-domain link -> review


def test_expert_score_rules():
    assert ranking.expert_score_0_10({"score_raw": 4, "score_scale": 5}) == 8
    assert ranking.expert_score_0_10({"score_raw": None, "position": 1, "n_compared": 3}) == 8.5
    assert ranking.expert_score_0_10({"score_raw": None, "position": 3, "n_compared": 3}) == 6  # a ranking is not a grade: 1st of n = 8,5
    for kw in [dict(model="Creta", version="Platinum", score_raw=9.5, published_on=ago(60)),
               dict(model="Creta", source="autoesporte", url="https://autoesporte.globo.com/x", score_raw=8.5, published_on=ago(120)),
               dict(model="Creta", score_raw=3, published_on=ago(5 * 365)),  # older than 48 months: ignored
               dict(brand="Chevrolet", model="Tracker", score_raw=6, published_on=ago(90))]:
        assert store.upsert("expert", expert(**kw), "feed", TODAY)["status"] == "approved"
    idx = ranking.build(TODAY)["cars"]
    plat, comf = idx["hy-creta-platinum"]["especialistas"], idx["hy-creta-comfort"]["especialistas"]
    assert plat["avaliacoes"] == 2 and comf["avaliacoes"] == 2  # a version test also counts, with less weight, for the other versions
    assert plat["nota"] > comf["nota"]
    # shrinkage: one review moves the score toward its value but stays between it and the rivals' average
    assert 6 < idx["gm-tracker-lt"]["especialistas"]["nota_ajustada"] < comf["nota"]
    assert idx["gm-tracker-lt"]["consumidores"] is None


def test_outlet_weight_is_capped():
    for m in range(1, 9):  # one outlet publishes eight 6/10 reviews of the same car
        store.upsert("expert", expert(score_raw=6, published_on=ago(30 * m + 15), review_type="primeiras_impressoes" if m % 2 else "avaliacao"),
                     "feed", TODAY)
    store.upsert("expert", expert(source="autoesporte", url="https://autoesporte.globo.com/x", score_raw=10), "feed", TODAY)
    e = ranking.build(TODAY)["cars"]["hy-creta-comfort"]["especialistas"]
    assert e["nota"] > 7.1  # capped: (1.5 x 6 + 0.67 x 10) / 2.17 = 7.2; uncapped the eight reviews would pull it to ~6.6


def test_consumer_shrinkage_and_combined_ranking():
    store.upsert("consumer", consumer(brand="Hyundai", consumer_score=8.5, solved_pct=92, would_return_pct=85, evaluated=2000), "feed", TODAY)
    store.upsert("consumer", consumer(brand="Chevrolet", consumer_score=5, solved_pct=60, would_return_pct=45, evaluated=2000), "feed", TODAY)
    store.upsert("consumer", consumer(brand="BYD", consumer_score=9.5, solved_pct=99, would_return_pct=95, evaluated=12), "feed", TODAY)
    store.upsert("consumer", consumer(brand="Fiat", evaluated=5), "feed", TODAY)  # below 10 evaluations: no reputation
    store.upsert("consumer", consumer(brand="Toyota", period_end=ago(500)), "feed", TODAY)  # stale
    b = ranking.build(TODAY)["brands"]
    assert set(b) == {"Hyundai", "Chevrolet", "BYD"}
    assert b["Chevrolet"]["reputacao"] == "Regular" and b["Hyundai"]["reputacao"] == "Ótimo"
    assert b["BYD"]["nota_ajustada"] < b["BYD"]["nota"]  # 12 evaluations: pulled to the middle
    store.upsert("expert", expert(model="Creta", score_raw=8), "feed", TODAY)
    out = ranking.ranking(body="suv", today=TODAY)
    creta = next(r for r in out["ranking"] if r["car_id"] == "hy-creta-comfort")
    tracker = next(r for r in out["ranking"] if r["car_id"] == "gm-tracker-lt")
    assert creta["reputacao"] > tracker["reputacao"] and creta["posicao"] < tracker["posicao"]
    assert creta["especialistas"] and creta["consumidores"] and tracker["especialistas"] is None
    assert "Reclame Aqui da marca" in creta["resumo"] and "Quatro Rodas" in creta["resumo"]
    assert out["sem_avaliacao"] > 0


def _state(**pr):
    from app.main import DEFAULT_STATE
    st = copy.deepcopy(DEFAULT_STATE)
    st["p"]["pr"].update(pr)
    st["c"].update({"gas": 6.25, "eta": 4.19, "die": 6.05, "kwh": .95, "kwh_pub": 2})
    st["f"].update({"taxa": 1.9, "cdi": 13.5})
    return st


def test_recommendation_uses_reviews_only_when_they_exist():
    st = _state()
    before = {r["id"]: r for r in pricing.recommend(st)}
    assert all(r["reputation"] is None for r in before.values())
    rev = [a for a in before["gm-tracker-lt"]["explain"]["attributes"] if a["nome"].startswith("Avaliações")]
    assert len(rev) == 1 and rev[0]["nivel"] == "sem dados"  # the buyer's weight is shown as unused, not silently dropped
    store.upsert("consumer", consumer(brand="Chevrolet", consumer_score=3, solved_pct=40, would_return_pct=30, evaluated=3000), "feed")
    store.upsert("expert", expert(brand="Chevrolet", model="Tracker", score_raw=4), "feed")
    after = {r["id"]: r for r in pricing.recommend(st)}
    t = after["gm-tracker-lt"]
    assert t["score"] < before["gm-tracker-lt"]["score"]
    assert t["reputation"]["score"] < 50
    assert any("Pós-venda da Chevrolet mal avaliado" in w for w in t["warn"])
    attr = next(a for a in t["explain"]["attributes"] if a["nome"].startswith("Avaliações"))
    assert attr["nivel"] == "fraco" and "Reclame Aqui" in attr["detalhe"]
    assert after["hy-creta-comfort"]["score"] == before["hy-creta-comfort"]["score"]  # no reviews: unchanged
    # a buyer who gives reviews weight 0 is not affected
    st0 = _state(avaliacoes=0)
    zero = {r["id"]: r["score"] for r in pricing.recommend(st0)}
    assert zero["gm-tracker-lt"] == before["gm-tracker-lt"]["score"]
    # explanation arithmetic still holds
    e = t["explain"]
    assert e["priority_score"] + sum(a["pontos"] for a in e["adjustments"]) == t["score"]


def test_old_sessions_without_the_new_priority_still_work():
    st = _state()
    del st["p"]["pr"]["avaliacoes"]
    store.upsert("expert", expert(brand="Chevrolet", model="Tracker", score_raw=4), "feed")
    assert pricing.recommend(st)


def test_api_and_admin(monkeypatch):
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main, "ADMIN_TOKEN", "t")
    c = TestClient(main.app)
    tpl = open(os.path.join(os.path.dirname(__file__), "..", "data", "feed_templates", "expert_reviews.csv"), encoding="utf-8").read()
    tpl = re.sub(r"20\d\d-\d\d-\d\d", ago(60), tpl)
    assert c.post("/api/admin/reviews/ingest/expert", files={"file": ("e.csv", tpl)}, headers={"x-admin-token": "nope"}).status_code == 403
    r = c.post("/api/admin/reviews/ingest/expert", files={"file": ("e.csv", tpl)}, headers={"x-admin-token": "t"}).json()
    assert r["approved"] == 2 and not r["errors"]
    rk = c.get("/api/reviews/ranking?body=suv").json()
    assert rk["ranking"][0]["car_id"].startswith("gm-tracker")  # a test of the model counts for every version of it
    assert rk["ranking"][0]["especialistas"]["itens"][0]["sintetico"] is True
    assert c.get("/api/reviews/gm-tracker-premier").json()["reputation"]["especialistas"]["avaliacoes"] == 1
    assert c.get("/api/reviews/nao-existe").status_code == 404
    store.upsert("consumer", consumer(brand="Fiat"), "search")
    q = c.get("/api/admin/reviews", headers={"x-admin-token": "t"}).json()
    item = q["consumer"][0]
    assert c.post(f"/api/admin/reviews/consumer/{item['id']}/review", json={"decision": "approved"}, headers={"x-admin-token": "t"}).status_code == 200
    assert "Fiat" in ranking.build()["brands"]


def test_agent_tool():
    from app import agent
    store.upsert("expert", expert(model="Creta", score_raw=9), "feed")
    store.upsert("consumer", consumer(), "feed")
    st = agent._default_state()
    out = json.loads(agent.run_tool(st, "ranking_avaliacoes", {"car_ids": ["hy-creta-comfort", "gm-tracker-lt"]})[0])
    assert [r["car_id"] for r in out["ranking"]] == ["hy-creta-comfort"]
    assert out["sem_avaliacao_ids"] == ["Chevrolet Tracker LT 1.0 Turbo"]
    recs = json.loads(agent.run_tool(st, "recomendar_carros", {"quantidade": 10})[0])["recomendacoes"]
    assert all("avaliacoes" in r for r in recs)
    assert any(t["name"] == "ranking_avaliacoes" for t in agent.TOOLS)


def test_collector_sends_everything_to_review():
    import httpx2
    import anthropic
    sent, queue = [], ["Achados: Hyundai no Reclame Aqui...", {"found": True, "company": "Hyundai Motor Brasil", "period_start": ago(214),
                                                                   "period_end": ago(30), "ra_score": 7.8, "consumer_score": 7.5,
                                                                   "answered_pct": 100, "solved_pct": 85, "would_return_pct": 75, "complaints": 2000,
                                                                   "evaluated": 1000, "avg_response": "2 dias", "source_url": RA, "evidence": "x"}]

    def handler(request):
        body = json.loads(request.content)
        sent.append(body)
        p = queue.pop(0)
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": body["model"],
                                          "content": [{"type": "text", "text": p if isinstance(p, str) else json.dumps(p)}],
                                          "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
    client = anthropic.Anthropic(api_key="x", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    res = collect.collect_consumer("Hyundai", client=client)
    assert res["status"] == "needs_review"
    assert sent[0]["tools"][0]["allowed_domains"] == ["reclameaqui.com.br"]
    assert sent[1]["output_config"]["format"]["type"] == "json_schema"
    assert ranking.build()["brands"] == {}  # not shown to buyers until approved


def test_autoentusiastas_is_an_expert_source_with_its_domain():
    src = store.SOURCES["autoentusiastas"]
    assert src["kind"] == "expert" and src["domains"] == ["autoentusiastas.com.br"]
    from app.reviews import collect
    assert "autoentusiastas" in collect.EXPERT["properties"]["reviews"]["items"]["properties"]["source"]["enum"]


def test_search_results_are_approved_on_their_own_only_with_a_cited_link():
    url = "https://autoesporte.globo.com/testes/2026/hyundai-creta.ghtml"
    r = expert(source="autoesporte", url=url, published_on=ago(60), synthetic=0)
    assert store.upsert("expert", r, "search", TODAY)["status"] == "needs_review"             # no citation
    assert store.upsert("expert", r, "search", TODAY, cited={url.replace("https://", "https://www.") + "/"})["status"] == "approved"
    old = expert(source="autoesporte", url=url, published_on=ago(5 * 365), synthetic=0)
    assert store.upsert("expert", old, "search", TODAY, cited={url})["status"] == "needs_review"  # older than 4 years
    other = expert(source="autoesporte", url="https://blog.exemplo.com/creta", published_on=ago(90), synthetic=0, version="Platinum")
    assert store.upsert("expert", other, "search", TODAY, cited={"https://blog.exemplo.com/creta"})["status"] == "needs_review"


def test_auto_approve_pending_clears_only_clean_search_results():
    good = expert(source="quatrorodas", url="https://quatrorodas.abril.com.br/testes/creta/", published_on=ago(100), synthetic=0)
    store.upsert("expert", good, "search", TODAY)
    bad = expert(source="quatrorodas", url="https://exemplo.com/creta", published_on=ago(120), synthetic=0, version="Limited")
    store.upsert("expert", bad, "search", TODAY)
    out = store.auto_approve_pending(TODAY)
    assert out["expert"] >= 1 and out["ficaram_na_fila"] >= 1
    q = store.queue()["expert"]
    assert any(r["url"] == "https://exemplo.com/creta" for r in q) and not any(r["url"].startswith("https://quatrorodas") for r in q)
