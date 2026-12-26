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
  ROUND 42 SUPERSESSION: the HB20S was discontinued (Dec/2026) and removed
  from the new-car catalog; the two Anderson tests below now pin the
  removal instead of the HB20S anchor/#1.
* Renata (round 18, item 8; round 19, item 4): her Spin Premier is her
  declared preference. Round 18 sent it in the "car" field; round 19 made
  the preference a profile field (p.preferencia), so her payload now
  declares it in the profile with car=None. Locally the Spin is also her
  #1, but live the Tiggo 8 Pro leads the ranking — only live can prove
  the Spin anchors from the profile alone while the Tiggo stays #1 as
  the alternative. The chosen-car path is live-checked too (it must keep
  working exactly as in round 18).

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

_DEFAULT_CAR = object()

PROD_URL = os.environ.get(
    "CARROCERTO_PROD_URL", "https://carro-certo-production.up.railway.app")
LIVE = bool(os.environ.get("CARROCERTO_LIVE"))
pytestmark = pytest.mark.skipif(not LIVE, reason="live check: set CARROCERTO_LIVE=1")


def _simulate_live(slug, car=_DEFAULT_CAR, sem_preferencia=False):
    """POST one golden persona payload to production with curl; return the parsed JSON."""
    prof = dict(PROF[slug])
    if sem_preferencia:
        prof["preferencia"] = None
    state = {"p": prof, "car": CHOSEN.get(slug) if car is _DEFAULT_CAR else car,
             "u": dict(TRADE[slug]), "f": dict(F), "c": dict(C), "q": None, "comparar": []}
    cp = subprocess.run(
        ["curl", "-s", "-m", "180", "--retry", "2", "-X", "POST",
         PROD_URL + "/api/simulate", "-H", "Content-Type: application/json",
         "--data", json.dumps(state)],
        capture_output=True, text=True, timeout=200)
    assert cp.returncode == 0, (slug, cp.returncode, cp.stderr[:500])
    return json.loads(cp.stdout)


def _post_live(state):
    """POST one raw state to production with curl; return the parsed JSON."""
    cp = subprocess.run(
        ["curl", "-s", "-m", "180", "--retry", "2", "-X", "POST",
         PROD_URL + "/api/simulate", "-H", "Content-Type: application/json",
         "--data", json.dumps(state)],
        capture_output=True, text=True, timeout=200)
    assert cp.returncode == 0, (cp.returncode, cp.stderr[:500])
    return json.loads(cp.stdout)


def test_live_joao_anchor_is_entry_hilux_sr():
    """Round 18, item 2: João's live anchor is the Hilux SR (the entry
    version he would buy), not the SRV that scores 1 point higher.
    Round 19, item 5: the anchor card also EXPLAINS the entry version
    (the SRV outscores the SR live, 68 vs 67)."""
    r = _simulate_live("joao")
    a = r["ancora"]
    assert a is not None and a["id"] == "tyt-hilux-sr", a and a.get("id")
    assert a["preco_efetivo"] < 314690.0  # cheaper than the SRV
    assert r["recs"][0]["id"] == "ford-ranger-xls"  # ranking untouched
    assert a.get("versao_explicacao"), a
    assert "versão de entrada" in a["versao_explicacao"], a["versao_explicacao"]


def test_live_renata_anchor_is_the_spin_she_declared():
    """Round 19, item 4: Renata's live anchor is the Spin Premier from the
    PROFILE field alone — her payload declares p.preferencia=
    "gm-spin-premier" and sends car=None (round 18 sent the same
    declaration in the "car" field). The Tiggo 8 Pro, still the ranking
    #1, becomes the rational alternative. Before round 18 her live anchor
    was the Tiggo 8 Pro and the Spin was 2nd."""
    r = _simulate_live("renata")
    a = r["ancora"]
    assert a is not None and a["id"] == "gm-spin-premier", a and a.get("id")
    assert "declarou no seu perfil" in a["motivo"], a["motivos"]
    assert r["recs"][0]["id"] == "chery-tiggo8-pro"  # ranking untouched
    alt_ids = [x["id"] for x in r["alternativas"]]
    assert "chery-tiggo8-pro" in alt_ids, alt_ids


