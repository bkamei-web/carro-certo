"""Round-16 golden persona regression suite (item 12).

Runs the 18 round-15 personas through ``simulate`` on the LOCAL test harness
(synthetic bootstrap DB, regression-mode valuation — see tests/conftest.py)
and pins the behaviour round 16 is supposed to deliver, so a ranking
regression like Irene's discount or the Sense #1 is caught BEFORE a push,
not by the next persona round.

Source of truth
---------------
* The round-15 LIVE responses (``~/workspace/carro-certo/rodada15_raw/*.json``,
  report ``rodada-15.md``) for the stable numbers: list prices, effective
  prices, the PcD exemption, the trade-in medians, the 48x instalments.
* The round-16 INTENDED outcomes for the cases items 1, 2, 8 and 11
  deliberately change (see the guards below).

The suite FAILS on 18c6678 by design for exactly the cases round 16 fixes
(Irene's #1 and her undocumented discounts, the Sense #1 for four retail-PF
buyers, the Onix ECO in the top 5 for Lucas/Bianca). It is expected to PASS
on the merged round-16 code.

What is asserted LOCALLY (reproducible on the synthetic fixture)
----------------------------------------------------------------
* Top-10 scores in descending order, for all 18 personas.
* Every trade-in values (market_value > 0, all three channels present and
  sane) — no 422 / no missing valuation — for the 15 personas with a car.
* The live #1 car's effective price, wherever it ranks locally (±5%):
  list price x (1 - vd%) is deterministic and does not depend on listings.
  Irene's is the POST-round-16 value (Toro Endurance flex at 0%, R$ 167.490),
  not the live R$ 131.480 that used the 21,5% that does not exist.
* Finance principal == the #1 card's effective price, for all 18.
* GUARD 1 (item 1): with Irene's typed 21,5%, every model WITHOUT a
  documented range gets vd pct 0 — Toro Endurance/Freedom, Montana LT/Premier,
  Maverick, Poer — while the documented Toro Volcano diesel keeps 18%.
  Irene's #1 must be the Toro Volcano diesel.
* GUARD 2 (item 2, extended by round-17 item 4): for retail-PF buyers
  (Camila, Bianca, Eduardo) the #1 must NOT be a Sense (fleet/PcD)
  version. Round 17, item 4 — DECISION (Breno approved the round-16 list):
  the demotion now also applies to CNPJ buyers whose trade-in/current car
  is a category above the Sense version, so Dr. Paulo (Compass suvm) and
  Fernanda (City sedan) must NOT have a Sense #1 either; a CNPJ buyer
  whose trade-in is NOT a category above (Cícero's Uno, a hatch below every
  Sense version) keeps the current behavior. The old
  test_paulo_cnpj_sense_unchanged asserted the opposite and was replaced
  deliberately — see test_paulo_cnpj_sense_no_longer_leads and
  test_fernanda_tcross_sense_demoted_below_city.
* GUARD 3 (item 8): the Onix ECO (ethanol-only) must NOT be in the top 5
  for Lucas or Bianca.
* Sônia (PcD): pcd_guia present (mentions Sisen), the PcD exemption applies
  (Onix R$ 95.750,70; Versa Sense R$ 103.190,70 — unchanged from live).
* João: Ranger in the top 10, a Hilux in the top 15, freight present
  (frete + comprar_sp). The live top 3 is live-only (see below).
* ANCHOR (item 11): asserted only if the merged code exposes it; the tests
  SKIP cleanly when no anchor field is present (18c6678 has none).

LIVE-ONLY checks (recorded here, NOT asserted — the local fixture cannot
reproduce them, so asserting them would fail for the wrong reason)
---------------------------------------------------------------------
* Exact live top-3 ORDER. The synthetic regression-mode medians reorder the
  ranking locally: Renata (live #1 Tiggo 8 Pro, local #1 Spin Premier),
  Anderson (live #1 HB20S Limited, local #1 Polo Sense), Fernanda (live #1
  T-Cross Sense, local #1 Virtus Sense), Josefa (live #1 HB20 Comfort, local
  #1 Kwid Zen), João (live #1 Ranger XLS, local #1 Montana LT) and Rafael
  (live #1 Onix Turbo AT flex, local #1 Onix ECO) all differ at #1; the
  other 12 match live at #1. Live top 3s are in EXPECTED below.
* Live trade-in medians. Local synthetic values differ by up to ~35%
  (e.g. Cícero's Uno 2016: live R$ 44.742, local R$ 29.672; Lucas's Gol 2016:
  live R$ 46.053, local R$ 37.873). Live medians are in EXPECTED below.
* Live 48x instalments. Local instalments use the offline default rates and
  the smaller synthetic trade-in nets, so they run higher than live
  (e.g. Camila live R$ 854, local R$ 1.251). Live 48x values are in EXPECTED.
* Live scores. Local scores differ (e.g. Sônia's Versa Sense: live 82,
  local 66); only the ordering is asserted.
* Live AM freight R$ 6.800. The local static table says R$ 6.400; only
  presence and positivity are asserted.
* ANCHOR (item 11, extended by round-17 item 7): exact anchor per persona
  (or null when no preference is identifiable), verified against the LIVE
  round-16 responses (``~/workspace/carro-certo/rodada16_raw/*.json``) and
  the local probe — all 8 live anchors reproduce locally except Renata's
  (round 16/17: live chery-tiggo8-pro, local gm-spin-premier — the anchor
  tie-breaks on ranking score among equal-point cars; round 18, item 8 put
  her chosen Spin in the payload, so she now anchors the Spin on both) and Anderson's (round 18, item 1:
  live hy-hb20s-comfortplus, local gm-onixplus-lt — the fixture buries the
  HB20S at 29th, so the best-ranked Comfort car differs; the live anchor is
  asserted by tests/test_live_anchor.py). Where an anchor exists, 2-3
  alternatives are asserted too. Fernanda and Marcos are pinned as strict
  xfail targets (their live anchors are the two round-16 misfires); see
  test_fernanda_anchor_must_be_city_ex / test_marcos_anchor_must_not_be_combustion.
  Round 17, item 3: Eduardo's anchor is now the Yaris Cross XRE Hybrid
  (his payload sends comb="eletrificado") — verified in the local probe
  only; he had no live anchor in round 16, so the live check lands in the
  round-17 live run.
* Live anchor for Renata was chery-tiggo8-pro in rounds 16-17 (a live-only
  reference); since round 18, item 8 she anchors the Spin Premier locally
  and live — the local id is pinned in ANCHOR_EXPECTED, the live one in
  tests/test_live_anchor.py.

Runtime note: the module fixture runs simulate once per persona (18 + 1
no-preference probe) on the synthetic bootstrap; expect a few minutes.
"""
import os
import tempfile

# Like tests/test_round15_push_a.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import pricing
from app.main import app, simulate

# ---------- persona payloads (copied verbatim from rodada14_run.py, the
# ---------- same payloads rodada15_run.py ran against production) ----------

F = {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None,
     "promoPrazo": None, "promoEnt": None, "cdi": None, "tarifas": 1200, "escolha": None}
C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0,
     "emplac": 950, "anos": 4, "ipva": None, "seg": 0, "assinatura": 0}
PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2,
      "desempenho": 1, "revenda": 3, "avaliacoes": 3}


def p(comprador="pf", regime="simples", vd=0, cidade="", uf="SP", reg="capital",
      uso="misto", kmMes=1200, pessoas=4, sete=False, pcd=False, corp=None,
      cambio="auto", comb="indif", recarga=False, orc=150000, parcMax=3000,
      renda=15000, cash=30000, idade=38, garagem=True, app=False, preferencia=None):
    return {"comprador": comprador, "regime": regime, "vd": vd, "cidade": cidade,
            "uf": uf, "reg": reg, "uso": uso, "kmMes": kmMes, "pessoas": pessoas,
            "sete_lugares": sete, "pcd": pcd, "corp": corp or [],
            "cambio": cambio, "comb": comb, "recarga": recarga, "pr": dict(PR),
            "orc": orc, "parcMax": parcMax, "renda": renda, "cash": cash,
            "idade": idade, "garagem": garagem, "app": app, "bonus": None,
            "preferencia": preferencia}


