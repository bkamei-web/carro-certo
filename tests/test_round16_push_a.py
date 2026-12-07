"""Round-16 push A (phase 1): the scoring core — (1) restore the round-14 discount
rule, (2) fleet/PcD versions must not lead for retail PF buyers, (8) ethanol-only
cars demoted for everyone who did not ask for flex.

Persona payloads are the round-15 ones (~/workspace/carro-certo/rodada15_raw/),
so the assertions compare against what the round-15 report saw live. Tests run
against the synthetic bootstrap (conftest), not the production database, so ranks
and scores differ slightly from the live round-15 numbers — the assertions are
written on the direction of the change, not on the live rank."""
import copy
import json
import os
import tempfile
from pathlib import Path

# Like tests/test_round15_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import pricing
from app.main import app, simulate

RAW = Path(__file__).resolve().parents[2] / "rodada15_raw"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _payload(name):
    p = RAW / f"{name}.json.req.json"
    if not p.exists():
        pytest.skip(f"round-15 payload {p} not present")
    return json.loads(p.read_text(encoding="utf-8"))


def _rec(r, cid):
    return next(x for x in r["recs"] if x["id"] == cid)


def _rank(r, cid):
    return next(i + 1 for i, x in enumerate(r["recs"]) if x["id"] == cid)


def _adjustments(rec, needle):
    return [a for a in rec["explain"]["adjustments"] if needle in a["motivo"]]


# ---------- item 1: restore the round-14 discount rule ----------

def test_irene_undocumented_models_get_zero_not_typed_pct(client):
    """Irene typed 21,5%: the flex Toro, Montana, Freedom, Maverick and Poer have no
    documented range, so the plan applies 0% — the round-15 behaviour (21,5% on all
    of them, flex #1 at an effective R$ 131.480 no dealer offers) is gone."""
    r = simulate(_payload("irene"))
    for cid in ("fiat-toro-endurance", "gm-montana-premier", "fiat-toro-freedom",
                "ford-maverick-hybrid", "gwm-poer-p30"):
        rec = _rec(r, cid)
        assert rec["vd"]["pct"] == 0.0, cid
        assert rec["vd"]["digitado"] == pytest.approx(21.5), cid
        assert rec["preco_efetivo"] == pytest.approx(rec["price"]), cid
        assert rec["vd"]["aviso"] is None, cid  # note only on chosen card + CNPJ block
    # and the #1 is the diesel she came for again, not the flex
    assert r["recs"][0]["id"] == "fiat-toro-volcano-diesel"


def test_irene_documented_diesel_keeps_capped_typed_pct(client):
    """Toro Volcano diesel: documented max 18% — Irene's 21,5% is capped to 18% with
    the cap warning, exactly as in round 14/15."""
    r = simulate(_payload("irene"))
    rec = _rec(r, "fiat-toro-volcano-diesel")
    assert rec["vd"]["pct"] == pytest.approx(18.0)
    assert rec["vd"]["digitado"] == pytest.approx(21.5)
    assert rec["preco_efetivo"] == pytest.approx(220490 * (1 - .18))
    assert rec["vd"]["aviso"] and "no máximo 18%" in rec["vd"]["aviso"]
    # the discount is what brings it under her R$ 200 mil cap: the card says so
    assert rec["orc_explicacao"] and "desconto de venda direta (18%)" in rec["orc_explicacao"]


def test_irene_chosen_undocumented_car_financing_and_cnpj_use_zero(client):
    """The fix must propagate through every consumer of vd_detail/vd_pct: with the
    flex Toro chosen, the financing and the CNPJ block use 0%, not 21,5%."""
    st = _payload("irene")
    st["car"] = "fiat-toro-endurance"
    r = simulate(st)
    assert r["cnpj"]["desconto_pct"] == 0.0
    assert r["cnpj"]["desconto_aplicado"]["pct"] == 0.0
    assert r["cnpj"]["desconto_aplicado"]["digitado"] == pytest.approx(21.5)
    assert r["finance"]["P"] == pytest.approx(167490)
    # and with the diesel chosen, the same paths use 18%
    st = _payload("irene")
    st["car"] = "fiat-toro-volcano-diesel"
    r = simulate(st)
    assert r["cnpj"]["desconto_pct"] == pytest.approx(18.0)
    assert r["finance"]["P"] == pytest.approx(220490 * (1 - .18))


