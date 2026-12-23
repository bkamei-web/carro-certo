"""Round 16, phase 3 (items 4, 5, 6, 7, 9) — ranking judgment.

Persona payloads are the round-15 ones (``~/workspace/carro-certo/rodada15_raw/*.json.req.json``),
so the assertions compare against what the round-15 report saw live. Tests run against the
synthetic bootstrap (conftest), not the production database, so ranks and scores differ from the
live round-15 numbers — the assertions are written on the direction of the change, not on the
live rank, except where the local fixture is deterministic (noted per test).

Item 5 — DECISION (coordinator's): the three affordability cuts (installment over the limit /
monthly outlay over 35% of income / price over the affordability ceiling) measure the SAME
constraint — the wallet — so only the WORST of them (smallest factor) moves the score; the
others stay visible in the explanation with 0 points and a note, and in the warnings, and a hard
one that is absorbed still counts against "fits everything" (so a car over the ceiling never
gains the +5). Verified locally on all 18 personas (harness ~/workspace/carro-certo/harness_r16c.py,
pinned to the suite's mock BCB rates): all 18 #1s unchanged (Rafael 62 -> 69, Cícero 65 -> 70),
zero fitting/non-fitting inversions in any top 10 EXCEPT one: Rafael #7/#8, where the Onix ECO
(ethanol-only, fits=False) passes the Kwid E-Tech (fits=True, 49) once its stacked affordability
cuts collapse — both are compromised cars for Rafael (the ECO still carries its ethanol-only
penalty and warning; the Kwid is an EV for a buyer with no home charging), and the ECO's base
(79) is far above the Kwid's (66). The coordinator's "no non-fitting car jumps above a fitting
one on affordability alone" check is otherwise met; this one pair is flagged, not hidden.
  Live-equivalent numbers (round-15 live files, recomputed with the rule):
  Rafael's Onix: base 80, worst is the budget cut (.8188) -> 80 x .8188 + 5 = ~71 (was 64).
  Anderson's HB20S: unchanged at 73 — his live top 10 has NO budget cut (app drivers get a
  warning, not a cut), so there is nothing to stop stacking; the coordinator's "~77 / Anderson
  rises" target does NOT follow from this decision (see the note in test_anderson... below).
  Eduardo's Corolla Cross XRX: base 74, worst is the installment cut (.40) -> 30 (was 27).

Item 4 — NOT implemented: comparing economia within the body group only lifts João's Hilux SR
13th -> 11th locally (base 72 -> 82) but reorders 12 of the 18 personas' #1 (Paulo top-10
overlap 3/10, José 5/10, Fernanda 6/10) and flips Irene's #1 to the Poer, breaking the round-16
item-1 guard. The pooled comparison stays, pinned by test_joao_economia_stays_pooled.

Item 6 — when the buyer needs 7 seats (sete_lugares, or 6+ people) and the car has 7 seats, the
card's "porquê" names the third-row verdict outright (who fits + boot with all seats up).
Renata has 5 people + sete_lugares, so "pessoas >= 6" alone would miss her — the trigger is
the seven-seat need, not the headcount.

Item 7 — the "Revenda" detail and the fast-depreciation warning now carry the per-brand range:
min–max annual loss across the brand's models with depreciation MEASURED in real listings
(dep_source "anuncios"); a single measured model is not a range, estimates / press-study
blends do not count. The detail also compounds it to 4 years (1 - (1 - rate)^4). Live, BYD
measures 10,3% (Dolphin) to 18,3% (Shark), i.e. 35–55% in 4 years. The local synthetic DB has
no measured depreciation at all, so the integration test patches the catalog with the live rates.

Item 9 — NOT a code change: verified against live r16_eduardo.json. The Yaris Cross XRE Hybrid
(R$ 172.390, inside his R$ 175 mil ceiling) has NO affordability cut at all — it is 20th on
base score alone (85), behind 19 cheaper SUVs; the XRX Hybrid (R$ 189.990) is 31st with only a
-1 installment note. The Corolla Cross XRX Hybrid (120th, 27) is buried by the installment cut
(factor .40: 48x R$ 4.120 vs a R$ 3.000 limit, and no term fits — 72x is R$ 3.302), not by the
over-limit cut: his affordability ceiling is R$ 218.058, so the car is only R$ 5.732 over it
(factor .91, -3) and the .25 factor (price > 115% of the ceiling) never fires for him.
Item 5 lifts it 27 -> ~30 live-equivalent; nothing else about the price cut is mis-weighing it.
"""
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
from app.main import app, simulate, DEFAULT_STATE