def u(fam, ano, km, saldo=0):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom",
            "dono": False, "rev": False, "hist": "nenhum", "saldo": saldo,
            "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


U_NONE = {"tem": False, "family_id": None, "ano": None, "km": None, "estado": "bom",
          "dono": False, "rev": False, "hist": "nenhum", "saldo": 0, "oferta": 0,
          "canal": None, "debitos": 0, "verificado": False, "roubo": False}

PERSONAS = [
    ("camila", False, p(cidade="Belo Horizonte", uf="MG", uso="cidade", kmMes=1200,
                        pessoas=3, corp=["suv"], orc=165000, parcMax=2800, renda=16000,
                        cash=30000, idade=38), u("hy-hb20", 2020, 70000)),
    ("lucas", False, p(cidade="Uberlândia", uf="MG", reg="interior", kmMes=1200,
                       pessoas=2, corp=["hatch"], cambio="indif", orc=95000, parcMax=2000,
                       renda=8000, cash=25000, idade=26), u("vw-gol", 2016, 80000)),
    # Round 18, item 8: Renata's ficha asks about the Spin (the family car —
    # she owns a Spin 2019 and the new Spin is the car she came to look at),
    # but her round-16/17 payload sent car=None, so the declared preference
    # never reached the payload — the same root cause as Eduardo's hybrid
    # before round 17 (item 3). Round 18 sent it in the payload's "car" key
    # (the chosen-car field). Round 19, item 4: the preference is now a
    # PROFILE field end to end (wizard -> p.preferencia -> simulate), so her
    # payload declares it in the profile and sends car=None — the anchor
    # must fire from the profile alone. The chosen-car path keeps working
    # exactly as before and is probed separately (see the fixture's
    # __renata_chosen__ response and test_renata_chosen_car_path_still_works).
    # The Spin Premier is the version she asks about: it is the Spin that
    # leads her ranking (live #2, 89; local #1).
    ("renata", False, p(cidade="Goiânia", uf="GO", kmMes=1800, pessoas=5, sete=True,
                        corp=["minivan", "suvg"], orc=230000, parcMax=4000, renda=25000,
                        cash=40000, idade=42, preferencia="gm-spin-premier"),
     u("gm-spin", 2019, 90000)),
    ("valdir", False, p(comprador="rural", vd=23, cidade="Sorriso", uf="MT", reg="interior",
                        uso="terra", kmMes=4000, corp=["picapem"], comb="diesel",
                        orc=330000, parcMax=6000, renda=45000, cash=100000, idade=51),
     u("tyt-hilux", 2019, 165000)),
    ("anderson", False, p(cidade="Rio de Janeiro", uf="RJ", uso="cidade", kmMes=6000,
                          pessoas=1, corp=["sedan", "hatch"], orc=125000, parcMax=2200,
                          renda=7000, cash=10000, idade=34, garagem=False, app=True),
     u("gm-onixplus", 2021, 300000, saldo=15000)),
    ("fernanda", False, p(comprador="cnpj", regime="simples", cidade="Campinas", uf="SP",
                          reg="interior", pessoas=2, corp=["suv", "sedan"], orc=180000,
                          parcMax=3500, renda=22000, cash=40000, idade=40),
     u("honda-city", 2019, 60000)),
    ("ricardo", False, p(comprador="cnpj", regime="lucro_real", cidade="São Paulo", uf="SP",
                         pessoas=4, corp=["suvm", "suvg", "sedan"], comb="eletrificado",
                         orc=300000, parcMax=8000, renda=50000, cash=150000, idade=55),
     u("tyt-corolla", 2021, 50000)),
    ("marcos", False, p(cidade="Brasília", uf="DF", corp=["suv", "suvm", "sedan", "hatch"],
                        comb="eletrificado", recarga=True, orc=260000, parcMax=5000,
                        renda=38000, cash=80000, idade=45), u("hy-tucson", 2020, 60000)),
    ("jose", False, p(cidade="Fortaleza", uf="CE", pessoas=2, corp=["sedan", "suv", "suvm"],
                      orc=160000, parcMax=1500, renda=11000, cash=60000, idade=67),
     u("tyt-corolla", 2016, 80000)),
    ("bianca", False, p(cidade="São Paulo", uf="SP", uso="cidade", pessoas=1,
                       corp=["hatch", "suv"], orc=120000, parcMax=2800, renda=12000,
                       cash=15000, idade=28, garagem=False), u("vw-gol", 2016, 80000)),
    ("josefa", False, p(cidade="Caruaru", uf="PE", reg="interior", pessoas=5,
                       corp=["hatch"], cambio="manual", orc=90000, parcMax=1400,
                       renda=6500, cash=8000, idade=45), u("vw-gol", 2016, 145000)),
    # Round 17, item 3: Eduardo's ficha asks about the Yaris Cross hybrid, and the
    # wizard asks about fuel ("Motorização", step 2) — so his payload now sends
    # comb="eletrificado", the answer the wizard captures for him. The hybrid
    # then reaches the ranking (the .55 cut on non-electrified cars) and the
    # anchor (+25 fuel signal); see test_eduardo_anchor_is_yaris_cross_hybrid.
    ("eduardo", False, p(cidade="Caxias do Sul", uf="RS", reg="interior", kmMes=1500,
                        corp=["suv", "suvm"], comb="eletrificado", orc=175000, parcMax=3000,
                        renda=18000, cash=35000, idade=39), u("gm-onix", 2019, 60000)),
    ("cicero", False, p(comprador="cnpj", regime="mei", cidade="Recife", uf="PE",
                        kmMes=1500, pessoas=2, corp=["picape"], cambio="indif",
                        orc=130000, parcMax=2200, renda=7500, cash=15000, idade=36),
     u("fiat-uno", 2016, 80000)),
    ("irene", False, p(comprador="rural", vd=21.5, cidade="Cascavel", uf="PR",
                       reg="interior", uso="terra", kmMes=1500, pessoas=2,
                       corp=["picape", "picapem"], orc=200000, parcMax=3500,
                       renda=14000, cash=40000, idade=58), u("fiat-strada", 2016, 80000)),
    ("paulo", False, p(comprador="cnpj", regime="presumido", cidade="Curitiba", uf="PR",
                       kmMes=1100, corp=["suvm", "suv"], orc=240000, parcMax=5000,
                       renda=30000, cash=80000, idade=47), u("jeep-compass", 2021, 50000)),
    ("sonia", True, p(cidade="Belo Horizonte", uf="MG", uso="cidade", pessoas=1,
                      corp=["suv", "sedan", "hatch"], pcd=True, orc=120000, parcMax=2500,
                      renda=9000, cash=20000, idade=44), U_NONE),
    ("rafael", True, p(cidade="São Paulo", uf="SP", uso="cidade", kmMes=1000, pessoas=1,
                      corp=["hatch", "suv"], orc=120000, parcMax=2200, renda=9000,
                      cash=20000, idade=30), U_NONE),
    ("joao", True, p(cidade="Manaus", uf="AM", kmMes=2000, corp=["picape", "picapem"],
                    orc=150000, parcMax=3000, renda=14000, cash=35000, idade=39),
     u("tyt-hilux", 2018, 100000)),
]

# The payload's chosen-car field ("car"), per persona — the version id the
# buyer named in the wizard, exactly as the chosen-car probes send it
# (fernanda_city_chosen.json: "honda-city-ex"; cicero_strada_chosen.json:
# "fiat-strada-endurance"). Round 18, item 8 sent Renata's Spin here;
# round 19, item 4 moved her declaration to the profile field
# (p.preferencia, see her PERSONAS entry), so NO golden payload uses the
# chosen-car field anymore — the fixture probes that path separately
# (__renata_chosen__) to prove it still works exactly as before.
CHOSEN = {}

SLUGS = [s for s, _, _, _ in PERSONAS]
PROF = {s: prof for s, _, prof, _ in PERSONAS}
TRADE = {s: trade for s, _, _, trade in PERSONAS}
WITH_TRADE = [s for s in SLUGS if TRADE[s].get("tem")]

