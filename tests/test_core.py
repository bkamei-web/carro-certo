import os
import tempfile

os.environ["CARROCERTO_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from app import pricing  # noqa: E402
from app.main import app  # noqa: E402
from app.valuation import engine, synthetic  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


# ---------- credit math ----------
def test_pmt_matches_price_table():
    # R$ 100.000, 1,89% a.m., 48x -> R$ 3.187,64 (Price)
    assert pricing.pmt(0.0189, 48, 100_000) == pytest.approx(3187.64, abs=0.5)


def test_iof_within_legal_bounds():
    r = pricing.iof_ratio(0.0189, 48)
    assert 0.0038 < r < 0.0038 + 0.000082 * 365  # fixed + daily capped at 365 days


def test_cet_above_nominal_rate_when_fees_financed():
    l = pricing.loan(100_000, 0.0189, 48, 1200)
    nominal = (1.0189) ** 12 - 1
    assert l["cet"] > nominal


# ---------- valuation ----------
def test_engine_recovers_synthetic_channel_ratios(client):
    r = engine.channel_ratios("hy-hb20")
    for ch in ("private_sale", "dealer_tradein", "instant_buyer"):
        assert r[ch]["ratio"] == pytest.approx(synthetic.TRUTH[ch], abs=0.025), ch


def test_engine_recovers_trend_direction(client):
    assert engine.get_fit("tyt-hilux").monthly_trend < 0  # synthetic market falls 1.2%/month


def test_valuation_ordering_and_no_fipe(client):
    a = client.post("/api/used/valuation", json={"family_id": "gm-onix", "model_year": 2021, "km": 60000, "uf": "SP"}).json()
    ch = a["channels"]
    assert ch["private_sale"]["value"] > ch["dealer_tradein"]["value"] > ch["instant_buyer"]["value"]
    assert not any("fipe" in k for k in a)                 # FIPE is not part of the valuation at all


def test_valuation_median_mode_shows_fipe_reference_without_using_it(client, monkeypatch):
    """Sibling of the test above, in median mode: the endpoint shows the FIPE reference for
    comparison, but the valuation is identical with or without it — FIPE never enters the calculation."""
    from app import config, db
    from app.valuation import fipe_ref, ingest
    monkeypatch.setattr(config, "VALUATION_MODE", "median")
    with db.session() as con:
        day = con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0]
    rows = [{"source": "webmotors", "external_id": f"WM-ONIX-{i}", "brand": "Chevrolet", "model": "Onix",
             "version": "LT 1.0", "model_year": 2021, "km": 55000 + 2000 * i, "uf": "SP",
             "seller_type": "dealer", "asking_price": 62000 + 1000 * i, "listed_on": day}
            for i in range(5)]
    assert ingest.ingest_listings(rows, replace_synthetic=False)["inserted"] == 5
    payload = {"family_id": "gm-onix", "model_year": 2021, "km": 60000, "uf": "SP"}
    monkeypatch.setattr(fipe_ref, "get_reference",
                        lambda b, m, y: {"value": 99999, "month": "novembro de 2026",
                                         "code_fipe": "004278-0", "label": "FIPE (média nacional)"})
    a = client.post("/api/used/valuation", json=payload)
    assert a.status_code == 200
    body = a.json()
    assert body["valuation_source"] == "anuncios_reais"
    assert body["fipe_reference"]["value"] == 99999
    monkeypatch.setattr(fipe_ref, "get_reference", lambda b, m, y: None)
    again = client.post("/api/used/valuation", json=payload).json()
    assert again["market_value"] == body["market_value"] and again["ads_median"] == body["ads_median"]
    assert again["fipe_reference"] is None


def test_more_km_and_worse_history_lower_value(client):
    base = dict(family_id="byd-dolphin", model_year=2024, uf="SP")
    lo_km = engine.value_used(km=20000, **base)["market_value"]
    hi_km = engine.value_used(km=90000, **base)["market_value"]
    auction = engine.value_used(km=20000, history="leilao", **base)["market_value"]
    assert lo_km > hi_km and lo_km > auction