def test_live_renata_chosen_car_path_still_works():
    """Round 19, item 4 guard: without the profile preference, the
    chosen-car field ("car": "gm-spin-premier") must anchor the Spin
    Premier exactly as in round 18, with the chosen-car motivo."""
    r = _simulate_live("renata", car="gm-spin-premier", sem_preferencia=True)
    a = r["ancora"]
    assert a is not None and a["id"] == "gm-spin-premier", a and a.get("id")
    assert "Você escolheu este carro." in a["motivos"], a["motivos"]


def test_live_anderson_anchor_is_not_the_discontinued_hb20s():
    """Was round 18, item 1 (live anchor = HB20S Limited). SUPERSEDED by
    round 42: Hyundai ended HB20S production in Dec/2026 and both HB20S
    versions were marked 'discontinued' and left the new-car catalog
    (audit 2026-12-23), so the HB20S can no longer anchor — or appear in —
    Anderson's response. His successor anchor is whatever the ranking
    produces now; it is recorded by the round-42 post-push live run, not
    predicted here."""
    r = _simulate_live("anderson")
    a = r["ancora"]
    assert a is not None and a["id"] not in ("hy-hb20s-comfortplus", "hy-hb20s-comfort"), a and a.get("id")
    assert all(rec["id"] not in ("hy-hb20s-comfortplus", "hy-hb20s-comfort") for rec in r["recs"])


def test_live_anderson_number_one_is_not_the_discontinued_hb20s():
    """Was round 18, item 9 (live #1 = HB20S Limited at ~81). SUPERSEDED by
    round 42 (see the anchor test above): the #1 is now the best-ranked
    surviving car; this pins only the removal itself."""
    r = _simulate_live("anderson")
    top = r["recs"][0]
    assert top["id"] not in ("hy-hb20s-comfortplus", "hy-hb20s-comfort"), top["id"]


# ---------- Round 19 live checks ----------

def test_live_rafael_nao_cabe_e_cabe_no_bolso():
    """Round 19, items 1+3: Rafael's Tracker card carries the "não cabe em
    nenhum prazo" line (72x R$ 2.232 > his R$ 2.200 limit), his #1 carries
    the budget context, and the "Cabe no bolso" section fires with fitting
    suggestions from other body types."""
    r = _simulate_live("rafael")
    tracker = next(x for x in r["recs"] if x["model"] == "Tracker")
    assert tracker.get("nao_cabe"), tracker["id"]
    assert r["recs"][0].get("orc_contexto"), r["recs"][0]["id"]
    cb = r.get("cabe_no_bolso")
    assert cb and cb["sugestoes"], cb
    for s in cb["sugestoes"]:
        assert s["body"] not in ("hatch", "suv"), (s["id"], s["body"])
        assert s["prazo_cabe"] is not None, s["id"]


def test_live_lucas_sem_cabe_no_bolso_e_208_estimativa():
    """Round 19, items 2+3: Lucas fits with slack (no "Cabe no bolso") and
    the Peugeot 208 in his top 6 shows the subscription ESTIMATE labelled
    as such — no official quote exists for it in Unidas Livre or VW
    Sign&Drive (checked 2026-12-07)."""
    r = _simulate_live("lucas")
    assert r.get("cabe_no_bolso") is None
    top6 = r["recs"][:6]
    p208 = next((x for x in top6 if x["brand"] == "Peugeot"), None)
    assert p208 is not None, [x["id"] for x in top6]
    a = p208["assinatura"]
    assert a["oficial"] is False and a["mensalidade"] is None, a
    assert a["estimativa_mensalidade"] and a["estimativa_mensalidade"] > 0, a