# Live round-15 values (rodada15_raw/*.json + rodada-15.md). "eff" is the
# POST-round-16 intended effective price: for Irene's Toro Endurance flex
# that is the full R$ 167.490 (vd 0), not the live R$ 131.480 that applied
# her 21,5% to a version with no documented range. "trade_live" and "parc48"
# are live-only references (see the module docstring) — recorded, not asserted.
# fmt: slug -> (live #1 id, intended eff price, live top-3 ids, live trade-in market, live 48x)
EXPECTED = {
    "camila": ("vw-tcross-sense", 119990.0,
               ["vw-tcross-sense", "gm-tracker-base", "chery-tiggo5x-sport"], 65182, 854),
    "lucas": ("hy-hb20-comfort", 96140.0,
              ["hy-hb20-comfort", "vw-polo-track", "gm-onix-base"], 46053, 751),
    # Round 18, item 8: the ranking #1 stays the Tiggo 8 Pro live (the anchor
    # never reorders the ranking); what changes is the ANCHOR — with the Spin
    # declared, the Spin Premier is the anchor and the Tiggo becomes the
    # rational alternative ("vale olhar também"). Round 19, item 4: the
    # declaration now travels in the profile (p.preferencia), not in "car".
    "renata": ("chery-tiggo8-pro", 199990.0,
               ["chery-tiggo8-pro", "gm-spin-premier", "gm-spin-ltz"], 72474, 3015),
    "valdir": ("ford-ranger-xls", 230641.10,
               ["ford-ranger-xls", "tyt-hilux-srv", "tyt-hilux-sr"], 151619, None),
    "anderson": ("hy-hb20s-comfortplus", 128990.0,
                 ["hy-hb20s-comfortplus", "hy-hb20-platinum", "vw-polo-sense"], 37957, 2674),
    # Round 17, item 4: the Sense demotion now applies to CNPJ buyers whose
    # trade-in is a category above (City sedan -> T-Cross Sense), so the City EX
    # is the live #1 (R$ 138.400); the _top3 below is still the round-16 live
    # order — the post-change live top 3 is recorded in the round-17 live
    # verification, not predicted here.
    "fernanda": ("honda-city-ex", 138400.0,
                 ["vw-tcross-sense", "honda-city-ex", "honda-city-exl"], 86470, 486),
    "ricardo": ("tyt-ccross-xrx-hev", 199173.10,
                ["tyt-ccross-xrx-hev", "tyt-corolla-altis-hev", "tyt-corolla-gli-hev"], 125063, None),
    "marcos": ("byd-king-gl", 147990.0,
               ["byd-king-gl", "tyt-yaris-cross-xre-hev", "byd-songpro-gl"], 104543, None),
    "jose": ("honda-city-ex", 138400.0,
             ["honda-city-ex", "honda-city-exl", "vw-tcross-sense"], 90256, None),
    "bianca": ("vw-tcross-sense", 119990.0,
               ["vw-tcross-sense", "gm-onix-turbo-at-eco", "vw-polo-sense"], 46053, 1918),
    "josefa": ("hy-hb20-comfort", 96140.0,
               ["hy-hb20-comfort", "citroen-c3-live", "rn-kwid-zen"], 40586, 1360),
    # Round 17, item 3: with comb="eletrificado" the Yaris Cross XRE Hybrid is the
    # live #1 (R$ 172.390, inside his R$ 175 mil ceiling); the _top3/_trade/_parc
    # below are still the round-16 live values — the post-change live top 3 is
    # recorded in the round-17 live verification, not predicted here.
    "eduardo": ("tyt-yaris-cross-xre-hev", 172390.0,
                ["vw-tcross-sense", "gm-tracker-base", "chery-tiggo5x-sport"], 63580, 748),
    "cicero": ("vw-saveiro-robust", 115090.0,
               ["vw-saveiro-robust", "fiat-strada-endurance", "gm-montana-mt"], 44742, None),
    # Irene: live #1 was the Toro Endurance flex at 21,5% (R$ 131.480) — the
    # round-15 regression. Post-round-16 the flex is R$ 167.490 at vd 0 and
    # the Volcano diesel (18% documented, R$ 180.802) is the #1.
    "irene": ("fiat-toro-endurance", 167490.0,
              ["fiat-toro-endurance", "gm-montana-premier", "fiat-toro-freedom"], 67685, None),
    # Round 17, item 4: the Sense demotion now applies to CNPJ buyers whose
    # trade-in is a category above (Compass suvm -> every Sense version), so the
    # Tiggo 7 Sport is the live #1 (R$ 139.990); the _top3 below is still the
    # round-16 live order — the post-change live top 3 is recorded in the
    # round-17 live verification, not predicted here.
    "paulo": ("chery-tiggo7-sport", 139990.0,
              ["vw-tcross-sense", "ns-kicks-sense", "chery-tiggo7-sport"], 125088, None),
    "sonia": ("gm-onix-turbo-at", 95750.70,
              ["gm-onix-turbo-at", "gm-tracker-base", "nis-versa-sense"], None, 2238),
    "rafael": ("gm-onix-turbo-at", 111990.0,
               ["gm-onix-turbo-at", "hy-hb20-limited-tgdi", "fiat-argo-drive-cvt"], None, 2704),
    "joao": ("ford-ranger-xls", 274900.0,
             ["ford-ranger-xls", "gm-montana-lt", "gm-montana-premier"], 183707, 1967),
}

ECO_ID = "gm-onix-turbo-at-eco"

# Round-16 item 1: with Irene's typed 21,5%, these versions have NO documented
# range, so the typed % must not be applied to them at all (round-14 rule).
IRENE_UNDOCUMENTED = ["fiat-toro-endurance", "fiat-toro-freedom", "gm-montana-lt",
                      "gm-montana-premier", "ford-maverick-hybrid", "gwm-poer-p30"]
# Documented control: the Toro Volcano diesel has 18% published (round 15).
IRENE_DOCUMENTED = {"fiat-toro-volcano-diesel": 18.0, "fiat-toro-ultra-diesel": 18.0}

# Round-17 item 7 (anchor in the golden suite): the EXACT anchor car id per
# persona, or None when no preference is identifiable (Breno's fallback rule).
# Verified against the LIVE round-16 responses
# (~/workspace/carro-certo/rodada16_raw/*.json) and against the local probe
# (all 8 live anchors reproduce locally except Renata's — see below):
#   irene -> fiat-toro-volcano-diesel, joao -> tyt-hilux-sr,
#   cicero -> fiat-strada-endurance, valdir -> tyt-hilux-sr,
#   anderson -> gm-onixplus-lt, ricardo -> tyt-ccross-xrx-hev,
#   paulo -> jeep-compass-sport; null for camila, lucas, jose, bianca,
#   josefa, sonia, rafael.
# Round 18, item 1: anderson is the second local/live split (like Renata).
# Locally the best-ranked Uber Comfort car is the Onix Plus LT (the synthetic
# fixture buries the HB20S Limited at 29th — the same fixture split that makes
# his local #1 the Onix Turbo AT, see the module docstring) — so the LOCAL
# anchor stays gm-onixplus-lt, but it now anchors for the WORK reason (the
# work-car signal), not because it is the trade-in model: the same-model
# motivo is gone. Live the best-ranked Comfort car is the HB20S Limited
# (his live #1, 73), which is the round-18 anchor — asserted by the live
# test (tests/test_live_anchor.py), not here.
# Round 17, item 3: eduardo is no longer null — his payload now sends
# comb="eletrificado" (the wizard's fuel answer), so he anchors the Yaris
# Cross XRE Hybrid (tyt-yaris-cross-xre-hev), verified in the local probe:
# anchor motivos "É híbrido ou elétrico, como você pediu." + "Custa
# R$ 172.390 — dentro do seu teto de R$ 175.000.", alternatives Song Pro GL,
# Leap B10, Ora 5.
# Renata WAS the one local/live split (live anchor chery-tiggo8-pro, local
# gm-spin-premier) until round 18, item 8: without a declared preference the
# three 7-seat cars tie at 45 anchor points (7 seats +25, body +10, seats +5,
# budget +5; no documented vd for any of them) and the tie breaks on ranking
# score — live the Tiggo (91) beat her Spin (89). Round 18 sent her chosen
# Spin in the payload's "car" field; round 19, item 4 moved the declaration
# to the profile field (p.preferencia, the +40 preference signal), so the
# Spin anchors locally AND live from the profile alone; the live id is
# pinned in tests/test_live_anchor.py, the local id here.
# Fernanda and Marcos are NOT in this map: their live anchors are the two
# round-16 misfires (Kicks Sense / Tucson) and are pinned as strict-xfail
# targets below, so the suite stays green until items 1-2 fix them.
ANCHOR_EXPECTED = {
    "camila": None,
    "lucas": None,
    "renata": "gm-spin-premier",  # round 19, item 4: declared in the profile (p.preferencia) — live too (was chery-tiggo8-pro before round 18)
    "valdir": "tyt-hilux-sr",
    # Round 18, item 1 — LOCAL id (see the comment above): the best-ranked
    # Comfort car locally is the Onix Plus LT; live it is the HB20S Limited
    # (hy-hb20s-comfortplus), asserted by tests/test_live_anchor.py.
    "anderson": "gm-onixplus-lt",
    "ricardo": "tyt-ccross-xrx-hev",
    "jose": None,
    "bianca": None,
    "josefa": None,
    "eduardo": "jaecoo-5-comfort",  # round 37: Jaecoo 5 corrected to HEV takes the anchor (was tyt-yaris-cross-xre-hev, round 17 item 3)
    "cicero": "fiat-strada-endurance",
    "irene": "fiat-toro-volcano-diesel",
    "paulo": "jeep-compass-sport",
    "sonia": None,
    "rafael": None,
    "joao": "tyt-hilux-sr",
}
# Live round-16 anchors for reference (rodada16_raw/*.json). Identical to
# ANCHOR_EXPECTED except the two misfires (fernanda ns-kicks-sense, marcos
# hy-tucson-gls). Renata's round-16 live anchor was chery-tiggo8-pro; since
# round 18, item 8 her payload sends the chosen Spin, so her live anchor is
# gm-spin-premier too (pinned in tests/test_live_anchor.py).
ANCHOR_LIVE = dict(ANCHOR_EXPECTED,
                   fernanda="ns-kicks-sense", marcos="hy-tucson-gls")