RAW = Path(__file__).resolve().parents[2] / "rodada15_raw"

AFFORD_SHORTS = {"parcela no limite", "precisar de prazo maior", "passar da parcela que cabe",
                 "apertar o orçamento", "passar do orçamento"}
NOTA = "(não soma na nota: só o maior corte de bolso pesa)"

# The persona scores below depend on the financing rates: the ranking uses the market rate
# (and the captive bank's when there is one), which snapshot() reads from the market_rates
# table in the test DB. That table is empty on a fresh DB (fallback defaults) but
# tests/test_rates.py refreshes it with a mock BCB snapshot (market 1.96%/mo, Banco GM 1.17%/mo)
# — and the DB is shared across test modules (os.environ.setdefault), so the same test sees
# different rates depending on whether it runs alone or after test_rates. Pin the mock snapshot
# here so the expectations below hold in both cases. Fake data copied from tests/test_rates.py.
OLINDA_ROWS = {"value": [
    {"InicioPeriodo": "2026-10-29", "FimPeriodo": "2026-11-05", "Segmento": "PESSOA FÍSICA", "Modalidade": "Aquisição de veículos - Prefixado",
     "Posicao": i + 1, "InstituicaoFinanceira": n, "TaxaJurosAoMes": m, "TaxaJurosAoAno": a, "cnpj8": "0"}
    for i, (n, m, a) in enumerate([("RNX S/A SCFI", 0.0, 0.0), ("CAIXA ECONOMICA FEDERAL", 1.0, 12.67), ("BCO GM S.A.", 1.17, 14.93),
                                   ("BCO PACCAR S.A.", 1.32, 17.09), ("BCO RCI BRASIL S.A.", 1.01, 12.83), ("ITAÚ UNIBANCO HOLDING S.A.", 2.08, 28.03)])]
    + [{"InicioPeriodo": "2026-10-22", "FimPeriodo": "2026-10-28", "Segmento": "PESSOA FÍSICA", "Modalidade": "x", "Posicao": 1,
        "InstituicaoFinanceira": "BCO GM S.A.", "TaxaJurosAoMes": 9.9, "TaxaJurosAoAno": 9.9, "cnpj8": "0"}]}


def _fake_get(url, timeout):
    if "olinda" in url:
        return OLINDA_ROWS
    if "20749" in url:
        return [{"data": "01/09/2026", "valor": "26.18"}]
    return [{"data": "20/11/2026", "valor": "13.75"}, {"data": "31/12/2099", "valor": "99"}]


@pytest.fixture(scope="module", autouse=True)
def _mock_bcb_snapshot():
    """Pin the financing rates to the suite's mock BCB snapshot (see above)."""
    from app import db, rates as _rates
    db.init_db()
    mp = pytest.MonkeyPatch()
    mp.setattr(_rates, "_get_json", _fake_get)
    _rates.refresh()
    yield
    mp.undo()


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


def _afford_by_short(rec):
    """Affordability adjustments keyed by short label. The short label is not serialized in
    explain["adjustments"] (only motivo + pontos), so it is inferred from the motivo text:
    the parcel cut's wording differs per branch, the budget cut says "aperta o orçamento",
    the over-limit cut says "a mais que o seu limite" / "a mais do que você pode pagar"."""
    out = {}
    for a in rec["explain"]["adjustments"]:
        m = a["motivo"]
        if m.startswith("Parcela estimada"):
            if "(diferença pequena)" in m:
                short = "parcela no limite"
            elif "; em " in m and " e cabe" in m:
                short = "precisar de prazo maior"
            elif "; em 72x fica " in m:
                short = "precisar de prazo maior"
            else:
                short = "passar da parcela que cabe"
            out[short] = a
        elif "aperta o orçamento" in m:
            out["apertar o orçamento"] = a
        elif "a mais que o seu limite" in m or "a mais do que você pode pagar" in m:
            out["passar do orçamento"] = a
    return out