def test_valdir_ranger_kept_hilux_srv_zero(client):
    """Valdir typed 23%: the Ranger keeps its documented 16,1%; the Hilux SRV — the
    version he would buy, with no published range for a rural producer — gets 0%."""
    r = simulate(_payload("valdir"))
    rec = _rec(r, "ford-ranger-xls")
    assert rec["vd"]["pct"] == pytest.approx(16.1)
    assert rec["vd"]["aviso"] and "no máximo 16,1%" in rec["vd"]["aviso"]
    srv = _rec(r, "tyt-hilux-srv")
    assert srv["vd"]["pct"] == 0.0
    assert srv["vd"]["digitado"] == pytest.approx(23)
    assert srv["vd"]["aviso"] is None  # note only on chosen card + CNPJ block
    assert srv["preco_efetivo"] == pytest.approx(314690)


def test_undocumented_model_never_triggers_discount_orc_explanation(client):
    """The orc_explicacao branch that fires when vd_pct > 0 must not fire for
    undocumented models: with the cap lowered so the flex Toro is over it, its
    explanation is the affordability one, never the discount one."""
    st = _payload("irene")
    st["p"]["orc"] = 160000
    r = simulate(st)
    rec = _rec(r, "fiat-toro-endurance")
    assert rec["vd"]["pct"] == 0.0
    assert rec["orc_explicacao"] is not None
    assert "desconto de venda direta" not in rec["orc_explicacao"]


def test_undocumented_warning_only_on_chosen_card(client):
    """The 'you typed X%, no published range' note must not repeat on every card:
    with the restore it appeared on 186 of 187 cards live (same orange sentence
    on each). It now shows only on the chosen car's card (vd_card with car set)
    and in the CNPJ block (vd_detail); ranking cards of undocumented models
    show 0% with no aviso, and the rule is explained once above the list.
    Documented-model cap warnings are untouched (per-model, still per card)."""
    r = simulate(_payload("irene"))
    undoc = ["fiat-toro-endurance", "fiat-toro-freedom", "gm-montana-lt",
             "gm-montana-premier", "ford-maverick-hybrid", "gwm-poer-p30"]
    for cid in undoc:
        rec = _rec(r, cid)
        assert rec["vd"]["pct"] == 0.0
        assert rec["vd"]["aviso"] is None, (cid, rec["vd"]["aviso"])
    # the chosen car's card (car set) still carries the note
    chosen = _rec(r, "fiat-toro-volcano-diesel")
    assert chosen["vd"]["pct"] == 18.0
    assert chosen["vd"]["aviso"] and "21,5" in chosen["vd"]["aviso"]
    # the CNPJ block still explains the chosen car's discount
    assert r["cnpj"]["desconto_aplicado"]["aviso"]


def test_blank_pct_still_uses_documented_midpoint():
    """Blank % still uses the documented midpoint (round-15 behaviour kept): Valdir
    with no % typed gets the Ranger midpoint, and Cícero's Strada keeps 22,8%."""
    st = {"p": {"comprador": "rural", "vd": 0}, "_vd_all": True}
    car = pricing.car_by_id("ford-ranger-xls")
    d = pricing.vd_detail(car, st)
    assert d["documentado_min"] is not None and d["documentado_max"] is not None
    assert d["pct"] == pytest.approx((d["documentado_min"] + d["documentado_max"]) / 2)
    assert d["pct"] > 0
    st = {"p": {"comprador": "cnpj", "regime": "mei", "vd": 0}, "_vd_all": True}
    assert pricing.vd_detail(pricing.car_by_id("fiat-strada-endurance"), st)["pct"] == pytest.approx(22.8)


def test_vd_detail_docstring_describes_restored_rule():
    """Guard the wording: the docstrings must describe the restored rule, not the
    round-15 one."""
    assert "gets 0% even when the buyer typed a %" in pricing.vd_detail.__doc__
    assert "0 when there is no documented" in pricing.vd_pct.__doc__


# ---------- item 2: a Sense (fleet/PcD) version must not lead for retail PF ----------

def test_is_fleet_version_covers_all_six_sense_trims():
    """The version list lives in one helper: all six Sense trims are fleet, a
    regular trim is not."""
    for cid in ("vw-polo-sense", "vw-tcross-sense", "vw-virtus-sense-mt", "vw-virtus-sense-at",
                "ns-kicks-sense", "nis-versa-sense"):
        assert pricing._is_fleet_version(pricing.car_by_id(cid)), cid
    for cid in ("vw-tcross-highline", "gm-onix-turbo-at", "fiat-toro-volcano-diesel"):
        assert not pricing._is_fleet_version(pricing.car_by_id(cid)), cid