ANCHOR_KEYS = ("anchor", "ancora", "carro_buscado", "preferred_car", "destaque")
_MISSING = object()


@pytest.fixture(scope="module")
def responses():
    """One simulate per persona (+ one no-preference probe) on the test DB."""
    out = {}
    with TestClient(app):
        for slug, _new, prof, trade in PERSONAS:
            out[slug] = simulate({"p": prof, "car": CHOSEN.get(slug), "u": trade, "f": F,
                                  "c": C, "q": None, "comparar": []})
        out["__no_preference__"] = simulate(
            {"p": {"uf": "SP"}, "u": {"tem": False}, "f": {"prazo": 48},
             "car": None, "c": C, "q": None, "comparar": []})
        # Round 19, item 4 probe: Renata WITHOUT the profile preference but
        # WITH the chosen car — the round-18 path must keep working exactly
        # as before (anchor = Spin Premier, motivo "Você escolheu este carro.").
        _prof_sem_pref = {**PROF["renata"], "preferencia": None}
        out["__renata_chosen__"] = simulate(
            {"p": _prof_sem_pref, "car": "gm-spin-premier", "u": TRADE["renata"],
             "f": F, "c": C, "q": None, "comparar": []})
    return out


def _recs(resp):
    return resp["recs"]


def _by_id(resp):
    return {r["id"]: r for r in resp["recs"]}


def _is_sense(rec):
    return "sense" in rec["id"].lower()


# ---------- structural invariants: all 18 personas ----------

@pytest.mark.parametrize("slug", SLUGS)
def test_top10_scores_descending(responses, slug):
    """The top 10 are in descending displayed-score order (true live in round 15).

    Round 19, item 6 exception — Dr. Paulo ONLY: Breno's tier rule
    deliberately promotes the best car of his budget band (R$ 240 mil) over
    the cheap top-scorer, so his list is NOT score-ordered at the top by
    design: position 1 is the band winner and positions 2-10 stay
    descending, with the former #1 (the top score) sitting right below as
    the "Super oferta". See test_paulo_tier_rule_promotes_band_winner.
    """
    scores = [r["score"] for r in _recs(responses[slug])[:10]]
    if slug == "paulo":
        assert scores[1:] == sorted(scores[1:], reverse=True), (slug, scores)
        return
    assert scores == sorted(scores, reverse=True), (slug, scores)


@pytest.mark.parametrize("slug", SLUGS)
def test_finance_principal_matches_number_one_card(responses, slug):
    """The financing principal is the #1 card's effective price (one price, not two)."""
    r = responses[slug]
    assert r["finance"]["P"] == pytest.approx(_recs(r)[0]["preco_efetivo"])
    # car=None: the chosen car is the #1. Renata (round 19, item 4) declares
    # her Spin in the profile (p.preferencia) and also sends car=None — the
    # Spin Premier IS her local #1, so this holds for her too.
    assert r["car"]["id"] == _recs(r)[0]["id"]


@pytest.mark.parametrize("slug", SLUGS)
def test_live_number_one_car_effective_price(responses, slug):
    """The live #1 car's effective price, wherever it ranks locally (±5%).

    Rank-independent on purpose: the synthetic fixture reorders the ranking
    for 6 personas (see the module docstring), but price x (1 - vd%) does not
    depend on listings. Irene's expectation is the post-round-16 value
    (R$ 167.490 at vd 0), so this FAILS on 18c6678 for Irene only.
    """
    live1, eff, _top3, _trade, _parc = EXPECTED[slug]
    if slug == "anderson":
        # Round 42: his recorded live #1 (HB20S Limited) was discontinued in
        # Dec/2026 and left the new-car catalog, so it can no longer appear
        # in any ranking. The successor live #1 is measured by the round-42
        # post-push live run and EXPECTED is re-pinned then; here we pin
        # the removal itself.
        assert live1 not in _by_id(responses[slug])
        return
    rec = _by_id(responses[slug]).get(live1)
    assert rec is not None, f"{slug}: live #1 {live1} missing from local ranking"
    assert rec["preco_efetivo"] == pytest.approx(eff, rel=0.05), slug


@pytest.mark.parametrize("slug", WITH_TRADE)
def test_tradein_values(responses, slug):
    """Every trade-in values: market > 0 and the three channels present and sane.

    Live medians (EXPECTED, e.g. Irene's Strada 2016 R$ 67.685) are live-only:
    the synthetic regression-mode values differ by up to ~35%, so only
    presence and channel sanity are asserted here.
    """
    used = responses[slug].get("used")
    assert used is not None, f"{slug}: no trade-in valuation at all"
    mv = used.get("market_value")
    assert mv and mv > 0, f"{slug}: market_value={mv}"
    ch = used.get("channels") or {}
    assert {"private_sale", "dealer_tradein", "instant_buyer"} <= set(ch), (slug, ch.keys())
    troca = (ch["dealer_tradein"] or {}).get("value")
    instant = (ch["instant_buyer"] or {}).get("value")
    assert troca and 0 < troca < mv, (slug, troca, mv)
    assert instant and 0 < instant < mv, (slug, instant, mv)
    assert troca > instant, (slug, troca, instant)  # trade-in beats instant sale


# ---------- GUARD 1 (round-16 item 1): Irene's typed % ----------

def test_irene_undocumented_models_get_zero_discount(responses):
    """Irene typed 21,5%: models with no documented range must get vd 0.

    Round 15 applied the typed % to every undocumented model (Toro Endurance
    flex at R$ 131.480 — a price no dealer offers; "21,5" appeared 44 times
    in the response). Round 16 item 1 restores the round-14 rule: typed %
    only where a documented range exists, 0% otherwise. FAILS on 18c6678
    (every model below shows 21,5%).
    """
    st = {"p": dict(PROF["irene"]), "f": dict(F), "_vd_all": True}
    for cid in IRENE_UNDOCUMENTED:
        car = pricing.car_by_id(cid)
        assert pricing.vd_documented(car, st) is None, cid
        assert pricing.vd_detail(car, st)["pct"] == 0, cid
        assert pricing.vd_pct(car, st) == 0, cid
    # the same, on the ranking cards of the simulate response
    by_id = _by_id(responses["irene"])
    for cid in IRENE_UNDOCUMENTED:
        assert (by_id[cid].get("vd") or {}).get("pct") == 0, cid
        assert by_id[cid]["preco_efetivo"] == pytest.approx(by_id[cid]["price"]), cid
    # documented control: the Toro Volcano diesel keeps its published 18%
    for cid, pct in IRENE_DOCUMENTED.items():
        car = pricing.car_by_id(cid)
        assert pricing.vd_detail(car, st)["pct"] == pytest.approx(pct), cid
        assert (by_id[cid].get("vd") or {}).get("pct") == pytest.approx(pct), cid