def test_user_reported_deals_feed_the_model(client):
    before = engine.channel_ratios("jac-ejs1")["dealer_tradein"]["n_family"]
    r = client.post("/api/deals/report", json={"channel": "dealer_tradein", "family_id": "jac-ejs1", "model_year": 2023,
                                              "km": 30000, "uf": "SP", "price": 60000})
    assert r.json()["inserted"] == 1
    assert engine.channel_ratios("jac-ejs1")["dealer_tradein"]["n_family"] == before + 1


def test_alias_resolution_prefers_longest_match(client):
    from app import db
    from app.valuation.ingest import FamilyResolver
    with db.session() as con:
        res = FamilyResolver(con)
    assert res.resolve("Chevrolet", "Onix Plus Premier 1.0T") == "gm-onixplus"
    assert res.resolve("CHEVROLET", "ONIX LT 1.0") == "gm-onix"
    assert res.resolve("GWM", "Haval H6 PHEV") == "gwm-h6"


# ---------- API ----------
def test_catalog_includes_chinese_brands(client):
    j = client.get("/api/catalog", params={"origin": "cn"}).json()
    brands = {c["brand"] for c in j["items"]}
    # Round 42: Zeekr is gone from the expected set — the brand ended sales
    # in Brazil in Dec/2026 and its only catalog version (zeekr-x) was
    # marked 'discontinued' (audit 2026-12-23).
    assert {"BYD", "GWM", "Caoa Chery", "Geely", "Leapmotor", "GAC", "Omoda", "Jaecoo"} <= brands


def test_simulate_default_and_electrified(client):
    j = client.post("/api/simulate", json={}).json()
    assert j["car"]["id"] and j["used"]["market_value"] > 0 and j["costs"]["monthly"]["total"] > 0
    j = client.post("/api/simulate", json={"p": {"comb": "eletrificado", "recarga": True, "orc": 220000, "corp": []}}).json()
    assert j["recs"][0]["fuel_label"] in ("Híbrido", "Híbrido flex", "Híbrido plug-in", "Elétrico")


def test_simulate_rejects_stale_tradein_instead_of_500(client):
    """Audit #5: a saved session pointing at a removed family, a non-numeric
    year, or an unknown history value is bad input (422), not a 500."""
    base = {"u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 65000,
                  "estado": "bom", "hist": "nenhum", "saldo": 0, "oferta": 0}}
    assert client.post("/api/simulate", json={"u": {**base["u"], "family_id": "nao-existe"}}).status_code == 422
    assert client.post("/api/simulate", json={"u": {**base["u"], "ano": "abc"}}).status_code == 422
    assert client.post("/api/simulate", json={"u": {**base["u"], "km": None}}).status_code == 422
    assert client.post("/api/simulate", json={"u": {**base["u"], "saldo": "abc"}}).status_code == 422
    assert client.post("/api/simulate", json={"u": {**base["u"], "hist": "alienigena"}}).status_code == 422
    # a stale saved channel falls back to the recommended one instead of 500ing
    j = client.post("/api/simulate", json={"u": {**base["u"], "canal": "nunca-existe"}})
    assert j.status_code == 200 and j.json()["used"]["chosen"] in ("private_sale", "dealer_tradein")


def test_background_jobs_reject_concurrent_runs(client, monkeypatch):
    """Audit #2: the same job twice at once is a 409; a different job is
    not blocked by the first one's lock."""
    import threading
    import time
    import app.main
    from app.dealer_ads import collect as dealer_collect
    from app.valuation import collect as listings_collect
    monkeypatch.setattr(app.main, "ADMIN_TOKEN", "test-token")
    started = threading.Event()

    def slow_collect(families=None, dry_run=False, client=None, condition=None,
                     year_min=None, year_max=None):
        started.set()
        time.sleep(1.5)

    monkeypatch.setattr(listings_collect, "collect_once", slow_collect)
    monkeypatch.setattr(dealer_collect, "collect_once", lambda *a, **k: None)
    h = {"x-admin-token": "test-token"}
    assert client.post("/api/admin/listings/collect", headers=h).status_code == 200
    assert started.wait(timeout=5)
    assert client.post("/api/admin/listings/collect", headers=h).status_code == 409
    assert client.post("/api/admin/dealer-ads/collect", headers=h).status_code == 200
    time.sleep(2)  # let the slow fake finish so its lock is free for later tests
    assert client.post("/api/admin/listings/collect", headers=h).status_code == 200
    time.sleep(2)