def test_sense_no_longer_leads_for_pf_retail_buyers(client):
    """Camila, Bianca and Eduardo are PF without PcD: in round 15 the T-Cross Sense
    led all three. The .90 cut must demote it out of #1 (and out of the top 10 for
    Camila and Eduardo), with the fleet cut visible in the explanation."""
    for name in ("camila", "bianca", "eduardo"):
        r = simulate(_payload(name))
        assert not pricing._is_fleet_version(pricing.car_by_id(r["recs"][0]["id"])), name
        sense = _rec(r, "vw-tcross-sense")
        assert _adjustments(sense, "frota/PcD"), name
        assert any("frota/PcD" in w for w in sense["warn"]), name
    assert _rank(simulate(_payload("camila")), "vw-tcross-sense") > 10
    assert _rank(simulate(_payload("eduardo")), "vw-tcross-sense") > 10


def test_sense_not_demoted_for_pcd_buyer(client):
    """Sônia (PcD) legitimately buys Sense: the cut must not fire for her — no
    fleet adjustment, no fleet warning. (Was the Sônia half of
    test_sense_not_demoted_for_pcd_or_cnpj_buyers; the Paulo half moved to
    test_sense_demoted_for_cnpj_tradein_above under round-17 item 4.)"""
    r = simulate(_payload("sonia"))
    sense = _rec(r, "vw-tcross-sense")
    assert not _adjustments(sense, "frota/PcD")
    assert not any("frota/PcD" in w for w in sense["warn"])


def test_sense_demoted_for_cnpj_tradein_above(client):
    """Round 17, item 4 — DECISION: Paulo (CNPJ, Lucro Presumido) trades a Compass,
    a category above the Sense versions, so the .90 demotion now fires for him:
    the T-Cross Sense carries the fleet adjustment (with the trade-in-above
    reason) and the fleet warning, and his #1 is no longer the T-Cross Sense.
    This is the Paulo half of test_sense_not_demoted_for_pcd_or_cnpj_buyers,
    reversed deliberately — the round-16 position (a CNPJ fleet purchase is
    legitimate, so no demotion) no longer holds when the trade-in is a category
    above. A CNPJ buyer whose trade-in is NOT a category above (Cícero's Uno)
    still gets no demotion — see the golden suite."""
    r = simulate(_payload("paulo"))
    sense = _rec(r, "vw-tcross-sense")
    adj = _adjustments(sense, "frota/PcD")
    assert adj and "degrau abaixo do seu Jeep Compass" in adj[0]["motivo"]
    assert any("frota/PcD" in w for w in sense["warn"])
    assert r["recs"][0]["id"] != "vw-tcross-sense"


# ---------- item 8: Onix ECO (ethanol-only) at the top for people who didn't ask ----------

def test_eco_demoted_for_buyers_with_trade_in(client):
    """Lucas (5th live) and Bianca (2nd live) both have a trade-in, so the old
    'first car with no trade-in' branch never fired. The restructured branch cuts
    .75 for everyone who is not PcD/app — the ECO must be out of the top 5 for
    Lucas and out of the top 2 for Bianca, with the ethanol cut in the explanation
    and the 'Motor só a etanol' warning on the card."""
    r = simulate(_payload("lucas"))
    assert _rank(r, "gm-onix-turbo-at-eco") > 5
    eco = _rec(r, "gm-onix-turbo-at-eco")
    assert _adjustments(eco, "só a etanol")
    assert any("Motor só a etanol" in w for w in eco["warn"])
    r = simulate(_payload("bianca"))
    assert _rank(r, "gm-onix-turbo-at-eco") > 2
    eco = _rec(r, "gm-onix-turbo-at-eco")
    assert _adjustments(eco, "só a etanol")
    assert any("Motor só a etanol" in w for w in eco["warn"])


def test_eco_still_point_six_for_pcd_buyer(client):
    """Sônia (PcD) keeps the .6 branch: her ECO card must carry the PcD ethanol
    motivo (the .6 branch), not the generic .75 one."""
    r = simulate(_payload("sonia"))
    eco = _rec(r, "gm-onix-turbo-at-eco")
    adj = _adjustments(eco, "só a etanol")
    assert adj and "isenção PcD" in adj[0]["motivo"]
    assert any("Motor só a etanol" in w for w in eco["warn"])


def test_eco_flex_ask_still_cuts_once(client):
    """A buyer who asked for flex still gets the single .6 'não ser flex' cut on the
    ECO — the restructured branch must not double-count with it."""
    st = _payload("bianca")
    st["p"]["comb"] = "flex"
    r = simulate(st)
    eco = _rec(r, "gm-onix-turbo-at-eco")
    eth = [a for a in eco["explain"]["adjustments"] if "etanol" in a["motivo"]]
    assert len(eth) == 1 and "Não é flex" in eth[0]["motivo"]
