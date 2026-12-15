"""Round 22 — the "chosen car" is only ever a deliberate choice.

Breno tested on his phone (2026-12-08): a fresh, blank form (round 21's v6)
whose result opened with the anchor "Você escolheu este carro." over a
Renault Kwid Techno (nota 9) — a car he never chose. The read-only
investigation (~/workspace/carro-certo/probe_kwid/) proved the payload his
phone sent carried car=rn-kwid-techno, and the cause was the page itself:

* after EVERY successful simulation the page copied the response's plan car
  into S.car (`S.car = R.state.car`), and the server's state.car is "the
  payload's car, or recs[0]" — so an INTERMEDIATE auto-simulation during the
  wizard (form half-filled, Kwid on top) crowned its #1 as the "chosen car",
  persisted it, and the final simulation presented it as a deliberate choice;
* the data-pick handler also fired for buttons labeled "Ver este/Ver o X"
  (destravar, safety, subscription, alternatives, installment blocks):
  viewing a car marked it as chosen.

Round 22 splits the two: S.car is only a deliberate "Escolher" tap (or the
declared-preference flow), S.planoCar is the car whose plan is on screen
(fed by state.car, set by "Ver"), and the payload sends planoCar alongside
car. The server details the plan for planoCar when present but anchors ONLY
from "car" — with no planoCar in the request, behavior is byte-identical to
round 21. A stored S.car from an older page is demoted to planoCar on load.

Also in this round: every rendered score carries its scale ("/100") — the
Kwid anchor showed a bare "9" that reads as 9-out-of-10 — and the Orçamento
step suggests a down payment when the buyer typed the monthly amount but
not the entrada (pricing.entrada_sugerida + GET /api/entrada-sugerida).
"""
import json
import os
import subprocess
import tempfile

import pytest
from fastapi.testclient import TestClient

from app import pricing
from app.main import app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()

BRENO = {"p": {"uf": "MG", "cidade": "Belo Horizonte", "orc": 200000, "pessoas": 4,
               "comb": "eletrificado",
               "pr": {"economia": 0, "seguranca": 4, "espaco": 0, "tecnologia": 0,
                      "desempenho": 0, "revenda": 0, "avaliacoes": 0}},
         "u": {"tem": False}, "f": {}, "c": {}}
KWID = "rn-kwid-techno"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _extract(marker):
    """The balanced-brace block starting at the first '{' after marker."""
    i = PAGE.index(marker)
    j = PAGE.index("{", i)
    depth = 0
    for k in range(j, len(PAGE)):
        if PAGE[k] == "{":
            depth += 1
        elif PAGE[k] == "}":
            depth -= 1
            if depth == 0:
                return PAGE[i:k + 1]
    raise AssertionError(f"unbalanced block for {marker}")


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


# ---------------- server: planoCar details the plan, never anchors ----------------

def test_plano_car_details_the_plan_without_anchoring(client):
    base = client.post("/api/simulate", json=BRENO).json()
    other = next(r["id"] for r in base["recs"] if r["id"] != base["state"]["car"])
    score_before = next(r["score"] for r in base["recs"] if r["id"] == other)
    r = client.post("/api/simulate", json={**BRENO, "planoCar": other}).json()
    # the plan is detailed for the viewed car...
    assert r["car"]["id"] == other
    assert r["state"]["car"] == other
    # ...but it is NOT presented as chosen: no "Você escolheu" anchor for it,
    # and no +40 in its score
    anc = r.get("ancora")
    assert not (anc and anc["id"] == other
                and any("Você escolheu" in m for m in anc.get("motivos") or []))
    assert next(x["score"] for x in r["recs"] if x["id"] == other) == score_before


def test_deliberate_car_still_anchors_exactly_as_before(client):
    r = client.post("/api/simulate", json={**BRENO, "car": KWID}).json()
    assert r["car"]["id"] == KWID
    assert r["state"]["car"] == KWID
    assert r["ancora"]["id"] == KWID
    assert "Você escolheu este carro." in r["ancora"]["motivos"]


def test_plano_car_does_not_override_a_deliberate_choice_anchor(client):
    base = client.post("/api/simulate", json=BRENO).json()
    other = next(r["id"] for r in base["recs"] if r["id"] != KWID)
    r = client.post("/api/simulate",
                    json={**BRENO, "car": KWID, "planoCar": other}).json()
    # the viewed car gets the plan; the chosen car keeps the anchor
    assert r["car"]["id"] == other
    assert r["ancora"]["id"] == KWID
    assert "Você escolheu este carro." in r["ancora"]["motivos"]


# ---------------- entrada sugerida: the math ----------------