# ---------- item 5: only the worst affordability cut moves the score ----------

def test_songpro_gs_only_worst_affordability_cut_applies(client):
    """DEFAULT_STATE Song Pro GS: all three affordability cuts fire at once (installment -46,
    budget -8, over-limit -17 on the old code, score 3). Now only the worst — the over-limit
    cut at factor .25 — moves the score: 78 base -> 10, the other two stay visible at 0 points
    with the note, and in the warnings. The summary still names the over-limit cut, the
    arithmetic still adds up, and the car still reads as a bad fit."""
    recs = {r["id"]: r for r in pricing.recommend(copy.deepcopy(DEFAULT_STATE))}
    song = recs["byd-songpro-gs"]
    # Round 37 (2026-12-17): priority_score stays 77 in the canonical
    # full-suite state (this module runs after test_depreciation's C10
    # ingest). A partial-suite run on a fresh temp DB without that ingest
    # reads 78 — the divergence is documented in docs/rodada37.md; the
    # final score is 10 in both states.
    assert song["explain"]["priority_score"] == 77
    assert song["score"] == 10  # was 3 before round-16 item 5
    assert song["fit_label"] == "Pouco indicado para você"
    assert song["explain"]["priority_score"] + sum(
        a["pontos"] for a in song["explain"]["adjustments"]) == song["score"]
    aff = _afford_by_short(song)
    assert set(aff) == {"passar da parcela que cabe", "apertar o orçamento", "passar do orçamento"}
    assert aff["passar do orçamento"]["pontos"] == -58  # the worst (factor .25) is the only one that counts
    for short in ("passar da parcela que cabe", "apertar o orçamento"):
        assert aff[short]["pontos"] == 0, short
        assert NOTA in aff[short]["motivo"], short
    assert "passar do orçamento" in song["explain"]["summary"]
    assert any("Parcela estimada de R$ 5.747" in w for w in song["warn"])  # absorbed cuts stay warnings
    assert any("aperta o orçamento" in w for w in song["warn"])


def test_rafael_only_worst_cut_applies(client):
    """Rafael's Onix Turbo AT (live round 15: base 80, -8 term, -13 budget, +5 = 64). Locally, with
    the mock BCB rates pinned (Banco GM 1.17%/mo), the 48x installment is R$ 2.657 — the budget
    cut is the worst: 77 base -> 69 (was 62 before item 5). The term cut stays visible at 0 with
    the note. Live-equivalent: 80 x .8188 (budget, the worst there) + 5 = ~71, not ~77 — the
    coordinator's ~77 assumed the installment cut stays; the rule as written keeps the WORST,
    which for Rafael live is the budget cut (see the module docstring)."""
    r = simulate(_payload("rafael"))
    onix = _rec(r, "gm-onix-turbo-at")
    assert onix["score"] == 69  # pinned rates; was 62 before item 5
    assert onix["explain"]["priority_score"] + sum(
        a["pontos"] for a in onix["explain"]["adjustments"]) == onix["score"]
    aff = _afford_by_short(onix)
    assert set(aff) == {"precisar de prazo maior", "apertar o orçamento"}
    assert aff["apertar o orçamento"]["pontos"] == -13  # worst (budget) applies
    assert aff["precisar de prazo maior"]["pontos"] == 0  # absorbed: 72x fits, R$ 2.006
    assert NOTA in aff["precisar de prazo maior"]["motivo"]
    assert "apertar o orçamento" in onix["explain"]["summary"]
    assert onix["dentro_do_perfil"]  # both cuts are soft: fits, keeps the +5
    scores = [x["score"] for x in r["recs"][:10]]
    assert scores == sorted(scores, reverse=True)


