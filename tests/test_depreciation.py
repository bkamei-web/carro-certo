import pytest
from fastapi.testclient import TestClient
from app import pricing
from app.main import app
from app.valuation import depreciation, ingest


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_implied_rate_matches_the_cost_curve():
    for d, age in ((.15, 2.5), (.2, 1.0), (.1, .8), (.08, 4)):
        v = 1 - 1.4 * d * age if age <= 1 else (1 - 1.4 * d) * (1 - d) ** (age - 1)
        assert depreciation.implied_rate(v, age) == pytest.approx(d, abs=1e-4)
    assert depreciation.implied_rate(0, 2) is None


def test_every_catalog_model_has_a_family(client):
    with ingest.db.session() as con:
        res = ingest.FamilyResolver(con)
        fam = res.resolve("Leapmotor", "C10 REEV Ultra")
        assert fam and fam.startswith("auto-leapmotor-c10")
        assert all(res.resolve(c["brand"], c["model"]) for c in pricing.catalog())


def test_real_listings_replace_the_estimate(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "t")
    c10 = next(c for c in pricing.catalog() if c["id"] == "leap-c10-reev")
    assert c10["dep_source"] == "estimativa"
    with ingest.db.session() as con:
        ref = con.execute("SELECT ref_new_price FROM used_families WHERE family_id LIKE 'auto-leapmotor-c10%'").fetchone()[0]
        newest = con.execute("SELECT MAX(listed_on) FROM listings").fetchone()[0]
    # 30 private listings of a 2025 C10 that kept 85% of the new price (≈ 10% a year on the app's curve)
    rows = "source,external_id,brand,model,version,model_year,km,uf,seller_type,asking_price,listed_on,delisted_on\n" + "".join(
        f"parceiro_teste,C10-{i},Leapmotor,C10,REEV,2025,{15000 + i * 300},SP,private,{round(ref * .85 / .94)},{newest},\n" for i in range(30))
    r = client.post("/api/admin/ingest/listings", headers={"x-admin-token": "t"}, files={"file": ("l.csv", rows, "text/csv")})
    assert r.status_code == 200, r.text
    c10 = next(c for c in pricing.catalog() if c["id"] == "leap-c10-reev")
    assert c10["dep_source"] == "anuncios" and c10["dep_n"] == 30 and .05 < c10["dep_rate"] < .16
    rec = next(x for x in pricing.recommend(__import__("app.main", fromlist=["DEFAULT_STATE"]).DEFAULT_STATE) if x["id"] == "leap-c10-reev")
    rev = next(a for a in rec["explain"]["attributes"] if a["nome"] == "Revenda")
    assert "medido em 30 anúncios" in rev["detalhe"]
    cov = client.get("/api/admin/market", headers={"x-admin-token": "t"}).json()
    assert any(d["modelo"] == "Leapmotor C10" for d in cov["depreciacao_medida"])
