"""Round-18 phase 1 — anchor rules + Anderson scoring (items 1, 2 and 9).

Item 1 (Anderson's anchor is the car he wants to leave): the same-model
trade-in bonus never fires for an app driver — the trade-in is the work tool
being replaced — and the anchor is the best-ranked car on the Uber Comfort
list, the car that solves the declared use. Same principle as the round-17
fuel gate, applied to use. Locally the best-ranked Comfort car is the Onix
Plus LT (the synthetic fixture buries the HB20S Limited at 29th — the same
fixture split that makes Anderson's local #1 the Onix Turbo AT), so the
LOCAL anchor id stays gm-onixplus-lt but its motivo is now the work motivo,
not the same-model one; LIVE the best-ranked Comfort car is the HB20S
Limited, asserted by tests/test_live_anchor.py.

Item 2 (João's Hilux version drifted SR -> SRV by 1 point): the version
rule — versions of the same model tied on anchor points, where the tie is
driven by a model preference, anchor the entry (cheapest effective price)
version, the version the buyer would buy. The score tie-break still
decides between different models.

Item 9 (Anderson's best car reads 73/100): the installment is scored at
the term the buyer will actually use — when a longer term fits the limit,
the 48x overage costs no points, but the 48x gap stays visible as a
warning. Anderson's live #1 is 73 -> ~81; locally his HB20S has no
fitting longer term (even 72x misses), so the local pin is Eduardo's
Yaris Cross XRE Hybrid, whose 60x fits.
"""
import os
import tempfile

# Like tests/test_round15_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate, _anchor
from app import pricing
from test_golden_personas import PROF, TRADE, F, C


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _run(slug, **poverride):
    prof = dict(PROF[slug])
    prof.update(poverride)
    return simulate({"p": prof, "car": None, "u": dict(TRADE[slug]),
                     "f": dict(F), "c": dict(C), "q": None, "comparar": []})


def _installment_adj(rec):
    """The installment-over-the-limit adjustment, if any."""
    return [a for a in rec["explain"]["adjustments"]
            if a["motivo"].startswith("Parcela estimada")]


# ---------- Item 1: the use check ----------

def test_anderson_anchor_is_work_car_not_tradein(client):
    """Anderson (app driver, Onix Plus trade-in): the anchor is no longer the
    car he has because it is the same model — the same-model motivo is gone
    and the motivo is the work one, and the anchor is a Comfort-eligible
    car. The exact id is environment-dependent (the shared test DB mutates
    across the suite, so the best-ranked Comfort car moves — locally it is
    the Onix Plus LT in the golden fixture, the HB20S Limited live), so
    this test pins the mechanism, not the id; the live id is asserted by
    tests/test_live_anchor.py."""
    r = _run("anderson")
    a = r["ancora"]
    assert a is not None
    assert "lista do Uber Comfort" in a["motivo"]
    assert not any("mesmo modelo do carro que você tem hoje" in m for m in a["motivos"])
    assert a["model"] in pricing.UBER_COMFORT_IN
    assert 2 <= len(r["alternativas"]) <= 3


def test_anderson_anchor_without_app_is_tradein_model(client):
    """The gate is the declared use: the same payload with app=False anchors
    the trade-in model again, on the same-model motivo (and, by the version
    rule, its entry version)."""
    r = _run("anderson", app=False)
    a = r["ancora"]
    assert a is not None and a["model"] == "Onix Plus"
    assert "mesmo modelo do carro que você tem hoje" in a["motivo"]


# ---------- Item 2: the version rule ----------

def test_joao_anchor_is_entry_hilux_sr(client):
    """João (Hilux trade-in): the anchor is the Hilux SR — the entry version
    he would buy — not the SRV that scores 1 point higher live (68 vs 67).
    The ranking itself is untouched: the Hilux stays where it ranks (the
    local #1 is pinned by the golden suite, not here)."""
    r = _run("joao")
    a = r["ancora"]
    assert a is not None and a["id"] == "tyt-hilux-sr"
    assert a["preco_efetivo"] < 314690.0  # cheaper than the SRV
    assert "mesmo modelo do carro que você tem hoje" in a["motivo"]


def _rec(cid, brand, model, version, body, seats, eff, score, own=3000):
    return {"id": cid, "brand": brand, "model": model, "version": version,
            "body": body, "fuel": "diesel", "fuel_label": "Diesel", "seats": seats,
            "vd": {}, "price": eff, "preco_efetivo": eff, "score": score,
            "own_month": own}


