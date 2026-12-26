"""Round 42 — catalog hygiene: discontinued models leave the new-car
catalog (Breno's decision, 2026-12-23, on the audit
`auditoria-catalogo-descontinuados-2026-12-23.md`).

Mechanism — marking, not deletion: `data/catalog_new.csv` gains a `status`
column. The 11 versions whose end of production/import/sales the audit
confirmed are 'discontinued'; the JAC E-JS1 is 'suspended' — formally on
sale, but the SHC group is in judicial recovery, the network collapsed to
1-3 stores with no 0 km stock, and Breno decided to remove it too; the
marking is reversible (flip the status back if stock/network returns).
`pricing.catalog()` — the funnel of every new-car surface (simulate,
/api/catalog, /api/catalogo, specs, the WhatsApp agent, the health count)
— filters both markings out: 208 -> 196 versions offered.

The rows STAY in the catalog_versions table: the used-car side must not
change. Used families are curated (hy-hb20s, hy-tucson, rn-oroch,
ns-frontier, gwm-ora03, jac-ejs1) or auto-generated FROM the catalog rows
(auto-renault-kwid-e-tech, auto-nissan-sentra, auto-zeekr-x) — deleting
the rows would have taken those families (and their valuations) down
with them.
"""
import pytest
from fastapi.testclient import TestClient

from app import db, pricing
from app.main import app

DISCONTINUED = {
    "rn-kwid-etech",        # Renault Kwid E-Tech — out May/2026
    "hy-tucson-gls",        # Hyundai Tucson — out May/2026
    "hy-hb20s-comfort",     # Hyundai HB20S — production ended Dec/2026
    "hy-hb20s-comfortplus",  # Hyundai HB20S Limited — idem
    "nis-sentra-advance",   # Nissan Sentra — sales ended Jul/2026
    "ns-frontier-pro4x",    # Nissan Frontier PRO-4X — out Aug/2026
    "rn-oroch-pro",         # Renault Oroch — production ended Oct/2026
    "rn-oroch-intense",     # Renault Oroch Intense — idem
    "gwm-ora03-skin",       # GWM Ora 03 — imports ended Dec/2026
    "gwm-ora03-gt",         # GWM Ora 03 GT — idem
    "zeekr-x",              # Zeekr X — brand ended sales Dec/2026
}
SUSPENDED = {"jac-ejs1"}    # JAC E-JS1 — SHC network collapsed (see docstring)
REMOVED = DISCONTINUED | SUSPENDED


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_catalog_offers_196_and_none_of_the_12():
    cat = pricing.catalog()
    assert len(cat) == 196
    ids = {c["id"] for c in cat}
    assert not (ids & REMOVED)
    for vid in REMOVED:
        assert pricing.car_by_id(vid) is None, vid


def test_marked_rows_stay_in_the_table_with_their_status():
    db.init_db()
    with db.session() as con:
        rows = {r["id"]: r["status"] for r in con.execute(
            "SELECT id, status FROM catalog_versions")}
    assert len(rows) == 208  # nothing was deleted
    for vid in DISCONTINUED:
        assert rows[vid] == "discontinued", vid
    for vid in SUSPENDED:
        assert rows[vid] == "suspended", vid
    assert sum(1 for s in rows.values() if s in ("discontinued", "suspended")) == 12


def test_api_surfaces_exclude_the_12(client):
    items = client.get("/api/catalog").json()["items"]
    assert len(items) == 196
    assert not ({c["id"] for c in items} & REMOVED)
    picker = client.get("/api/catalogo").json()
    assert not ({c["id"] for c in picker} & REMOVED)
    assert client.get("/api/health").json()["catalog_versions"] == 196
    for vid in ("rn-kwid-etech", "jac-ejs1", "hy-hb20s-comfortplus"):
        assert client.get(f"/api/specs/{vid}").status_code == 404, vid


def test_simulate_never_recommends_the_12(client):
    payloads = [
        {},
        {"p": {"comb": "eletrificado", "recarga": True, "orc": 220000, "corp": []}},
        {"p": {"corp": ["picape", "picapem"], "orc": 400000}},
        {"p": {"corp": ["sedan", "suvm"], "orc": 250000}},
    ]
    for payload in payloads:
        recs = client.post("/api/simulate", json=payload).json()["recs"]
        assert recs, payload
        assert not ({r["id"] for r in recs} & REMOVED), payload


def test_used_side_untouched_for_removed_models(client):
    """The families survive (curated + auto-generated from the kept rows)
    and a removed model's used valuation still answers — Marcos's trade-in
    is a Tucson, and a discontinued car is still a used car."""
    db.init_db()
    with db.session() as con:
        fams = {r["family_id"] for r in con.execute("SELECT family_id FROM used_families")}
    assert {"hy-hb20s", "hy-tucson", "rn-oroch", "ns-frontier", "gwm-ora03",
            "jac-ejs1", "auto-renault-kwid-e-tech", "auto-nissan-sentra",
            "auto-zeekr-x"} <= fams
    r = client.post("/api/used/valuation", json={
        "family_id": "hy-tucson", "model_year": 2020, "km": 60000, "uf": "DF"})
    assert r.status_code == 200, r.text[:200]
    assert r.json()["market_value"] > 0