def test_irene_215_mentions_scoped_to_chosen_car(responses):
    """Round 18, item 10 — GUARD: the "21,5" mention count in Irene's whole
    response must not creep back unseen. It was 44 in round 15, 8 in round
    16 and 11 in round 17: the 3 new round-17 mentions were the round-17
    referencia rótulos on three Strada cards (the nearest published range
    is the Endurance's 21,5% — her typed number, repeated on cards where
    no discount applies), on top of the typed-% aviso then carried by 5
    non-chosen documented cards. After the phase-4 scoping (aviso only on
    the chosen car's card; a referencia equal to the typed % not shown),
    "21,5" appears exactly 3 times: the chosen car's card, its anchor
    copy and the CNPJ block. Any new leak anywhere in the response fails
    this test."""
    import json as _json
    assert _json.dumps(responses["irene"], ensure_ascii=False).count("21,5") == 3


def test_irene_number_one_is_volcano_diesel(responses):
    """Irene's #1 must be the Toro Volcano diesel she came for (round 14: #1).

    With the flex at full price the diesel — the car of her diesel-vs-flex
    question — leads again. FAILS on 18c6678 (#1 is the Toro Endurance flex).
    """
    assert _recs(responses["irene"])[0]["id"] == "fiat-toro-volcano-diesel"


# ---------- GUARD 2 (round-16 item 2): Sense must not lead for retail PF ----------

@pytest.mark.parametrize("slug", ["camila", "bianca", "eduardo"])
def test_sense_never_leads_retail_pf(responses, slug):
    """A Sense (fleet/PcD) version must not be #1 for a retail PF buyer.

    Round 15: T-Cross Sense was #1 for Camila, Bianca and Eduardo with only
    a warning on the card. FAILS on 18c6678.
    """
    recs = _recs(responses[slug])
    assert not _is_sense(recs[0]), (slug, recs[0]["id"])
    # the Sense version still exists in the catalogue — it is demoted, not deleted
    assert any(_is_sense(r) for r in recs), slug


def test_paulo_cnpj_sense_no_longer_leads(responses):
    """Round 17, item 4 — DECISION (Breno approved the round-16 list): the
    Sense demotion now also applies to CNPJ buyers whose trade-in is a
    category above the Sense version. Dr. Paulo buys as CNPJ (Lucro Presumido)
    and trades a Compass (suvm, rank 3) — a category above every Sense version
    — so his #1 must no longer be a Sense: the T-Cross Sense (87) drops ~8
    points and the Kardian Techno (85) leads locally; live the Tiggo 7 Sport
    (86) leads. This REPLACES test_paulo_cnpj_sense_unchanged, which asserted
    the opposite (Paulo's Sense #1 as legitimate for CNPJ) — that was the
    round-16 position, and item 4 deliberately reverses it for
    trade-in-above buyers. The Sense versions still exist in the catalogue —
    demoted, not deleted.
    """
    recs = _recs(responses["paulo"])
    assert not _is_sense(recs[0]), (recs[0]["id"], "Paulo is CNPJ with a Compass trade-in: Sense must not lead")
    assert any(_is_sense(r) for r in recs), "paulo"


def test_fernanda_tcross_sense_demoted_below_city(responses):
    """Round 17, item 4 — Fernanda buys as CNPJ (Simples) and trades a City
    sedan (rank 2, R$ 135 mil reference new price): the T-Cross Sense
    (R$ 119.990, rank 2, cheaper) is a category below it, so it must be
    demoted below the City EX — live it falls from #1 (91) to ~82 and the
    City EX (90) leads. Her LOCAL #1 stays the Virtus Sense AT (90): same
    size class and nearly the same price as her City (R$ 135.690 vs R$ 135.000
    reference), so the rule correctly does not demote it — and live the
    Virtus Sense AT is 11th (85), so the live #1 becomes the City EX. The
    live check lands in the round-17 live run; this test pins the demotion
    itself (T-Cross Sense below the City EX locally).
    """
    by_id = _by_id(responses["fernanda"])
    assert by_id["vw-tcross-sense"]["score"] < by_id["honda-city-ex"]["score"], (
        "fernanda", by_id["vw-tcross-sense"]["score"], by_id["honda-city-ex"]["score"])
    assert any(_is_sense(r) for r in _recs(responses["fernanda"])), "fernanda"


# ---------- GUARD 3 (round-16 item 8): Onix ECO (ethanol-only) ----------

@pytest.mark.parametrize("slug", ["lucas", "bianca"])
def test_onix_eco_not_in_top5(responses, slug):
    """The Onix ECO (só etanol) must not be in the top 5 for Lucas/Bianca.

    Round 15: 5th for Lucas (first car), 2nd for Bianca, with no warning
    that it only takes ethanol. FAILS on 18c6678 (3rd for both locally).
    """
    top5 = [r["id"] for r in _recs(responses[slug])[:5]]
    assert ECO_ID not in top5, (slug, top5)


# ---------- Sônia (PcD) and João (Norte) ----------

def test_sonia_pcd_exemption_and_guide(responses):
    """Sônia (PcD): exemption and process guide present; Versa Sense unchanged.

    Live: Onix R$ 111.990 -> R$ 95.750,70 exempt; Versa Sense R$ 103.190,70;
    pcd_guia mentions Sisen. (Her #1 is the Onix, not the Versa — the Versa
    numbers, not its rank, are pinned here.)
    """
    r = responses["sonia"]
    assert r["car"]["pcd"]["elegivel"] is True
    by_id = _by_id(r)
    assert by_id["gm-onix-turbo-at"]["preco_efetivo"] == pytest.approx(95750.70, rel=0.01)
    versa = by_id["nis-versa-sense"]
    assert versa["preco_efetivo"] == pytest.approx(103190.70, rel=0.01)
    g = r.get("pcd_guia")
    assert g is not None
    text = " ".join(s["lead"] + " " + s["texto"] for s in g["passos"])
    assert "Sisen" in text and "3 anos sem vender" in text and "120 mil" in text


def test_joao_ranger_top10_hilux_top15_and_freight(responses):
    """João (Manaus): Ranger near the top, Hilux kept in front of him, freight present.

    Live the Ranger is #1 and the Hilux 13th; locally the synthetic medians
    put the Ranger 6th and the Hilux 13th, so the local bar was top 10 /
    top 15 (the live top 3 is live-only — see the module docstring). Freight is
    asserted present and positive only: live R$ 6.800, local table R$ 6.400.

    Round 41 (2026-12-23): the Hilux top-15 ranking pin is retired. With the
    plan anchored on the trade-in value (D1), João's down payment drops by
    the private x trade-in gap (locally R$ 175.338 -> R$ 155.992) and the
    Hilux SR's installment no longer fits any term (48x R$ 4.048 vs his
    R$ 3.000 limit; at the old anchor 60x fit exactly), so the ranking
    buries it (local position ~140, score 29 — gate in docs/rodada41.md).
    What round 41 must preserve is the Hilux in front of him through the
    anchor (his declared-preference car), which does not move.
    """
    r = responses["joao"]
    ids = [x["id"] for x in _recs(r)]
    assert ids.index("ford-ranger-xls") < 10, ids[:10]
    assert (r.get("ancora") or {}).get("id") == "tyt-hilux-sr"
    frete = r.get("frete") or {}
    assert frete.get("valor") and frete["valor"] > 0, frete
    cs = r.get("comprar_sp") or {}
    assert cs.get("frete_sp") and cs["frete_sp"] > 0, cs


# ---------- ANCHOR (round-16 item 11) ----------