def test_live_paulo_tier_rule():
    """Round 19, item 6 (Breno's decision): Paulo's #1 is the best car of
    his R$ 240 mil band (live: Corolla Cross XRX Hybrid, R$ 223.790) and
    the Tiggo 7 Sport (R$ 139.990, his former #1) carries the "Super
    oferta" highlight. Ricardo (75% of his tier) must NOT fire."""
    r = _simulate_live("paulo")
    faixa = r.get("faixa_orcamento")
    assert faixa, "a regra de faixa deveria disparar para o Paulo"
    top = r["recs"][0]
    assert top["id"] == faixa["promovido"], (top["id"], faixa)
    assert 0.80 * 240000 <= top["price"] <= 1.05 * 240000, top["price"]
    tiggo = next(x for x in r["recs"] if x["id"] == "chery-tiggo7-sport")
    assert (tiggo.get("super_oferta") or {}).get("economia_mes", 0) > 0, tiggo.get("super_oferta")
    rr = _simulate_live("ricardo")
    assert rr.get("faixa_orcamento") is None
    assert rr["recs"][0]["id"] == "tyt-ccross-xrx-hev"


# ---------- Round 20 live checks ----------

def test_live_rafael_cabe_no_bolso_respeita_cambio():
    """Round 20, item 1: Rafael declared cambio auto — EVERY "Cabe no
    bolso" suggestion must be automatic (round 19 suggested the manual
    HB20S Comfort 1.0 MT: the filter compared trans against "MT", a
    value no rec carries), and each suggestion must clear the adequacy
    floor (score without the waived body-type cut >= 50)."""
    r = _simulate_live("rafael")
    cb = r.get("cabe_no_bolso")
    assert cb and cb["sugestoes"], cb
    for s in cb["sugestoes"]:
        assert s["trans"] == "auto", (s["id"], s["trans"])
        assert s["id"] != "hy-hb20s-comfort", s["id"]  # the manual that leaked in round 19
        adj = (s.get("explain") or {}).get("adjustments") or []
        sem_tipo = s["score"] - sum(a["pontos"] for a in adj
                                    if "fora dos tipos que você pediu" in (a.get("motivo") or ""))
        assert sem_tipo >= 50, (s["id"], s["score"], sem_tipo)


def test_live_paulo_texto_sem_fica_em_primeiro():
    """Round 20, item 2: after the tier promotion, the Tiggo 7 Sport's
    explain must not claim "Fica em 1º" from 2nd place."""
    r = _simulate_live("paulo")
    tiggo = next(x for x in r["recs"] if x["id"] == "chery-tiggo7-sport")
    assert "Fica em 1º" not in tiggo["explain"]["summary"], tiggo["explain"]["summary"]
    assert tiggo.get("super_oferta"), tiggo.get("super_oferta")


def test_live_anderson_empate_explicado():
    """Round 20, item 6: Anderson's top is a three-way tie at ~80 (three
    Hyundais) — the #1 card now says what broke the tie."""
    r = _simulate_live("anderson")
    t, s = r["recs"][0], r["recs"][1]
    assert t["score"] == s["score"], (t["id"], t["score"], s["id"], s["score"])
    assert "Empata em" in t["explain"]["summary"], t["explain"]["summary"]


def test_live_camila_fiat_mg_da_base_de_lojas():
    """Round 20, item 4: Camila's rede no longer says Fiat has 0 points
    in MG — for complete-base brands the per-UF count comes from the
    store base (Fiat: 55 lojas em MG)."""
    r = _simulate_live("camila")
    uf = r["rede"]["Fiat"]["uf"]
    assert uf and uf["pontos"] == 55 and uf.get("origem") == "lojas", uf


def test_live_chevrolet_mais_proxima_so_via_google():
    """Round 20, item 3: Chevrolet has NO stored store base, so a
    mais_proxima answer for it can only exist via Google Places — if
    Places answers for the buyer's city, the block is Google-sourced
    with a real distance; the stored path can never produce one."""
    r = _simulate_live("camila")
    mp = r["rede"]["Chevrolet"]["mais_proxima"]
    if not mp["sem_dados"]:
        assert mp["fonte"] == "Google", mp
        assert mp["distancia_km"] is not None and mp["loja"], mp