def test_entrada_sugerida_formula():
    # price − PV of the installment stream (ann_pv, fin_options' own factor)
    got = pricing.entrada_sugerida(200000, 3000, 48, 1.97)
    assert got == pytest.approx(200000 - 3000 * pricing.ann_pv(0.0197, 48))
    # zero rate degenerates to price − parcela × n
    assert pricing.entrada_sugerida(100000, 1000, 48, 0) == pytest.approx(100000 - 48000)


def test_entrada_sugerida_edges():
    # an installment that more than covers the price: negative = no entrada needed
    assert pricing.entrada_sugerida(50000, 5000, 48, 1.97) < 0
    # a tiny installment: the suggestion approaches but never exceeds the price
    got = pricing.entrada_sugerida(200000, 10, 48, 1.97)
    assert 0 < got <= 200000
    # missing/invalid inputs: no suggestion, never an invented number
    assert pricing.entrada_sugerida(None, 3000, 48, 1.97) is None
    assert pricing.entrada_sugerida(200000, None, 48, 1.97) is None
    assert pricing.entrada_sugerida(200000, 3000, None, 1.97) is None
    assert pricing.entrada_sugerida(200000, 3000, 48, None) is None
    assert pricing.entrada_sugerida(0, 3000, 48, 1.97) is None
    assert pricing.entrada_sugerida(200000, -5, 48, 1.97) is None


def test_entrada_sugerida_agrees_with_fin_options():
    """Feed the suggestion back as the buyer's cash: fin_options must price
    the CDC installment at the target monthly amount, up to the loan's own
    IOF/tarifas gross-up (the suggestion is the pure PV; the plan's loan
    grosses those in — the documented estimate tolerance)."""
    from app.main import DEFAULT_STATE, _merge
    import copy
    car = pricing.car_by_id(KWID)
    st = _merge(copy.deepcopy(DEFAULT_STATE),
                {"p": {"uf": "MG", "cidade": "Belo Horizonte", "cash": 0},
                 "u": {"tem": False}, "f": {"taxa": 1.97, "prazo": 48}, "c": {}})
    preco = pricing.neg_price(car, st) + (st["c"].get("emplac") or 0)
    target = 1500.0
    sug = pricing.entrada_sugerida(preco, target, 48, 1.97)
    assert sug and sug > 0
    st["p"]["cash"] = sug
    fo = pricing.fin_options(car, st, 0.0)
    cdc = next(o for o in fo["options"] if o["id"] == "cdc")
    # the plan's own loan for exactly (preco − sugestão) is the same number
    exact = pricing.loan(preco - sug, 0.0197, 48, st["f"]["tarifas"])["parc"]
    assert cdc["parc"] == pytest.approx(exact, rel=1e-6)
    # and it lands on the target, plus only the IOF/tarifas gross-up
    assert target <= cdc["parc"] <= target * 1.07


def test_entrada_sugerida_endpoint(client, monkeypatch):
    monkeypatch.setattr("app.rates.base_rate", lambda st: 2.0)
    r = client.get("/api/entrada-sugerida", params={"preco": 120000, "parcela": 2000})
    assert r.status_code == 200
    j = r.json()
    assert j["prazo"] == 48  # the standard term when the buyer picked none
    assert j["taxa"] == 2.0
    assert j["entrada"] == pytest.approx(120000 - 2000 * pricing.ann_pv(0.02, 48))
    r = client.get("/api/entrada-sugerida",
                   params={"preco": 120000, "parcela": 2000, "prazo": 60}).json()
    assert r["prazo"] == 60
    assert r["entrada"] == pytest.approx(120000 - 2000 * pricing.ann_pv(0.02, 60))
    # no reference price or no monthly amount: entrada null, never invented
    assert client.get("/api/entrada-sugerida",
                      params={"parcela": 2000}).json()["entrada"] is None
    assert client.get("/api/entrada-sugerida",
                      params={"preco": 120000}).json()["entrada"] is None


# ---------------- page: no auto-chosen car (node, the page's own code) ----------------