def _anchor_id(resp):
    """The anchor car id from the response, _MISSING when the feature is absent.

    The merged item-11 code names the field; accept the plausible names so
    the test works whichever one it is. A present-but-null anchor returns None
    (feature present, no anchor for this buyer) — that is a real answer, not a skip.
    """
    for key in ANCHOR_KEYS:
        if key not in resp:
            continue
        v = resp[key]
        if v is None:
            return None
        if isinstance(v, str):
            return v
        if isinstance(v, dict):
            for ck in ("id", "car_id", "carro", "car"):
                if v.get(ck):
                    return v[ck]
            return None
        return None
    # maybe the anchor rides on the #1 card itself
    rec0 = (_recs(resp) or [{}])[0]
    if rec0.get("anchor") or rec0.get("ancora"):
        v = rec0.get("anchor") or rec0.get("ancora")
        return v if isinstance(v, str) else v.get("id")
    return _MISSING


@pytest.mark.parametrize("slug", [s for s in SLUGS if s in ANCHOR_EXPECTED])
def test_anchor_exact_per_persona(responses, slug):
    """Round-17 item 7: the anchor is exactly the car the buyer came for,
    or null when no preference is identifiable (Breno's fallback rule).

    Covers the 16 personas whose live anchor is correct; the two round-16
    misfires (Fernanda, Marcos) are NOT covered here — they are strict-xfail
    targets below, so this test stays green until items 1-2 fix them.

    SKIPS if the anchor field is absent from the response (the feature did
    not exist before round 16). Where an anchor exists, the response must
    also carry 2-3 alternatives ("vale olhar também") — and no alternatives
    when there is no anchor.
    """
    anchor = _anchor_id(responses[slug])
    if anchor is _MISSING:
        pytest.skip("anchor feature not present in this build (round-16 item 11 not merged)")
    expected = ANCHOR_EXPECTED[slug]
    assert anchor == expected, (slug, anchor, expected)
    alts = responses[slug].get("alternativas") or []
    if expected is None:
        assert alts == [], (slug, "no anchor but alternatives present", alts)
    else:
        assert 2 <= len(alts) <= 3, (slug, "alternatives", len(alts))
        alt_ids = [a.get("id") if isinstance(a, dict) else a for a in alts]
        assert expected not in alt_ids, (slug, "anchor listed as its own alternative")


# ---------- Round-17 phase C: no #1 flips other than the intended ones ----------
# LOCAL fixture #1s (not live #1s — the synthetic medians reorder 6 personas,
# see the module docstring), pinned as a regression guard for phase C. Exactly
# TWO change against the pre-phase-C local baseline, both intended:
#   eduardo rn-kardian-techno -> tyt-yaris-cross-xre-hev (item 3: comb="eletrificado")
#   paulo   vw-tcross-sense -> rn-kardian-techno (item 4: Sense demoted for CNPJ
#           with a trade-in a category above)
# Fernanda's LOCAL #1 does NOT change (vw-virtus-sense-at — same size class and
# nearly the same price as her City, so the rule correctly does not demote it);
# her LIVE #1 flips T-Cross Sense -> City EX, verified in the live run.
# Every other local #1 is unchanged by phase C.
# Round 19, item 6 adds ONE more intended change, Breno's tier rule:
#   paulo   rn-kardian-techno -> tyt-ccross-xre (the best score inside the
#           [80%, 105%] band of his declared R$ 240 mil; live the band winner
#           is the Corolla Cross XRX Hybrid, R$ 223.790 — the fixture's
#           medians score the XRE higher locally). The Kardian stays #2 as
#           the "Super oferta". No other persona fires: Marcos's #1 is his
#           own anchor (never demoted) and Ricardo is at 75% of his tier,
#           above the 65% trigger — both pinned below.
# Round 37 (2026-12-17, Breno authorized the pin updates when he approved
# publishing the data expansion): the +21 catalogue versions (187 -> 208)
# move the catalogue-relative score components, flipping four local #1s:
#   renata   gm-spin-premier -> jeep-commander-longitude
#   fernanda vw-virtus-sense-at -> honda-city-ex (her LOCAL #1 now follows
#            the live one; the round-17 note above no longer holds locally)
#   bianca   hy-hb20-limited-tgdi -> gm-tracker-base
#   eduardo  tyt-yaris-cross-xre-hev -> jaecoo-5-comfort — this one is NOT
#            from the +21 versions: it is the Jaecoo 5 fuel correction
#            (ICE -> HEV, Breno's order in the same round) putting the
#            Jaecoo 5 itself at the top of his eletrificado ranking.
# Round 42 (2026-12-23, Breno's decision): the 12 discontinued/suspended
# versions leave the offered catalog (208 -> 196), moving the same
# catalogue-relative components again and flipping three local #1s:
#   anderson gm-onix-turbo-at -> byd-dolphinmini-gl (65 -> the Dolphin
#            Mini GL leads at 79 in the gate replay; his anchor — the
#            Onix Plus LT — does not move, and neither does his trade-in)
#   fernanda honda-city-ex -> vw-virtus-sense-at (90 -> 89; the City EX
#            drops to #2 — the reverse of the round-37 flip)
#   joao     gm-montana-lt -> fiat-toro-endurance (both at 83 in the
#            gate replay; the Montana LT drops to #3, behind the Toro
#            Freedom; his declared-preference anchor, the Hilux SR,
#            does not move)
# No anchor moved for any persona (gate replay pre x post, canonical
# state); valuations had zero diffs. See docs/rodada42.md.
LOCAL_NUMBER_ONE = {
    "camila": "gm-tracker-base",
    "lucas": "hy-hb20-comfort",
    "renata": "jeep-commander-longitude",
    "valdir": "ford-ranger-xls",
    "anderson": "byd-dolphinmini-gl",  # round 42 (was gm-onix-turbo-at)
    "fernanda": "vw-virtus-sense-at",  # round 42 (was honda-city-ex)
    "ricardo": "tyt-ccross-xrx-hev",
    "marcos": "byd-king-gl",
    "jose": "honda-city-ex",
    "bianca": "gm-tracker-base",
    "josefa": "rn-kwid-zen",
    "eduardo": "jaecoo-5-comfort",
    "cicero": "vw-saveiro-robust",
    "irene": "fiat-toro-volcano-diesel",
    "paulo": "tyt-ccross-xre",  # round 19, item 6: tier rule (was rn-kardian-techno)
    "sonia": "vw-tcross-sense",
    "rafael": "gm-onix-turbo-at-eco",
    "joao": "fiat-toro-endurance",  # round 42 (was gm-montana-lt)
}


@pytest.mark.parametrize("slug", SLUGS)
def test_local_number_one_unchanged_except_intended(responses, slug):
    """Round-17 phase C regression gate (Breno: "cuidado para não ter
    regressões"): no persona's LOCAL #1 may flip other than the two intended
    changes — Eduardo (item 3, hybrid reaches the payload) and Paulo
    (item 4, Sense demoted for CNPJ with a trade-in a category above).
    Fernanda's local #1 is pinned unchanged (see LOCAL_NUMBER_ONE); her live
    #1 flip is a live check, not a local one."""
    assert _recs(responses[slug])[0]["id"] == LOCAL_NUMBER_ONE[slug], slug


# ---------- Round-17 items 1-2: the two round-16 anchor misfires ----------
# These pin the CORRECT anchor. They were strict-xfail targets until items 1-2
# landed (round 17, phase B): the fuel gate on the same-model bonus (item 1)
# and the normalised family/model match (item 2) turn them green; the xfail
# markers were removed with the fix, so a regression here fails the suite.

def test_fernanda_anchor_must_be_city_ex(responses):
    """Fernanda asked for the City (she owns a City 2019) and the anchor must
    be the City EX — today it is the Kicks Sense, because the trade-in family
    is `City` while the rec is `City Sedan`, so the +40 same-model signal
    never fires and the Kicks anchors on its documented discount alone.
    With the car explicitly chosen (fernanda_city_chosen.json, round 16) the
    anchor IS the City EX, so the mechanism works — only the name matching
    fails. Item 2 normalises the match; this test pins the result. Locally
    the City EX (score 89) also outranks the EXL (88), so the anchor
    tie-break picks the EX once the +40 fires for both."""
    anchor = _anchor_id(responses["fernanda"])
    assert anchor is not _MISSING
    assert anchor == "honda-city-ex", anchor