def test_admin_ingest_requires_token(client, monkeypatch):
    import app.main
    monkeypatch.setattr(app.main, "ADMIN_TOKEN", "test-token")
    csv = "source,external_id,brand,model,version,model_year,km,uf,seller_type,asking_price,listed_on,delisted_on\n" \
          "feedX,1,Toyota,Corolla XEi 2.0,XEi,2021,50000,SP,private,118000,2026-11-10,\n"
    r = client.post("/api/admin/ingest/listings", files={"file": ("l.csv", csv)})
    assert r.status_code == 403
    r = client.post("/api/admin/ingest/listings", files={"file": ("l.csv", csv)}, headers={"x-admin-token": "test-token"})
    assert r.json()["inserted"] == 1


# ---------- score explanation ----------
def test_score_explanation_adds_up_and_flags_every_cut(client):
    import copy
    from app.main import DEFAULT_STATE
    st = copy.deepcopy(DEFAULT_STATE)  # budget 150k, wants SUV compacto/hatch, automatic
    recs = {r["id"]: r for r in pricing.recommend(st)}
    for r in recs.values():
        e = r["explain"]
        assert e["priority_score"] + sum(a["pontos"] for a in e["adjustments"]) == r["score"], r["id"]
        assert r["fit_label"] and e["summary"].startswith(f"Nota {r['score']}")
    song = recs["byd-songpro-gs"]  # > 15% over budget and a SUV médio: both used to be silent
    assert any("a mais que o seu limite" in w for w in song["warn"])
    assert any("fora dos tipos que você pediu" in w for w in song["warn"])
    assert "passar do orçamento" in song["explain"]["summary"] and song["fit_label"] == "Pouco indicado para você"
    onix = recs["gm-onix-lt"]
    assert any("Câmbio manual" in a["motivo"] and a["pontos"] < 0 for a in onix["explain"]["adjustments"])


def test_agent_explicar_nota_tool(client):
    import json as _j
    from app.agent import run_tool, _default_state
    out, err = run_tool(_default_state(), "explicar_nota", {"car_id": "byd-songpro-gs"})
    j = _j.loads(out)
    assert not err and j["faixa"] and j["ajustes"] and j["como_vai_no_que_importa"][0]["nivel"] in ("ótimo", "bom", "médio", "fraco")
    out, _ = run_tool(_default_state(), "explicar_nota", {"car_id": "nope"})
    assert "não existe" in out


def test_levels_compare_with_same_type_rivals(client):
    import copy
    from app.main import DEFAULT_STATE
    recs = {r["id"]: r for r in pricing.recommend(copy.deepcopy(DEFAULT_STATE))}
    tera = {a["nome"]: a for a in recs["vw-tera-high"]["explain"]["attributes"]}
    # cost is compared with every body type the buyer marked (hatches and compact SUVs in the default profile)
    assert tera["Custo mensal"]["comparado_com"] == "hatches e SUVs compactos" and "dos SUVs compactos" in tera["Custo mensal"]["detalhe"]
    assert tera["Segurança"]["comparado_com"] == "escala absoluta"
    hilux = {a["nome"]: a for a in recs["tyt-hilux-sr"]["explain"]["attributes"]}
    assert "típico das picapes médias" in hilux["Revenda"]["detalhe"] and hilux["Revenda"]["nivel"] == "ótimo"


def test_persistent_secret_is_generated_once(tmp_path, monkeypatch):
    from app import config
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "carrocerto.db")
    monkeypatch.delenv("CARROCERTO_TEST_SECRET", raising=False)
    a = config.persistent_secret("CARROCERTO_TEST_SECRET", lambda: "gerado-1")
    b = config.persistent_secret("CARROCERTO_TEST_SECRET", lambda: "gerado-2")
    assert a == b == "gerado-1" and oct((tmp_path / "secrets.json").stat().st_mode)[-3:] == "600"
    monkeypatch.setenv("CARROCERTO_TEST_SECRET", "do-ambiente")
    assert config.persistent_secret("CARROCERTO_TEST_SECRET", lambda: "x") == "do-ambiente"