def test_page_simulate_never_crowns_a_chosen_car():
    """Breno's Kwid scenario, with the page's own payloadState/simulate: a
    blank state, an intermediate auto-simulation whose ranking the Kwid
    tops — the final payload must carry NO chosen car, only the plan car."""
    clone_line = next(l for l in PAGE.splitlines() if "const clone=" in l)
    js = (_extract("const DEF=") + "\n" + clone_line + "\n"
          + _extract("function payloadState(") + "\n"
          + _extract("async function simulate(") + """
const API = '/api';
let S = clone(DEF), R = null, ERR = '';
const save = () => {};
function loadEntradaSug() {}
const calls = [];
const fetch = async (url, opts) => { const body = JSON.parse(opts.body); calls.push(body);
  const top = calls.length === 1 ? 'rn-kwid-techno' : 'byd-dolphinmini-gs';
  return {ok: true, json: async () => ({state: {car: top, q: null}, recs: [{id: top}], car: {id: top}})}; };
(async () => {
  S.p.uf = 'MG';  // the form is still half-filled: only the state is picked
  await simulate();  // the intermediate auto-simulation, topped by the Kwid
  if (S.car !== null) throw new Error('a simulação intermediária coroou um escolhido: ' + S.car);
  if (S.planoCar !== 'rn-kwid-techno') throw new Error('o carro do plano deveria seguir a resposta: ' + S.planoCar);
  const body = payloadState();
  if (body.car !== null) throw new Error('payload com escolhido sem escolha: ' + JSON.stringify(body.car));
  if (body.planoCar !== 'rn-kwid-techno') throw new Error('payload sem o carro do plano');
  await simulate();  // the final simulation must not carry a choice either
  if (calls[1].car !== null) throw new Error('o payload final levou um escolhido: ' + JSON.stringify(calls[1].car));
  if (S.car !== null) throw new Error('S.car deveria seguir null: ' + S.car);
})().catch(e => { console.error(e); process.exit(1); });
""")
    _run(js)


def test_page_pick_chooses_and_view_only_views():
    clone_line = next(l for l in PAGE.splitlines() if "const clone=" in l)
    js = (_extract("const DEF=") + "\n" + clone_line + "\n"
          + _extract("function funnel(") + "\n"
          + _extract("function pickCar(") + "\n"
          + _extract("function viewCar(") + """
let S = clone(DEF);
const save = () => {}, queue = () => {};
const SI = id => 6;
const window = {scrollTo: () => {}};
viewCar('rn-kwid-techno');
if (S.car !== null) throw new Error('"Ver" marcou escolha: ' + S.car);
if (S.planoCar !== 'rn-kwid-techno' || S.step !== 6) throw new Error('"Ver" não levou ao plano do carro visto');
pickCar('byd-dolphinmini-gs');
if (S.car !== 'byd-dolphinmini-gs' || S.planoCar !== 'byd-dolphinmini-gs')
  throw new Error('"Escolher" deveria marcar a escolha e o plano: ' + S.car + ' / ' + S.planoCar);
viewCar('gm-tracker-base');
if (S.car !== 'byd-dolphinmini-gs') throw new Error('"Ver" depois de escolher mexeu na escolha: ' + S.car);
if (S.planoCar !== 'gm-tracker-base') throw new Error('o plano deveria mostrar o carro visto');
""")
    _run(js)


def test_page_stored_choice_is_demoted_on_load():
    line = next(l for l in PAGE.splitlines() if "S.planoCar=S.car" in l)
    js = ("let S = {car: 'rn-kwid-techno', planoCar: null};\nconst save = () => {};\n"
          + line + """
if (S.car !== null || S.planoCar !== 'rn-kwid-techno')
  throw new Error('a migração deveria rebaixar o escolhido salvo para carro do plano: ' + JSON.stringify(S));
""")
    _run(js)


def test_page_def_and_example_carry_plano_car():
    js = (_extract("const DEF=") + "\n" + _extract("const EXEMPLO=") + """
if (DEF.car !== null || DEF.planoCar !== null) throw new Error('DEF deveria nascer sem escolhido e sem carro do plano');
if (EXEMPLO.car !== null || EXEMPLO.planoCar !== null) throw new Error('EXEMPLO idem');
""")
    _run(js)


def test_page_buttons_and_score_scale():
    # only the two deliberate "Escolher" templates keep data-pick; every
    # "Ver" button is data-view now (round 24's "pode te fazer mudar"
    # block added a sixth data-view; data-pick stays exactly 2)
    assert PAGE.count('data-pick=') == 2
    assert PAGE.count('data-view=') == 6
    assert 'data-pick="${o.id}">Ver' not in PAGE
    assert 'data-pick="${alt.id}">Ver' not in PAGE
    assert 'data-pick="${d.carro.id}">Ver' not in PAGE
    # the score always renders with its scale
    assert '${x.nota_exibida??x.score}<span class="de100">/100</span>' in PAGE
    assert '${x.score}/100<br>' in PAGE            # full table
    assert 'nota ${o.nota}/100' in PAGE             # alternatives block
    assert '<b>${e.priority_score}/100</b>' in PAGE  # explain: priority score
    assert '<b>${x.score}/100</b>' in PAGE           # explain: final score
    assert 'nota ${b.score}/100 (${a.score}/100)' in PAGE  # version comparison
    # the entrada suggestion is wired: container, loader, "Usar" handler
    assert 'id="entrada-sug"' in PAGE
    assert 'function loadEntradaSug(' in PAGE
    assert 'entrada-sugerida?preco=' in PAGE
    assert 'data-sugent=' in PAGE and 'd.sugent!=null' in PAGE