def test_marcos_anchor_must_not_be_combustion(responses):
    """Marcos declared comb='eletrificado' (first EV) and the anchor must not
    be a combustion car — today it is the Tucson he owns (fuel 'ice', 107th
    locally, score 35), because the +40 same-model signal beats the +25 fuel
    signal without checking the fuel. Choice of assertion: the anchor is None
    OR its fuel is hev/phev/ev. Item 1 makes the same-model bonus conditional
    on the fuel matching the declared comb, so after the fix the anchor is an
    electrified car (the King GL tops the electrified ranking); None is also
    accepted because a stricter fix could leave him anchorless rather than
    anchoring the wrong fuel — either way the first card no longer contradicts
    his ficha. The fuel values are the rec's own `fuel` field (hev/phev/ev),
    the same values the anchor's fuel_ok() checks."""
    anchor = _anchor_id(responses["marcos"])
    assert anchor is not _MISSING
    assert anchor is None or _by_id(responses["marcos"])[anchor]["fuel"] in ("hev", "phev", "ev"), anchor


def test_eduardo_anchor_is_jaecoo5_hev(responses):
    """Round 17, item 3 gave Eduardo the Yaris Cross XRE Hybrid as anchor
    (comb="eletrificado" in the payload; the hybrid inside his R$ 175 mil
    ceiling). Round 37 (2026-12-17): the Jaecoo 5 — sold in Brazil as
    HEV-only but catalogued as ICE — was corrected to HEV on Breno's order,
    and the Jaecoo 5 Comfort (R$ 154.990, inside the ceiling) now out-scores
    the Yaris Cross in his eletrificado ranking, taking BOTH the #1 and the
    anchor. The Yaris Cross XRE Hybrid stays #3. This replaces
    test_eduardo_anchor_is_yaris_cross_hybrid. The anchor's 2-3 alternatives
    are asserted by test_anchor_exact_per_persona via ANCHOR_EXPECTED.
    """
    anchor = _anchor_id(responses["eduardo"])
    if anchor is _MISSING:
        pytest.skip("anchor feature not present in this build (round-16 item 11 not merged)")
    assert anchor == "jaecoo-5-comfort", anchor


def test_renata_anchor_is_the_spin_she_declared(responses):
    """Round 19, item 4: Renata's anchor is the Spin Premier — the car she
    asks about — now that her declared preference reaches the payload as a
    PROFILE field (p.preferencia), end to end (wizard -> payload ->
    simulate), with car=None. Round 18 (item 8) had put the same
    declaration in the "car" field (the chosen car); before that, her
    payload sent neither and the anchor tie among the 7-seat cars broke on
    ranking score: live the Tiggo 8 Pro (91) anchored and her Spin (89)
    was only an alternative. The ranking itself is NOT reordered: locally
    the Spin Premier is also her #1 (synthetic fixture), live the Tiggo
    stays #1 and becomes the rational alternative — the live anchor is
    pinned in tests/test_live_anchor.py. This REPLACES
    test_renata_anchor_is_the_spin_she_chose (round 18), which pinned the
    chosen-car route for the same declaration.
    """
    anchor = _anchor_id(responses["renata"])
    if anchor is _MISSING:
        pytest.skip("anchor feature not present in this build (round-16 item 11 not merged)")
    assert anchor == "gm-spin-premier", anchor
    a = responses["renata"]["ancora"]
    assert "declarou no seu perfil" in (a.get("motivo") or ""), a.get("motivos")
    alt_ids = [x.get("id") if isinstance(x, dict) else x
               for x in responses["renata"].get("alternativas") or []]
    assert "gm-spin-premier" not in alt_ids, alt_ids


def test_renata_chosen_car_path_still_works(responses):
    """Round 19, item 4 guard: the chosen-car field ("car") must keep
    working exactly as in round 18 — the same Renata profile WITHOUT
    p.preferencia but WITH car="gm-spin-premier" anchors the Spin Premier
    with the chosen-car motivo, unchanged."""
    r = responses["__renata_chosen__"]
    a = r.get("ancora") or {}
    assert a.get("id") == "gm-spin-premier", a.get("id")
    assert "Você escolheu este carro." in (a.get("motivos") or []), a.get("motivos")


def test_anchor_null_without_preference(responses):
    """Item 11: with no identifiable preference there is no anchor (ranking as-is)."""
    anchor = _anchor_id(responses["__no_preference__"])
    if anchor is _MISSING:
        pytest.skip("anchor feature not present in this build (round-16 item 11 not merged)")
    assert anchor is None, anchor


# ---------- Nearest-dealership rule (regra-rede-mais-proxima §9.2) ----------
# The distance cut is the only network component in the score. Anchors are
# asserted unchanged above (test_anchor_exact_per_persona and the misfire
# tests); the local #1s are asserted unchanged by
# test_local_number_one_unchanged_except_intended. What this section pins is
# the DISTANCE behaviour itself, from the collected store base
# (data/dealer_stores.csv, official locators, dez/2026):
#
# * João (Manaus/AM): Ford (América) and Toyota (Toyolex) each have exactly
#   one store in Manaus — 0 km class, no cut on any Ford/Toyota car. BYD and
#   Chevrolet get no cut either, for the opposite reason: their store bases
#   are incomplete/absent (sem_dados), so the demerit must NOT fire.
# * Valdir (Sorriso/MT): the spec's §9.2 estimate said Ford would lose 4
#   points (nearest store Sinop, ~70 km) — that estimate used the OLD count
#   of 5 Ford stores in MT. The official Ford locator lists SIX, including
#   Disbrava Sorriso, in Sorriso itself: Ford is 0 km and there is NO cut.
#   Toyota (Rodobens) also has a store in Sorriso. The expectation below is
#   written from the locator data, not from the spec's estimate.
# * Josefa (Caruaru/PE): several complete-base brands have no store near
#   Caruaru (their nearest is Recife, ~130 km), so the cut MUST fire
#   somewhere in her ranking — the demerit is real, not decorative.

def _distance_cuts(resp, brand=None):
    """The distance-cut adjustments of a response's recs: [(car_id, pontos)]."""
    out = []
    for r in resp["recs"]:
        if brand and r["brand"] != brand:
            continue
        for a in r["explain"]["adjustments"]:
            if a["motivo"].startswith("A concessionária ") and "mais próxima fica a" in a["motivo"]:
                out.append((r["id"], a["pontos"]))
    return out


@pytest.mark.parametrize("brand", ["Ford", "Toyota", "BYD", "Chevrolet"])
def test_joao_no_distance_cut_for_manaus_or_unbased_brands(responses, brand):
    """João (Manaus): Ford/Toyota have a store in his city (no cut);
    Chevrolet has no complete store base (no cut either — sem_dados).
    Rodada 40: BYD's base became complete AND has stores in Manaus, so
    BYD moved to the in-city branch — the invariant (no distance cut for
    João) is unchanged, only the mechanism changed."""
    assert _distance_cuts(responses["joao"], brand) == [], brand
    mp = responses["joao"]["rede"][brand]["mais_proxima"]
    if brand in ("Ford", "Toyota", "BYD"):
        assert mp["sem_dados"] is False and mp["distancia_km"] <= 50, (brand, mp)
        assert mp["cidade"] == "Manaus", (brand, mp)
    else:
        assert mp["sem_dados"] is True and mp["distancia_km"] is None, (brand, mp)


@pytest.mark.parametrize("brand", ["Ford", "Toyota"])
def test_valdir_no_distance_cut_sorriso_has_both_stores(responses, brand):
    """Valdir (Sorriso/MT): Ford (Disbrava Sorriso) and Toyota (Rodobens
    Sorriso) have stores IN Sorriso — no distance cut, correcting the spec's
    §9.2 estimate of Ford −4 (Sinop), which predates the locator collection."""
    assert _distance_cuts(responses["valdir"], brand) == [], brand
    mp = responses["valdir"]["rede"][brand]["mais_proxima"]
    assert mp["sem_dados"] is False and mp["distancia_km"] <= 50, (brand, mp)
    assert mp["cidade"] == "Sorriso", (brand, mp)


