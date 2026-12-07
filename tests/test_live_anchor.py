"""LIVE anchor checks (round 18, items 1-2, plus the item-9 score) — production only.

Why this file exists: the golden suite (tests/test_golden_personas.py) runs
on the LOCAL synthetic fixture, and the fixture cannot reproduce every live
anchor. Two anchors split local/live:

* João: locally the Hilux SR and SRV tie at 65 and the SR wins on the
  lower monthly cost; live the SRV scores 1 point higher (68 vs 67), so
  before round 18 the live anchor drifted to the SRV. The version rule
  (round 18, item 2) pins the entry SR live.
* Anderson: locally the best-ranked Uber Comfort car is the Onix Plus LT
  (the fixture buries the HB20S Limited at 29th); live the best-ranked
  Comfort car is the HB20S Limited, his #1 — the round-18 anchor (item 1).
* Renata (round 18, item 8): her payload sends the chosen Spin Premier in
  the "car" field; locally that car is also her #1, but live the Tiggo 8
  Pro leads the ranking — only live can prove the Spin anchors while the
  Tiggo stays #1 as the alternative.

Run explicitly (never in the default suite — these tests hit production):

    CARROCERTO_LIVE=1 python -m pytest tests/test_live_anchor.py -q

The production URL defaults to the Railway app; override with
CARROCERTO_PROD_URL. The simulate responses are ~850KB and drop mid-read
with plain urllib (IncompleteRead), so the checks POST with curl, like the
round run scripts (rodada17_run.py). POST /api/simulate is read-only — it
never writes listings or starts a collection.
"""
import json
import os
import subprocess

import pytest

from test_golden_personas import PROF, TRADE, F, C, CHOSEN

PROD_URL = os.environ.get(
    "CARROCERTO_PROD_URL", "https://carro-certo-production.up.railway.app")
LIVE = bool(os.environ.get("CARROCERTO_LIVE"))
pytestmark = pytest.mark.skipif(not LIVE, reason="live check: set CARROCERTO_LIVE=1")


def _simulate_live(slug):
    """POST one golden persona payload to production with curl; return the parsed JSON."""
    state = {"p": dict(PROF[slug]), "car": CHOSEN.get(slug), "u": dict(TRADE[slug]),
             "f": dict(F), "c": dict(C), "q": None, "comparar": []}
    cp = subprocess.run(
        ["curl", "-s", "-m", "180", "--retry", "2", "-X", "POST",
         PROD_URL + "/api/simulate", "-H", "Content-Type: application/json",
         "--data", json.dumps(state)],
        capture_output=True, text=True, timeout=200)
    assert cp.returncode == 0, (slug, cp.returncode, cp.stderr[:500])
    return json.loads(cp.stdout)


def test_live_joao_anchor_is_entry_hilux_sr():
    """Round 18, item 2: João's live anchor is the Hilux SR (the entry
    version he would buy), not the SRV that scores 1 point higher."""
    r = _simulate_live("joao")
    a = r["ancora"]
    assert a is not None and a["id"] == "tyt-hilux-sr", a and a.get("id")
    assert a["preco_efetivo"] < 314690.0  # cheaper than the SRV
    assert r["recs"][0]["id"] == "ford-ranger-xls"  # ranking untouched


def test_live_renata_anchor_is_the_spin_she_chose():
    """Round 18, item 8: Renata's live anchor is the Spin Premier — her
    payload now sends the chosen car ("car": "gm-spin-premier", via CHOSEN
    in the golden suite), so the car she asks about anchors and the Tiggo 8
    Pro, still the ranking #1, becomes the rational alternative. Before the
    fix her live anchor was the Tiggo 8 Pro and the Spin was 2nd."""
    r = _simulate_live("renata")
    a = r["ancora"]
    assert a is not None and a["id"] == "gm-spin-premier", a and a.get("id")
    assert "Você escolheu este carro." in a["motivos"], a["motivos"]
    assert r["recs"][0]["id"] == "chery-tiggo8-pro"  # ranking untouched
    alt_ids = [x["id"] for x in r["alternativas"]]
    assert "chery-tiggo8-pro" in alt_ids, alt_ids


def test_live_anderson_anchor_is_hb20s_limited():
    """Round 18, item 1: Anderson's live anchor is the HB20S Limited — the
    Uber Comfort work car that leads his ranking — not the Onix Plus he
    wants to leave."""
    r = _simulate_live("anderson")
    a = r["ancora"]
    assert a is not None and a["id"] == "hy-hb20s-comfortplus", a and a.get("id")
    assert "Uber Comfort" in a["motivo"]


def test_live_anderson_number_one_score():
    """Round 18, item 9: Anderson's live #1 (HB20S Limited) scores with the
    72x term it will actually use (R$ 1.986, inside his R$ 2.200 limit), not
    the 48x that does not fit — so it reads ~81, not the old 73. The 48x gap
    must still be visible as a warning on the card."""
    r = _simulate_live("anderson")
    top = r["recs"][0]
    assert top["id"] == "hy-hb20s-comfortplus", top["id"]
    assert top["score"] >= 78, top["score"]  # was 73 before the fix
    assert any("em 48x passa" in w for w in top["warn"]), top["warn"]