def test_every_third_party_import_is_in_requirements():
    """The server installs only requirements.txt: a library used by app/ but missing there breaks only in production."""
    import ast
    import pathlib
    import sys
    root = pathlib.Path(__file__).resolve().parent.parent
    reqs = {l.split("==")[0].split("[")[0].strip().lower().replace("-", "_") for l in (root / "requirements.txt").read_text().splitlines() if l.strip()}
    module_to_pkg = {"anthropic": "anthropic", "fastapi": "fastapi", "pydantic": "pydantic", "numpy": "numpy", "httpx": "httpx",
                     "playwright": "playwright", "cryptography": "cryptography", "pdfplumber": "pdfplumber", "uvicorn": "uvicorn",
                     "multipart": "python_multipart", "starlette": "fastapi"}
    missing = set()
    for f in (root / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(f.read_text())):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module else []
            for n in names:
                top = n.split(".")[0]
                if top in sys.stdlib_module_names or top == "app":
                    continue
                pkg = module_to_pkg.get(top, top)
                if pkg.lower() not in reqs:
                    missing.add(f"{top} ({f.relative_to(root)})")
    assert not missing, f"bibliotecas usadas em app/ e ausentes do requirements.txt: {sorted(missing)}"


def test_every_claude_schema_stays_within_the_api_union_limit():
    # The API refuses output schemas with more than 16 nullable/union parameters (specs failed in production with 87).
    import importlib

    def unions(x):
        if isinstance(x, dict):
            return ("anyOf" in x or "oneOf" in x or isinstance(x.get("type"), list)) + sum(unions(v) for v in x.values())
        return sum(unions(v) for v in x) if isinstance(x, list) else 0
    for name in ("app.specs.extract", "app.offers.extract", "app.reviews.collect"):
        mod = importlib.import_module(name)
        for k, v in vars(mod).items():
            if isinstance(v, dict) and v.get("type") == "object":
                assert unions(v) <= 16, f"{name}.{k} has {unions(v)} union types"



def test_partner_feed_replaces_simulated_rows_of_the_families_it_covers(client):
    from app import db
    from app.valuation import ingest
    with db.session() as con:
        fam = con.execute("SELECT family_id, brand, model FROM used_families LIMIT 1").fetchone()
        before = con.execute("SELECT COUNT(*) FROM listings WHERE synthetic=1 AND family_id=?", (fam["family_id"],)).fetchone()[0]
        others = con.execute("SELECT COUNT(*) FROM listings WHERE synthetic=1 AND family_id<>?", (fam["family_id"],)).fetchone()[0]
    row = {"source": "parceiro_x", "external_id": "T1", "family_id": fam["family_id"], "version": "", "model_year": 2022,
           "km": 40000, "uf": "SP", "seller_type": "dealer", "asking_price": 80000, "listed_on": "2026-11-01"}
    res = ingest.ingest_listings([row], replace_synthetic=True)
    assert res["inserted"] == 1 and res["simulated_removed"] == before and res["families"] == 1
    cov = ingest.market_coverage()
    assert cov["listings"]["reais"] >= 1 and any(f["source"] == "parceiro_x" for f in cov["listings"]["fontes"])
    with db.session() as con:
        assert con.execute("SELECT COUNT(*) FROM listings WHERE synthetic=1 AND family_id<>?", (fam["family_id"],)).fetchone()[0] == others
    r = client.get("/api/admin/market", headers={"x-admin-token": "wrong"})
    assert r.status_code in (403, 503)