def test_live_preferencia_dolphin_mini_sem_recarga_em_casa():
    """Round 21, preference reinforcement — Breno's own online test: he
    declared the Dolphin Mini GS as his preference (p.preferencia) with NO
    home charging (recarga=false) and no fuel demand (comb="indif"). The car
    eats the −14 no-charging cut and lands deep in the ranking (#48 in the
    2026-12-07 production probe), yet the anchor must still be the Dolphin
    Mini GS: a declared preference comes via the preference, not via the
    ranking. In Breno's session the preference never reached the payload —
    his pre-round-19 saved state (carrocerto.v5); the page now starts blank
    on carrocerto.v6, the preference survives every state path, and pickTop
    force-includes it among the visible cards (page behaviour, covered
    locally in tests/test_preference_state.py — this suite is API-level).
    The payload mirrors what the current client sends (backend-defaulted
    finance/cost keys omitted, exactly like payloadState())."""
    state = {
        "p": {"comprador": "pf", "regime": "simples", "vd": None,
              "cidade": "Nova Lima", "uf": "MG", "reg": "capital", "uso": "misto",
              "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False,
              "corp": ["suv", "hatch"], "cambio": "auto", "comb": "indif",
              "recarga": False,
              "pr": {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2,
                     "desempenho": 1, "revenda": 3, "avaliacoes": 3},
              "orc": 250000, "parcMax": 5000, "renda": 15000, "cash": 30000,
              "idade": 38, "garagem": True, "app": False, "bonus": None,
              "bom_motorista_anos": None, "nfg_notas": None,
              "preferencia": "byd-dolphinmini-gs"},
        "car": None,
        "u": {"tem": False, "saldo": None, "oferta": None, "debitos": 0},
        "f": {"desc": None},
        "c": {},
        "q": None, "comparar": []}
    r = _post_live(state)
    a = r["ancora"]
    assert a is not None and a["id"] == "byd-dolphinmini-gs", a and a.get("id")
    assert "declarou no seu perfil" in a["motivo"], a["motivo"]
    ids = [x["id"] for x in r["recs"]]
    pos = ids.index("byd-dolphinmini-gs")
    assert pos >= 10, pos  # deep in the ranking: the anchor fired anyway
    rec = r["recs"][pos]
    adjs = (rec.get("explain") or {}).get("adjustments") or []
    assert any(x["pontos"] == -14 and "tomada" in (x["motivo"] or "") for x in adjs), adjs


def test_live_plano_car_nao_ancora_mas_o_escolhido_sim():
    """Round 22 — Breno's Kwid: on a blank form, an intermediate simulation
    crowned the Kwid as "chosen" and the result opened with "Você escolheu
    este carro." over a car he never picked. The fix splits the payload's
    car (deliberate choice — the only anchor source) from planoCar (the car
    whose plan is being viewed). Live: planoCar alone must detail the plan
    for the Kwid WITHOUT the chosen anchor (Breno's own probe payload: the
    anchor is the Dolphin Mini GS via the fuel signal), while the same
    payload with car=kwid keeps the deliberate path byte-identical."""
    prof = {"uf": "MG", "cidade": "Belo Horizonte", "orc": 200000, "pessoas": 4,
            "comb": "eletrificado",
            "pr": {"economia": 0, "seguranca": 4, "espaco": 0, "tecnologia": 0,
                   "desempenho": 0, "revenda": 0, "avaliacoes": 0}}
    base = {"p": prof, "u": {"tem": False}, "f": {}, "c": {}, "q": None, "comparar": []}
    r = _post_live({**base, "car": None, "planoCar": "rn-kwid-techno"})
    assert r["car"]["id"] == "rn-kwid-techno", r["car"]["id"]
    assert r["state"]["car"] == "rn-kwid-techno"
    anc = r.get("ancora") or {}
    assert not (anc.get("id") == "rn-kwid-techno"
                and any("Você escolheu" in m for m in anc.get("motivos") or [])), anc
    r2 = _post_live({**base, "car": "rn-kwid-techno"})
    assert r2["ancora"]["id"] == "rn-kwid-techno"
    assert "Você escolheu este carro." in r2["ancora"]["motivos"]


# ---------------- round 23: the verification fixes, live ----------------