def test_josefa_distance_cut_fires_somewhere(responses):
    """Josefa (Caruaru/PE): at least one car in her ranking takes the distance
    cut (nearest store of some complete-base brand is Recife, ~130 km away),
    with negative points — the demerit fires where the network is really far."""
    cuts = _distance_cuts(responses["josefa"])
    assert cuts, "no distance cut anywhere in Josefa's ranking"
    # No cut may ever ADD points; cars already at the bottom of the curve can
    # show 0 (the x0.85 moves their curved score by less than half a point),
    # but the demerit must cost real points somewhere in the ranking.
    assert all(pontos <= 0 for _cid, pontos in cuts), cuts
    assert any(pontos < 0 for _cid, pontos in cuts), cuts


# ---------- Round 19 ----------

@pytest.mark.parametrize("slug", SLUGS)
def test_nao_cabe_invariant(responses, slug):
    """Item 1a: a card carries the "não cabe em nenhum prazo" line EXACTLY
    when the car fits no term within the buyer's limit — a limit was stated,
    there is something to finance, and even 72x does not fit (prazo_cabe
    None with parc_72x set). prazo_cabe == 0 (cash covers it) never counts."""
    for r in _recs(responses[slug]):
        esperado = r.get("prazo_cabe") is None and r.get("parc_72x") is not None
        assert (r.get("nao_cabe") is not None) == esperado, (slug, r["id"])


def test_rafael_tem_carro_que_nao_cabe_em_nenhum_prazo(responses):
    """Item 1a: Rafael (limite R$ 2.200) has cars that fit no term — his
    live #2, the Tracker, is one (72x R$ 2.232) — and each such card names
    the 72x installment that passes his limit."""
    sem = [r for r in _recs(responses["rafael"]) if r.get("nao_cabe")]
    assert sem, "nenhum carro com a linha 'não cabe em nenhum prazo' para o Rafael"
    for r in sem:
        assert r["parc_72x"] > 2200, (r["id"], r["parc_72x"])
        assert "Não cabe em nenhum prazo" in r["nao_cabe"], r["nao_cabe"]


@pytest.mark.parametrize("slug", SLUGS)
def test_orc_contexto_so_no_primeiro(responses, slug):
    """Item 1b: the budget-context line belongs to the #1 card only — no
    other card in any ranking may carry it."""
    for r in _recs(responses[slug])[1:]:
        assert not r.get("orc_contexto"), (slug, r["id"])


def test_lucas_top6_assinatura_rotulada(responses):
    """Item 2: on each of Lucas's top-6 cards the subscription block either
    carries an OFFICIAL fee (mensalidade set) or a clearly-labelled
    ESTIMATE (estimativa_mensalidade set) — never an unlabelled number and
    never an invented official price. His Peugeot 208 has no official quote
    in either published source (Unidas Livre has no Peugeot at all; VW
    Sign&Drive is VW-only), so wherever the 208 ranks it must show the
    estimate label."""
    for r in _recs(responses["lucas"])[:6]:
        a = r.get("assinatura")
        assert a is not None, r["id"]
        if a["oficial"]:
            assert a["mensalidade"], (r["id"], a)
            assert a["estimativa_mensalidade"] is None, (r["id"], a)
        else:
            assert a["mensalidade"] is None, (r["id"], a)
            assert a["estimativa_mensalidade"] and a["estimativa_mensalidade"] > 0, (r["id"], a)


def test_rafael_cabe_no_bolso_local_sem_sugestoes(responses):
    """Item 3 — the trigger side fires for Rafael locally (NONE of his
    first 3 distinct models fits any term), but the local fixture's
    offline rates leave NO other-body car fitting his R$ 2.200 either
    (the cheapest sedan, the Onix Plus LT, is R$ 2.593 in 72x locally),
    so the section correctly stays hidden here: a button with zero
    fitting suggestions would lie. Live the Onix Plus LT fits at 72x and
    the section appears with suggestions — pinned in
    tests/test_live_anchor.py (test_live_rafael_nao_cabe_e_cabe_no_bolso).
    The trigger/filter logic itself is pinned in tests/test_round19.py."""
    r = responses["rafael"]
    seen, podium = set(), []
    for x in _recs(r):
        k = (x["brand"], x["model"])
        if k in seen:
            continue
        seen.add(k)
        podium.append(x)
        if len(podium) == 3:
            break
    cabem = sum(1 for x in podium
                if x["body"] in ("hatch", "suv") and x.get("prazo_cabe") is not None)
    assert cabem < 3, cabem  # the trigger side fires
    assert not any(x["body"] not in ("hatch", "suv") and x.get("prazo_cabe") is not None
                   for x in _recs(r))  # but nothing outside his types fits locally
    assert r.get("cabe_no_bolso") is None


def test_lucas_sem_cabe_no_bolso(responses):
    """Item 3: Lucas's installment fits with slack — his first 3 distinct
    models (HB20 Comfort, Polo Track, Onix) all fit his R$ 2.000 limit at
    some term — so he must NOT see the "Cabe no bolso" button."""
    assert responses["lucas"].get("cabe_no_bolso") is None


def test_joao_anchor_explica_versao_de_entrada(responses):
    """Item 5: João's anchor card explains why the ENTRY version (Hilux SR)
    is shown — a tied sibling (SRV) scores the same or more (65/65 locally,
    68/67 live), so without the line the anchor reads as the "worse" car."""
    a = responses["joao"].get("ancora") or {}
    assert a.get("id") == "tyt-hilux-sr", a.get("id")
    assert a.get("versao_explicacao"), a
    assert "versão de entrada" in a["versao_explicacao"], a["versao_explicacao"]


def test_paulo_tier_rule_promotes_band_winner(responses):
    """Item 6 (Breno's decision): Paulo declares R$ 240 mil; a top-scorer far
    below the tier must NOT lead — the best car inside the [80%, 105%] band
    of the budget leads and the top-scorer stays visible as the
    "Super oferta" with its monthly saving.

    Round 37 (2026-12-17, Breno authorized the persona diffs): with the
    expanded catalogue, in the canonical local state (full suite — this
    module runs after test_depreciation's C10 ingest) Paulo's top-scorer
    IS the band winner: Corolla Cross XRE, nota 86, ahead of the Kardian
    Techno (85, the pre-round-37 local top-scorer at 54% of the tier).
    There is nothing to promote, so the rule does not fire locally and
    the XRE leads directly — the same leader the rule used to promote.
    Live the rule still fires for Paulo (production baseline: promovido
    Corolla Cross XRX Hybrid, super_oferta Tiggo 7 Sport) and stays
    guarded by tests/test_live_anchor.py; a partial-suite run on a fresh
    temp DB without the depreciation ingest reads yet another state
    (top-scorer Nivus Highline, rule fires) — the divergence is
    documented in docs/rodada37.md."""
    r = responses["paulo"]
    assert r.get("faixa_orcamento") is None
    top = _recs(r)[0]
    assert top["id"] == "tyt-ccross-xre", top["id"]
    assert top["score"] == 86, top["score"]
    assert 0.80 * 240000 <= top["price"] <= 1.05 * 240000, top["price"]
    assert not any(x.get("super_oferta") for x in _recs(r))


def test_ricardo_tier_rule_nao_dispara(responses):
    """Item 6 guard: Ricardo declares R$ 300 mil and his #1 (Corolla Cross
    XRX Hybrid, R$ 223.790) is at 75% of the tier — above the 65% trigger,
    NOT a large gap — so the rule must not fire for him."""
    r = responses["ricardo"]
    assert r.get("faixa_orcamento") is None
    assert _recs(r)[0]["id"] == "tyt-ccross-xrx-hev"
    assert not any(x.get("super_oferta") for x in _recs(r))


def test_marcos_tier_rule_nao_desbanca_ancora(responses):
    """Item 6 guard: Marcos's #1 (BYD King GL, R$ 147.990) is at 57% of his
    R$ 260 mil — inside the trigger band — BUT it is his own declared-
    preference anchor (first EV): the tier rule never demotes the buyer's
    anchor, so nothing fires and the King keeps leading."""
    r = responses["marcos"]
    assert r.get("faixa_orcamento") is None
    assert _recs(r)[0]["id"] == "byd-king-gl"
    assert not any(x.get("super_oferta") for x in _recs(r))