def test_monthly_cost_counts_in_score_and_cheaper_alike():
    import copy
    from app import pricing
    from app.main import DEFAULT_STATE, _merge, simulate
    st = _merge(copy.deepcopy(DEFAULT_STATE), {"p": {"orc": 300000, "parcMax": 5000, "renda": 25000, "corp": ["suvm"]}})
    recs = {r["id"]: r for r in pricing.recommend(st)}
    h6, c10 = recs["gwm-h6-phev19"], recs["leap-c10-reev"]
    assert c10["own_month"] < h6["own_month"] - 300
    # same priorities, same type: the far cheaper car is no longer ranked below on cost
    econ = lambda r: next(a for a in r["explain"]["attributes"] if a["nome"] == "Custo mensal")
    # (measured resale studies made the H6 cheaper to own, so both can land on the same level)
    assert ["fraco", "médio", "bom", "ótimo"].index(econ(c10)["nivel"]) >= ["fraco", "médio", "bom", "ótimo"].index(econ(h6)["nivel"])
    assert "conta pela metade" in next(a for a in c10["explain"]["attributes"] if a["nome"] == "Revenda")["detalhe"]
    r = simulate({"car": "gwm-h6-phev19", "p": {"orc": 300000, "parcMax": 5000, "renda": 25000, "corp": ["suvm"]}})
    alt = r["alternativa"]
    assert alt and 1 <= len(alt["opcoes"]) <= 2
    for o in alt["opcoes"]:
        assert o["economia_mes"] >= 300 and not o["nome"].startswith("GWM Haval H6")


def test_dealer_network_by_brand_and_state():
    from app import extras
    n = extras.network("BYD", "PE", "caruaru")
    assert n["pontos"] and n["uf"]["pontos"] >= 1 and n["uf"]["na_cidade"] is True
    # Rodada 40: a travessia completa do localizador achou a BYD Sorriso;
    # o caso "sem loja na cidade" passa a ser Tangará da Serra (sem BYD).
    assert extras.network("BYD", "MT", "Sorriso")["uf"]["na_cidade"] is True
    assert extras.network("BYD", "MT", "Tangará da Serra")["uf"]["na_cidade"] is False
    assert extras.network("Chevrolet")["nivel"] == "ampla" and extras.network("Fiat")["pontos"] is None


def test_offer_used_when_no_ads(monkeypatch):
    """Not enough ads: a typed dealer offer becomes the trade-in, no other channel is invented."""
    from app.valuation import median
    from app import db
    with db.session() as con:
        fam = con.execute("SELECT family_id FROM used_families LIMIT 1").fetchone()[0]
    out = median.value_used_median(fam, 1990, 150000, "SP", dealer_offer=30000, outstanding_loan=5000, min_ads=5)
    assert out["valuation_source"] == "oferta_informada"
    assert out["channels"]["dealer_tradein"]["net"] == 25000 and out["channels"]["private_sale"]["na"]
    import pytest
    with pytest.raises(LookupError):
        median.value_used_median(fam, 1990, 150000, "SP", min_ads=5)


def test_round13_fixes():
    """Rodada 13: histórico vazio não trava, tabela de prazos usa a taxa do plano, só etanol não é flex,
    e a comparação de equipamentos não diz que a versão tem e não tem o mesmo item."""
    from app.main import simulate
    from app import extras
    r = simulate({"car": "gm-onix-base", "p": {"comb": "flex"},
                  "u": {"tem": True, "family_id": "hy-hb20", "ano": 2021, "km": 60000, "estado": "bom", "hist": ""}})
    ch = next(o for o in r["finance"]["options"] if o["id"] == r["finance"]["chosen"])
    if ch.get("n"):
        row = next(o for o in r["prazos"]["opcoes"] if o["prazo"] == ch["n"])
        assert abs(row["parcela"] - ch["parc"]) < 1
    eco = next((x for x in r["recs"] if "só etanol" in x["version"].lower()), None)
    if eco:
        assert any("só aceita etanol" in a["motivo"] for a in eco["explain"]["adjustments"])
    a, b = {"aeb": None, "acc": None, "ponto_cego": None, "sem_fio": None, "airbags": 6, "ar": "manual", "rodas": "", "outros": ["câmera de ré"]}, \
           {"aeb": None, "acc": None, "ponto_cego": None, "sem_fio": None, "airbags": 6, "ar": "manual", "rodas": "", "outros": ["câmera de ré", "teto solar"]}
    assert extras.equipment_diff(a, b) == ["teto solar"] and extras.equipment_diff(b, a) == []