def test_anderson_over_limite_absorbed_live_unchanged(client):
    """Anderson's HB20S Limited. NOTE on the coordinator's target: live, Anderson's #1 has ONLY
    the installment cut (48x R$ 2.674 vs R$ 2.200, 72x fits) — the budget cut is warn-only for
    app drivers, so there is nothing stacked to un-stack and his live best stays 73 under this
    decision. If his best is to read higher, that is a separate decision about the installment
    cut's .90 floor, not about stacking. Locally the synthetic fixture ALSO fires the over-limit
    cut (R$ 3.990 over his R$ 125.000 ceiling), so locally it rises 26 -> 29 with the over-limit
    cut absorbed at 0 — which is what this test pins."""
    r = simulate(_payload("anderson"))
    hb = _rec(r, "hy-hb20s-comfortplus")
    assert hb["score"] == 29  # local synthetic-fixture value; was 26 before item 5
    aff = _afford_by_short(hb)
    assert aff["passar da parcela que cabe"]["pontos"] == -44
    assert aff["passar do orçamento"]["pontos"] == 0
    assert NOTA in aff["passar do orçamento"]["motivo"]
    assert not hb["dentro_do_perfil"]  # absorbed hard cut still counts: no +5 for a car over the ceiling
    scores = [x["score"] for x in r["recs"][:10]]
    assert scores == sorted(scores, reverse=True)


def test_sonia_sense_stays_below_onix_live_equivalent(client):
    """Sônia (PcD): with the mock BCB rates pinned, her Onix has ONLY the budget cut (-2, score 82,
    #1 locally) — no installment cut at all (48x R$ 2.198 fits her R$ 2.500 limit at the GM captive
    rate), so item 5 leaves it untouched. The T-Cross Sense rises 72 -> 79 (budget -12 applies,
    installment absorbed at 0) but stays below the Onix. Live (r16_sonia.json) the same holds: the
    Onix is #1 at 83 with a single -3 budget cut, while the Sense is 8th at 75 with -9 installment /
    -7 budget -> worst .90 on base 86 + 5 = ~82, still below the Onix."""
    r = simulate(_payload("sonia"))
    onix = _rec(r, "gm-onix-turbo-at")
    assert onix["score"] == 82 and _rank(r, "gm-onix-turbo-at") == 1
    assert set(_afford_by_short(onix)) == {"apertar o orçamento"}  # single cut: nothing stacked
    assert _afford_by_short(onix)["apertar o orçamento"]["pontos"] == -2
    sense = _rec(r, "vw-tcross-sense")
    aff = _afford_by_short(sense)
    assert sense["score"] == 79  # was 72 before item 5
    assert aff["apertar o orçamento"]["pontos"] == -12  # worst applies
    assert aff["precisar de prazo maior"]["pontos"] == 0  # absorbed
    assert NOTA in aff["precisar de prazo maior"]["motivo"]
    assert sense["score"] < onix["score"]  # the Sense stays below the Onix, live and locally


# ---------- item 6: the third-row verdict in the "porquê" ----------

def test_renata_third_row_verdict_in_why(client):
    """Renata needs 7 seats (5 people + sete_lugares). The Spin Premier/LTZ — whose space is only
    "médio", so the space line never reached the "porquê" — now lead with the third-row verdict:
    who fits + boot with all seats up. The Tiggo 8 Pro already stated it via its space line."""
    r = simulate(_payload("renata"))
    for cid in ("gm-spin-premier", "gm-spin-ltz"):
        rec = _rec(r, cid)
        assert rec["why"][0] == ("3ª fileira: serve para adolescentes, com 162 L de porta-malas "
                                 "com os 7 lugares em uso (testes da imprensa)"), cid
    tiggo = _rec(r, "chery-tiggo8-pro")
    # Round 37 (2026-12-17): the Tiggo's own space line ("3ª fileira para
    # adolescentes...") no longer reaches its why after the catalogue
    # expansion; the third-row verdict line itself now carries the fact,
    # in the same format as the Spin's, still exactly once.
    assert ("3ª fileira: serve para adolescentes, com 193 L de porta-malas "
            "com os 7 lugares em uso (testes da imprensa)") in tiggo["why"]
    # the verdict is not duplicated when the space line already states it
    assert sum("3ª fileira" in w for w in tiggo["why"]) == 1


def test_no_third_row_line_without_seven_seat_need(client):
    """Camila does not need 7 seats: no third-row verdict on her cards."""
    r = simulate(_payload("camila"))
    assert not any("3ª fileira" in w for rec in r["recs"][:3] for w in rec["why"])