def _curl_status(method, path, body=None, params=None):
    """One curl call against production; returns (HTTP status, parsed JSON
    or None). The round-23 checks are about STATUS CODES (422/200 where a
    500 used to be), which the JSON-only helpers above cannot see."""
    url = PROD_URL + path
    if params:
        url += "?" + "&".join(f"{k}={v}" for k, v in params.items())
    cmd = ["curl", "-s", "-m", "180", "--retry", "2", "-o", "-", "-w", "\n%{http_code}",
           "-X", method, url]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "--data", json.dumps(body)]
    cp = subprocess.run(cmd, capture_output=True, text=True, timeout=200)
    assert cp.returncode == 0, (cp.returncode, cp.stderr[:500])
    text, _, status = cp.stdout.rpartition("\n")
    try:
        return int(status), json.loads(text)
    except ValueError:
        return int(status), None


def test_live_r23_simulate_type_validation():
    """F1: the verification's adversarial payloads return 422 naming the
    field on production (they were 500s); a normal payload still returns
    200."""
    base = {"p": {"uf": "SP", "cidade": "São Paulo"}, "u": {"tem": False}, "f": {}, "c": {}}
    status, _ = _curl_status("POST", "/api/simulate", base)
    assert status == 200, status
    for over in ({"p": {"uf": "SP", "kmMes": "abc"}},
                 {"p": {"uf": "SP", "renda": "15000"}},
                 {"p": {"uf": "SP"}, "f": {"prazo": None}},
                 {"p": {"uf": "SP"}, "c": {"anos": None}},
                 {"p": {"uf": "SP", "corp": ["asa-delta"]}}):
        body = {**base, **over}
        status, j = _curl_status("POST", "/api/simulate", body)
        assert status == 422, (over, status)
        assert "inválid" in (j or {}).get("detail", ""), (over, j)


def test_live_r23_zero_fuel_price_is_not_informed():
    """F2 (the one user-reachable finding): c.gas=0 used to 500 on the
    eta/gas division; it now computes with the state default price."""
    body = {"p": {"uf": "SP", "cidade": "São Paulo"}, "u": {"tem": False},
            "f": {}, "c": {"gas": 0, "eta": 0, "die": 0}}
    status, j = _curl_status("POST", "/api/simulate", body)
    assert status == 200, status
    assert j and j["recs"]


def test_live_r23_entrada_sugerida_guards():
    """F8: a non-finite parcela returns a null entrada with 200 (was a
    500); an absurd prazo is bounded at the endpoint (422)."""
    status, j = _curl_status("GET", "/api/entrada-sugerida",
                             params={"preco": 200000, "parcela": "inf"})
    assert status == 200 and j["entrada"] is None, (status, j)
    status, _ = _curl_status("GET", "/api/entrada-sugerida",
                             params={"preco": 200000, "parcela": 3000, "prazo": 999999999})
    assert status == 422, status
    status, j = _curl_status("GET", "/api/entrada-sugerida",
                             params={"preco": 200000, "parcela": 3000})
    assert status == 200 and j["entrada"] and j["entrada"] > 0, (status, j)


def test_live_r23_valuation_validates_uf():
    """F11: an invalid UF on /api/used/valuation is a 422 (was a silent
    200 priced from the Southeast fallback)."""
    status, _ = _curl_status("POST", "/api/used/valuation",
                             {"family_id": "gm-onix", "model_year": 2021, "km": 60000, "uf": "XX"})
    assert status == 422, status


# ---------------------------------------------------------------------------
# Round 24 — qualified dealer offers, live against the production
# registry (recomputed from sweep run 2, 2026-12-08: 47 models, 25
# with a corroborated price). Display-only: score/order/anchor
# integrity against the pre-round baseline is proven by the deep-diff
# gate in docs/rodada24.md; these tests pin the offer surface itself.
# Numbers follow the current registry and move with the next sweep —
# refresh them from GET /api/admin/dealer-ads when that lands.
# ---------------------------------------------------------------------------

BOREAL_GO = {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 4, "cash": 20000},
             "car": "rn-boreal-techno", "u": {"tem": False},
             "f": {"prazo": 48}, "c": {}, "q": None, "comparar": []}