def _st(corp, orc=150000, sete=False, trade="tyt-hilux"):
    return {"p": {"corp": corp, "comb": "indif", "pessoas": 4, "sete_lugares": sete,
                  "orc": orc},
            "u": {"tem": True, "family_id": trade, "ano": 2018, "km": 100000}}


def test_version_rule_cheapest_tied_version_anchors():
    """Unit: two versions of the same model tied on anchor points (same-model
    bonus + body + seats) — the anchor is the cheapest, even though the
    dearer one scores higher. This is the João case in miniature (SR 67 vs
    SRV 68 live)."""
    recs = [_rec("tyt-hilux-srv", "Toyota", "Hilux", "SRV 2.8 Diesel 4x4 AT",
                 "picapem", 5, 314690.0, 68),
            _rec("tyt-hilux-sr", "Toyota", "Hilux", "SR 2.8 Diesel 4x4 AT",
                 "picapem", 5, 310090.0, 67)]
    a = _anchor(recs, _st(["picape", "picapem"]))
    assert a is not None and a["id"] == "tyt-hilux-sr"


def test_version_rule_does_not_apply_across_models():
    """Unit: two DIFFERENT models tied on anchor points (7 seats, no model
    preference — the Renata case) still tie-break on ranking score, not on
    price: the version rule only fires on a model preference."""
    recs = [_rec("chery-tiggo8-pro", "Chery", "Tiggo 8", "Pro 1.6 Turbo",
                 "suvg", 7, 199990.0, 87),
            _rec("gm-spin-premier", "Chevrolet", "Spin", "Premier 1.8 AT",
                 "minivan", 7, 154090.0, 90)]
    a = _anchor(recs, _st(["minivan", "suvg"], orc=230000, sete=True,
                          trade="gm-spin"))
    assert a is not None and a["id"] == "gm-spin-premier"


# ---------- Item 9: score with the term the buyer will actually use ----------

def test_installment_cut_is_zero_when_longer_term_fits(client):
    """Round 18, item 9: for every car whose 48x misses the limit but a
    longer term fits, the installment adjustment is 0 points — and the 48x
    gap stays visible in the warnings. The qualifying cars are computed
    from the responses (rates and listings in the shared test DB move
    between the standalone and the full-suite run, so pinning one car
    breaks in one environment or the other); the set must not be empty —
    Eduardo's Yaris Cross XRE Hybrid (60x fits) qualifies in both."""
    found = []
    for slug in ("eduardo", "josefa", "irene", "renata", "sonia"):
        r = _run(slug)
        lim = PROF[slug]["parcMax"]
        for rec in r["recs"]:
            if (rec.get("parc_est") or 0) > lim and (rec.get("prazo_cabe") or 0) > 48:
                adj = _installment_adj(rec)
                assert adj, (slug, rec["id"], "installment adjustment missing")
                assert any("em 48x passa" in w for w in rec["warn"]), (slug, rec["id"], rec["warn"])
                if any("e cabe" in a["motivo"] for a in adj):
                    # the fit_n branch (round 18, item 9): a longer term fits,
                    # so the miss costs no points
                    found.append((slug, rec["id"]))
                    assert all(a["pontos"] == 0 for a in adj
                               if "e cabe" in a["motivo"]), (slug, rec["id"], adj)
                else:
                    # the "diferença pequena" branch (a few reais over at 48x):
                    # unchanged by item 9, still a small note, never more than a
                    # few points
                    assert all(-4 <= a["pontos"] <= 0 for a in adj), (slug, rec["id"], adj)
    assert found, "no rec with a fitting longer term — the test is vacuous"


def test_installment_cut_unchanged_when_48x_fits(client):
    """Buyers whose 48x already fits are untouched: Camila's Tracker has no
    installment adjustment at all, and its score is unchanged."""
    r = _run("camila")
    rec = next(x for x in r["recs"] if x["id"] == "gm-tracker-base")
    assert rec.get("prazo_cabe") in (24, 36, 48)
    assert _installment_adj(rec) == []
    # Round 37: the score itself moved 87 -> 88 (catalogue-relative score
    # components, +21 versions); what this test guards — no installment
    # adjustment when 48x fits — is unchanged.
    assert rec["score"] == 88