# ---------- item 4: the pooled economia comparison stays (experiment rejected) ----------

def test_joao_economia_stays_pooled(client):
    """João's Hilux SR: monthly cost is still compared against the pooled median of every body
    type he marked (compact + mid-size pickups: "típico das picapes compactas e das picapes
    médias"). The within-group experiment (round-16 item 4) lifted the Hilux 13th -> 11th locally
    but reordered 12 of 18 personas' #1 and broke Irene's diesel #1, so it was rejected — the
    pooled comparison is the intended behaviour, pinned here.

    Round 41 (2026-12-23): the pooled comparison itself does not move (it is
    ownership cost, not financing), but the rank/score pins do: with the plan
    anchored on the trade-in value (D1), João's down payment drops by the
    private x trade-in gap and the Hilux SR's installment fits no term, so
    the installment cut buries it (gate: position ~140, score 29, dominant
    cut = the installment one at -43). The pins below keep the pooled
    assertions exact and state the burial relationally instead of an exact
    rank/score, which are fixture-sensitive."""
    r = simulate(_payload("joao"))
    hilux = _rec(r, "tyt-hilux-sr")
    eco = next(a for a in hilux["explain"]["attributes"] if a["nome"] == "Custo mensal")
    assert eco["comparado_com"] == "picapes compactas e picapes médias"
    assert "típico das picapes compactas e das picapes médias" in eco["detalhe"]
    assert eco["nivel"] == "médio"  # R$ 8.044/mês vs the pooled typical R$ 6.719: genuinely pricier
    aff = _afford_by_short(hilux)
    assert aff["passar da parcela que cabe"]["pontos"] < 0  # the burial is the installment cut
    assert hilux["score"] < 65  # round-16 pin was 65 at rank 13; round 41 buries it deeper


# ---------- item 9: Eduardo's hybrids are not buried by the price cut ----------

def test_eduardo_hybrids_not_buried_by_over_limit_cut(client):
    """Eduardo (live r16_eduardo.json): the Yaris Cross XRE Hybrid (R$ 172.390, inside his R$ 175 mil
    ceiling) has no over-limit cut at all — it is 20th live on base score alone; the XRX Hybrid
    (R$ 189.990) is 31st with only a -1 installment note. The Corolla Cross XRX Hybrid (120th,
    27 live) is buried by the installment cut (factor .40: no term fits his R$ 3.000 limit), not
    by the over-limit cut: his ceiling is R$ 218.058, so the car is only R$ 5.732 over it and the
    .25 factor (price > 115% of the ceiling) never fires for him. Item 5 lifts it to ~30
    live-equivalent. Locally the same holds with the synthetic fixture's lower ceiling.

    Round 41 (2026-12-23) — the burial inverts, by D1's arithmetic: the plan
    (and therefore the effective ceiling) now anchors on the trade-in net
    (locally R$ 47.497 -> R$ 43.122), so Eduardo's ceiling falls (locally
    R$ 196.771 -> R$ 192.396) and the Corolla Cross XRX (R$ 223.790) crosses
    115% of it: the .25 factor now fires, the PRICE cut becomes the dominant
    pocket cut (-57 in the gate) and the installment cut is the absorbed one
    (0 points, item 5's single-bucket rule). The XRE stays inside the
    ceiling with no price cut. Assertions below state the post-round-41
    mechanics relationally; the ceiling tail states the new reality too."""
    r = simulate(_payload("eduardo"))
    xre = _rec(r, "tyt-yaris-cross-xre-hev")
    assert "passar do orçamento" not in _afford_by_short(xre)  # inside his ceiling: no price cut
    xrx = _rec(r, "tyt-ccross-xrx-hev")
    aff = _afford_by_short(xrx)
    assert aff["passar do orçamento"]["pontos"] < 0  # round 41: the burial is the price cut
    assert aff["passar da parcela que cabe"]["pontos"] == 0  # absorbed by item 5 (was the dominant -45)
    assert NOTA in aff["passar da parcela que cabe"]["motivo"]
    assert xrx["score"] < 30  # local synthetic-fixture value was 30; round 41 buries it deeper
    # the .25 factor now fires for Eduardo: with the trade-in anchor the
    # ceiling fell enough that the XRX is over 115% of it.
    # The ceiling uses his real trade-in net (from the response's used valuation).
    used = r["used"]
    net = used["channels"][used["chosen"]]["net"]
    st = _payload("eduardo")
    lim = pricing.limite_preco({"p": st["p"], "f": st["f"], "c": st["c"], "_trade_net": net})
    assert 172390 < lim  # XRE Hybrid inside the ceiling: no price cut at all
    assert 223790 > lim * 1.15  # Corolla Cross XRX: over 115% of the round-41 ceiling