def test_live_r24_offer_badge_and_plan_block_boreal():
    d = _post_live(BOREAL_GO)
    of = d["ofertas"]
    assert of is not None
    badge = of["por_carro"]["rn-boreal-techno"]
    assert badge["preco"] == 149990.0 and badge["n_concessionarias"] == 9
    assert badge["selo"].startswith("Anunciado a partir de R$ 149.990")
    plano = of["plano"]
    assert plano["preco"] == 149990.0 and plano["desconto_pct"] == 25.7
    assert plano["n_concessionarias"] == 9
    assert plano["anuncio"]["url"].startswith("https://www.facebook.com/ads/library/")
    tz = plano["parcela_taxa_zero"]  # Boreal: taxa zero at 10 advertisers
    assert tz["para"] < tz["de"] and tz["prazo"] == 48


def test_live_r24_offer_switch_block_fires_duster():
    d = _post_live(BOREAL_GO)
    troca = d["ofertas"]["troca"]
    assert troca, "the Duster cluster must suggest a switch from a Boreal plan"
    top = troca[0]
    assert top["model"] == "Duster" and top["preco_oferta"] == 103990.0
    assert top["economia_mes"] >= 150
    assert top["na_sua_regiao"] is True  # GO is one of the Duster UFs
    assert all(t["model"] != "Boreal" for t in troca)


def test_live_r24_offer_switch_block_silent_when_nothing_beats_the_plan():
    """A Duster plan paid almost in cash leaves a ~zero parcela: no
    candidate can be R$ 150/month cheaper, so the block stays empty —
    while the Duster's own plan offer still displays."""
    d = _post_live({"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 4, "cash": 200000},
                    "car": "rn-duster-iconic", "u": {"tem": False},
                    "f": {"prazo": 48}, "c": {}, "q": None, "comparar": []})
    of = d["ofertas"]
    assert of is not None and of["plano"]["preco"] == 103990.0
    assert of["troca"] == []


# ---------------------------------------------------------------------------
# Round 25 — the four display fixes from the round-24 review: a pickup
# buyer gets pickups only in the switch block; any other cross-category
# firing carries the "outra categoria" notice; a zero financed base
# reads as "cabe à vista", never "parcela cai para R$ 0"; badges need
# >= 2% off; the nearest-advertiser framing stops at 300 km.
# ---------------------------------------------------------------------------

def _troca_e_bodies(d):
    bodies = {r["id"]: r["body"] for r in d["recs"]}
    return (d["ofertas"] or {}).get("troca") or [], bodies


def test_live_r25_joao_switch_block_pickups_only():
    d = _simulate_live("joao")
    troca, bodies = _troca_e_bodies(d)
    for t in troca:
        assert bodies[t["id"]] in ("picape", "picapem"), t
    # the round-24 offenders (Geely EX5, Haval H6 — both SUVs) are gone
    assert all(t["model"] not in ("EX5", "H6") for t in troca)


def test_live_r25_anderson_cross_category_notice():
    d = _simulate_live("anderson")
    troca, bodies = _troca_e_bodies(d)
    corp = PROF["anderson"]["corp"]
    assert troca  # the Kardian/Kait clusters fired in round 24 and remain
    for t in troca:
        if bodies[t["id"]] in corp:
            assert not t["aviso_categoria"]
        else:
            assert t["aviso_categoria"] and "outra categoria" in t["aviso_categoria"]


def test_live_r25_display_invariants():
    for slug in ("camila", "fernanda", "anderson", "joao", "eduardo"):
        d = _simulate_live(slug)
        of = d["ofertas"] or {}
        for t in of.get("troca") or []:
            assert "para R$ 0" not in t["texto"], (slug, t["texto"])
            if t["parcela_oferta"] == 0:
                assert t["a_vista"] and "cabe à vista" in t["texto"], (slug, t)
        for badge in (of.get("por_carro") or {}).values():
            assert badge["desconto_pct"] >= 2, (slug, badge)
        plano = of.get("plano") or {}
        if plano.get("anunciante_proxima"):
            assert plano["anunciante_proxima"]["km"] <= 300, slug