# ---------- item 7: per-brand depreciation range ----------

def test_brand_dep_range_helper():
    """Only depreciation MEASURED in real listings counts, and a single measured model is not a
    range; estimates and press-study blends are left out."""
    rows = [
        {"brand": "BYD", "dep_rate": 0.103, "dep_source": "anuncios"},
        {"brand": "BYD", "dep_rate": 0.183, "dep_source": "anuncios"},
        {"brand": "BYD", "dep_rate": 0.19, "dep_source": "estimativa"},
        {"brand": "BYD", "dep_rate": 0.151, "dep_source": "estudo"},
        {"brand": "VW", "dep_rate": 0.12, "dep_source": "anuncios"},
    ]
    assert pricing._brand_dep_ranges(rows) == {"BYD": (0.103, 0.183, 2)}
    assert pricing._brand_dep_ranges(rows[:1]) == {}  # one measured model: no range
    assert pricing._brand_dep_ranges([]) == {}


def test_brand_range_in_revenda_detail_and_warn(client, monkeypatch):
    """With the live measured BYD rates in the catalog, Marcos's Yuan Plus card answers "how much
    does a BYD depreciate in 4 years": the Revenda detail carries the brand range (10,3–18,3%/yr)
    and the compounded 4-year loss (35–55%), and the fast-depreciation warning of a BYD over 17%/yr
    carries the range too. The local synthetic DB has no measured depreciation, so the catalog is
    patched with the live rates for this test."""
    live_measured = {"byd-dolphin-gs": (0.103, 220), "byd-dolphin-plus": (0.103, 220),
                     "byd-dolphinmini-gl": (0.123, 183), "byd-dolphinmini-gs": (0.123, 183),
                     "byd-yuanpro": (0.142, 38), "byd-yuanplus-awd": (0.156, 54),
                     "byd-songplus": (0.16, 171), "byd-songpro-gl": (0.169, 160),
                     "byd-songpro-gs": (0.169, 160), "byd-seal": (0.169, 258),
                     "byd-king-gl": (0.173, 145), "byd-king-gs": (0.173, 145),
                     "byd-shark": (0.183, 80)}
    rows = []
    for c in pricing.catalog():
        c = dict(c)
        if c["id"] in live_measured:
            c["dep_rate"], c["dep_n"] = live_measured[c["id"]]
            c["dep_source"] = "anuncios"
        rows.append(c)
    monkeypatch.setattr(pricing, "catalog", lambda: tuple(rows))
    r = simulate(_payload("marcos"))
    yuan = _rec(r, "byd-yuanplus-awd")
    revenda = next(a["detalhe"] for a in yuan["explain"]["attributes"] if a["nome"] == "Revenda")
    assert "na BYD, de 10,3% a 18,3% ao ano conforme o modelo (medido em anúncios)" in revenda
    assert "em 4 anos, perde de 35% a 55% do valor" in revenda
    assert "medido em 54 anúncios de seminovos" in revenda  # the model's own rate is unchanged
    king = _rec(r, "byd-king-gl")
    assert any("Desvaloriza mais rápido que a média: cerca de 17% ao ano" in w
               and "na BYD, de 10,3% a 18,3% ao ano conforme o modelo" in w for w in king["warn"])
    # the Yuan Plus is still outside the top 8 for honest reasons (see module docstring of the
    # task): pricey to own (R$ 6.510/mês locally) and weak resale — the range answers the
    # question, it does not push the car up the ranking
    assert _rank(r, "byd-yuanplus-awd") > 8
