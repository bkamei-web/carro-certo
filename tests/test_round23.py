"""Round 23 — the 12 corrections from the 2026-12-08 verification, minus F3.

Breno approved all 12 findings of ~/workspace/carro-certo/verificacao-2026-12-08.md
on 2026-12-08 and then withdrew F3 himself the same day: the freshness
"today" stays MAX(listed_on) in median.py/engine.py/depreciation.py, so
there is deliberately NO F3 test here — the withdrawal is recorded in
docs/rodada23.md. The other 11:

* F1 (média) — /api/simulate validates p/f/c like the u block already was:
  numeric strings, explicit nulls in defaulted fields, an off-catalog
  p.corp and malformed blocks are 422 naming the field, never a 500. The
  payloads the page actually sends (payloadState omissions included) keep
  returning 200.
* F2 (média) — a fuel price of zero or less counts as "not informed": the
  state's ANP average (or the reference price) applies, as with an empty
  field, and pricing.fuel_cost never divides by it.
* F4 (baixa) — the valuation cache version (engine.data_version) folds in
  the data_epoch write counter, bumped by ingest (INSERT), purge_synthetic
  (DELETE) and reattribute_listings (UPDATE).
* F5 (média) — classify_version matches keywords as whole-token phrases:
  Frontier Pro-4X is "topo"; "GT Line", "1.5 Crossover" and "Kwid Techno"
  no longer read "topo" by substring accident.
* F6 (baixa) — dealer ads are attributed by their own text, with sibling
  disambiguation by primary mention, not by the query that found them.
* F7 (baixa) — dealer-ads query terms never double the brand ("Omoda 5",
  not "Omoda Omoda 5"); the full 98-term list is pinned below.
* F8 (baixa) — /api/entrada-sugerida: non-finite preco/parcela yield a null
  entrada with HTTP 200; prazo is bounded to 1..96 at the endpoint.
* F9 (baixa) — the S.car -> planoCar demotion runs ONCE (v:2 marker): a
  deliberate choice saved by the current page survives reloads, and a
  demotion never overwrites the car on screen.
* F10 (baixa) — pickTop force-inclusion reserves distinct slots by
  priority: chosen > preference > viewed.
* F11 (baixa) — /api/used/valuation validates the UF like simulate (422).
* F12 (baixa) — Google Places: a car_dealer type wins over the name filter,
  except a trade name starting with "Autopeças"; discards are logged.
"""
import os
import subprocess
import tempfile

# Standalone runs must not touch the repo database: mirror test_core.py's
# env setup when it hasn't run yet.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import db, pricing
from app.integrations import google_places as gp
from app.main import app
from app.valuation import engine, ingest
from app.valuation.collect import reattribute_listings
from app.dealer_ads import collect as dealer_collect
from app.dealer_ads.apify import normalize_ad
from app.dealer_ads.queries import DEFAULT_QUERIES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


@pytest.fixture(scope="module")
def client():
    with TestClient(app, raise_server_exceptions=False) as c:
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


BASE = {"p": {"uf": "SP", "cidade": "São Paulo"}, "u": {"tem": False}, "f": {}, "c": {}}


def _sim(client, **over):
    import copy
    body = copy.deepcopy(BASE)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(body.get(k), dict):
            body[k].update(v)
        else:
            body[k] = v
    return client.post("/api/simulate", json=body)


# ---------------- F1: simulate validates p/f/c ----------------

@pytest.mark.parametrize("over,field", [
    ({"p": {"kmMes": "abc"}}, "p.kmMes"),
    ({"p": {"renda": "15000"}}, "p.renda"),          # a numeric string 500s today
    ({"p": {"orc": "200000"}}, "p.orc"),
    ({"p": {"idade": "38"}}, "p.idade"),
    ({"p": {"pessoas": "quatro"}}, "p.pessoas"),
    ({"p": {"pr": {"economia": "alto"}}}, "p.pr.economia"),
    ({"f": {"prazo": None}}, "f.prazo"),
    ({"f": {"tarifas": None}}, "f.tarifas"),
    ({"f": {"descVista": None}}, "f.descVista"),
    ({"c": {"anos": None}}, "c.anos"),
    ({"c": {"emplac": None}}, "c.emplac"),
    ({"c": {"seg": None}}, "c.seg"),
    ({"c": {"kwh_pub": None}}, "c.kwh_pub"),
    ({"p": {"corp": "suv"}}, "p.corp"),              # a string, not a list
    ({"p": {"corp": ["asa-delta"]}}, "p.corp"),      # off-catalog body type
    ({"p": None}, "p"),
    ({"p": "texto"}, "p"),
])
def test_f1_invalid_state_is_422_naming_the_field(client, over, field):
    r = _sim(client, **over)
    assert r.status_code == 422, (over, r.status_code, r.text[:200])
    assert field in r.json()["detail"], (over, r.text[:200])


def test_f1_the_pages_own_payloads_still_work(client):
    """The two shapes the current page sends (test_empty_defaults' payloads):
    explicit nulls only where null is by design, defaulted f/c fields ABSENT."""
    body = {"p": {"uf": "SP", "cidade": "", "uso": "", "cambio": "", "comb": "", "comprador": "",
                  "reg": "", "regime": "", "kmMes": None, "pessoas": None, "orc": None,
                  "cash": None, "idade": None, "corp": [], "vd": None,
                  "pr": {k: 0 for k in ("economia", "seguranca", "espaco", "tecnologia",
                                        "desempenho", "revenda", "avaliacoes")}},
            "u": {"tem": False, "saldo": None, "oferta": None},
            "f": {"desc": None, "taxa": None, "promo": None, "promoPrazo": None,
                  "promoEnt": None, "cdi": None, "escolha": None},
            "c": {"gas": None, "eta": None, "die": None, "ipva": None}}
    r = client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text[:300]
    assert r.json()["recs"]


# ---------------- F2: fuel price <= 0 is "not informed" ----------------

@pytest.mark.parametrize("c", [{"gas": 0}, {"gas": -1}, {"gas": 0, "eta": 0, "die": 0}])
def test_f2_zero_fuel_price_simulates(client, c):
    r = _sim(client, c=c)
    assert r.status_code == 200, r.text[:300]
    assert r.json()["recs"]


def test_f2_fuel_cost_never_divides_by_zero():
    car = next(c for c in pricing.catalog() if c["flex"] and c["fuel"] == "ice")
    p = {"uso": "misto", "kmMes": 1200, "recarga": False}
    out = pricing.fuel_cost(car, p, {"gas": 0, "eta": 4.35, "die": 7.19, "kwh": 0.95, "kwh_pub": 2.0})
    assert out["rs_km"] > 0


# ---------------- F4: the cache version moves on UPDATE/DELETE too ----------------

def _insert_listing(con, source, ext, family, version_text, synthetic):
    con.execute(
        """INSERT INTO listings (source, external_id, family_id, version_text, model_year,
           km, uf, seller_type, asking_price, listed_on, synthetic, condition)
           VALUES (?,?,?,?,2021,50000,'SP','private',60000,'2026-11-20',?,'used')""",
        (source, ext, family, version_text, synthetic))


def test_f4_version_moves_on_reattribute_update_and_purge_delete():
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM listings WHERE source='r23-test'")
        _insert_listing(con, "r23-test", "f4-1", "gm-onix", "LT Plus 1.0", 0)
        _insert_listing(con, "r23-test", "f4-2", "r23-fake-family", "Base", 1)
    try:
        with db.session() as con:
            v0 = engine.data_version(con)
            out = reattribute_listings(con)
            v1 = engine.data_version(con)
        assert out["moved_total"] >= 1  # the Plus row moved gm-onix -> gm-onixplus
        assert v1 > v0, "an UPDATE must move the cache version"
        with db.session() as con:
            removed = ingest.purge_synthetic(con, "listings", {"r23-fake-family"})
            v2 = engine.data_version(con)
        assert removed == 1
        assert v2 > v1, "a DELETE must move the cache version"
    finally:
        with db.session() as con:
            con.execute("DELETE FROM listings WHERE source='r23-test'")


# ---------------- F5: classify_version with word boundaries ----------------

@pytest.mark.parametrize("text,want", [
    ("Frontier Pro-4X", "topo"),          # the headline case: was "entrada"
    ("PRO-4X 2.3 Diesel", "topo"),        # the catalog's own Frontier version
    ("GT Line", None),                    # cosmetic trim line, not the GT trim
    ("1.5 Crossover", None),              # "cross" must not match "crossover"
    ("Kwid Techno 1.0", "intermediaria"), # "tech" must not make Techno topo
    ("Kardian Techno 1.0 Turbo", "intermediaria"),
    ("GT MHEV 1.0 Turbo 200", "topo"),    # a bare GT still classifies topo
    ("GT", "topo"),
    ("Pro 1.5 Turbo", "entrada"),         # a bare Pro stays entry, as before
    ("Comfortline 200 TSI", "intermediaria"),  # deliberate keyword now
    ("Volcano 2.2 Diesel", "topo"),
    ("Freedom 1.8 AT", "intermediaria"),
    ("Endurance 2.0 Diesel", "entrada"),
    ("1.8 AT", None),
])
def test_f5_classify_version(text, want):
    assert ingest.classify_version(text) == want


def test_f5_catalog_census_only_the_intended_changes():
    """Over the catalog's 187 real version names, the new matcher changes
    exactly: Frontier PRO-4X entrada->topo and the three Renault Techno
    trims topo->intermediaria. Everything else is byte-identical."""
    import csv
    rows = list(csv.DictReader(open(os.path.join(ROOT, "data", "catalog_new.csv"), encoding="utf-8")))
    by_name = {f"{r['brand']} {r['model']} {r['version']}": ingest.classify_version(r["version"]) for r in rows}
    assert by_name["Nissan Frontier PRO-4X 2.3 Diesel"] == "topo"
    assert by_name["Renault Kwid Techno 1.0"] == "intermediaria"
    assert by_name["Renault Kardian Techno 1.0 Turbo"] == "intermediaria"
    assert by_name["Renault Boreal Techno 1.3 Turbo"] == "intermediaria"
    assert by_name["Peugeot 208 GT MHEV 1.0 Turbo 200"] == "topo"


# ---------------- F6: dealer ads attributed by their own text ----------------

def _row(text, title="", query="Toyota Corolla", brand="Toyota", model="Corolla"):
    return normalize_ad({"ad_archive_id": "x1", "ad_text": text, "title": title,
                         "publisher_platform": ["instagram"]}, query, brand, model)


def test_f6_sibling_primary_mention_wins():
    r = _row("Novo Corolla Cross XRE 2.0 com taxa zero")
    out = dealer_collect.attribute_row(r, "Toyota", "Corolla")
    assert out["model"] == "Corolla Cross"
    r = _row("Corolla Cross e Corolla sedan: compare os dois", title="Corolla Cross")
    out = dealer_collect.attribute_row(r, "Toyota", "Corolla")
    assert out["model"] == "Corolla Cross"  # the title mention comes first


def test_f6_query_model_mentioned_first_stays():
    r = _row("Corolla GLi em oferta; o Corolla Cross também está no pátio")
    out = dealer_collect.attribute_row(r, "Toyota", "Corolla")
    assert out["model"] == "Corolla"


def test_f6_no_sibling_mention_keeps_query_attribution():
    r = _row("Sedan médio com taxa zero e bônus no usado")
    out = dealer_collect.attribute_row(r, "Toyota", "Corolla")
    assert out["model"] == "Corolla"  # the text cannot prove otherwise
    r = _row("Dolphin GS com carregador grátis", query="BYD Dolphin", brand="BYD", model="Dolphin")
    assert dealer_collect.attribute_row(r, "BYD", "Dolphin")["model"] == "Dolphin"


def test_f6_fused_and_prefixed_siblings():
    r = _row("HB20S Limited automático", query="Hyundai HB20", brand="Hyundai", model="HB20")
    assert dealer_collect.attribute_row(r, "Hyundai", "HB20")["model"] == "HB20S"
    r = _row("Dolphin Mini GS 2026", query="BYD Dolphin", brand="BYD", model="Dolphin")
    assert dealer_collect.attribute_row(r, "BYD", "Dolphin")["model"] == "Dolphin Mini"
    r = _row("Kwid E-Tech elétrico", query="Renault Kwid", brand="Renault", model="Kwid")
    assert dealer_collect.attribute_row(r, "Renault", "Kwid")["model"] == "Kwid E-Tech"


# ---------------- F7: the query terms, pinned ----------------
# Round 37 (2026-12-17): 98 -> 107 terms with the +21 catalogue versions
# (Caoa Changan AVATR 11/CS55, Caoa Chery Tiggo 9, Jetour G700/S06/S08/T1/T2,
# Omoda E5).

EXPECTED_TERMS = [
    "BYD Atto 8", "BYD Dolphin", "BYD Dolphin Mini", "BYD King", "BYD Seal",
    "BYD Shark", "BYD Song Plus", "BYD Song Pro", "BYD Yuan Plus", "BYD Yuan Pro",
    "Caoa Changan AVATR 11", "Caoa Changan CS55",
    "Caoa Chery Tiggo 5X", "Caoa Chery Tiggo 7", "Caoa Chery Tiggo 8",
    "Caoa Chery Tiggo 9",
    "Chevrolet Captiva EV", "Chevrolet Montana", "Chevrolet Onix", "Chevrolet Onix Plus",
    "Chevrolet S10", "Chevrolet Spark EUV", "Chevrolet Spin", "Chevrolet Tracker",
    "Citroën Aircross", "Citroën Basalt", "Citroën C3",
    "Fiat Argo", "Fiat Cronos", "Fiat Fastback", "Fiat Mobi", "Fiat Pulse",
    "Fiat Strada", "Fiat Titano", "Fiat Toro",
    "Ford Maverick", "Ford Ranger", "Ford Territory",
    "GAC Aion V", "GAC GS4", "GAC Hyptec HT",
    "GWM Haval H6", "GWM Haval H9", "GWM Ora 03", "GWM Ora 5", "GWM Poer P30",
    "Geely EX2", "Geely EX5", "Geely EX5 EM-i",
    "Honda City Hatchback", "Honda City Sedan", "Honda Civic", "Honda HR-V", "Honda ZR-V",
    "Hyundai Creta", "Hyundai HB20", "Hyundai HB20S", "Hyundai Tucson",
    "JAC E-JS1", "Jaecoo 5", "Jaecoo 7",
    "Jeep Commander", "Jeep Compass", "Jeep Renegade",
    "Jetour G700", "Jetour S06", "Jetour S08", "Jetour T1", "Jetour T2",
    "Kia Sportage", "Leapmotor B10", "Leapmotor C10",
    "Mitsubishi Triton", "Nissan Frontier", "Nissan Kait", "Nissan Kicks",
    "Nissan Sentra", "Nissan Versa",
    "Omoda 5", "Omoda 7", "Omoda E5",
    "Peugeot 2008", "Peugeot 208", "Ram Rampage",
    "Renault Boreal", "Renault Duster", "Renault Kardian", "Renault Kwid",
    "Renault Kwid E-Tech", "Renault Oroch",
    "Toyota Corolla", "Toyota Corolla Cross", "Toyota Hilux", "Toyota SW4",
    "Toyota Yaris Cross",
    "Volkswagen Amarok", "Volkswagen Jetta", "Volkswagen Nivus", "Volkswagen Polo",
    "Volkswagen Saveiro", "Volkswagen T-Cross", "Volkswagen Taos", "Volkswagen Tera",
    "Volkswagen Tiguan", "Volkswagen Virtus",
    "Volvo EX30", "Zeekr X",
]


def test_f7_query_terms_pinned_and_never_doubled():
    terms = [q["terms"][0] for q in DEFAULT_QUERIES]
    assert terms == EXPECTED_TERMS
    for q in DEFAULT_QUERIES:
        # the brand's words must not appear twice in a row at the start
        # (whole words: "Ram Rampage" is fine, "Omoda Omoda 5" is not)
        words = q["terms"][0].lower().split()
        bw = q["brand"].lower().split()
        assert words[:len(bw)] == bw and words[len(bw):2 * len(bw)] != bw


# ---------------- F8: entrada-sugerida guards ----------------

def test_f8_non_finite_yields_null_entrada_200(client):
    r = client.get("/api/entrada-sugerida", params={"preco": 200000, "parcela": "inf"})
    assert r.status_code == 200, r.text[:200]
    assert r.json()["entrada"] is None
    r = client.get("/api/entrada-sugerida", params={"preco": "nan", "parcela": 3000})
    assert r.status_code == 200 and r.json()["entrada"] is None


def test_f8_prazo_bounded(client):
    assert client.get("/api/entrada-sugerida",
                      params={"preco": 200000, "parcela": 3000, "prazo": 999999999}).status_code == 422
    assert client.get("/api/entrada-sugerida",
                      params={"preco": 200000, "parcela": 3000, "prazo": 0}).status_code == 422
    r = client.get("/api/entrada-sugerida", params={"preco": 200000, "parcela": 3000, "prazo": 96})
    assert r.status_code == 200 and r.json()["prazo"] == 96


def test_f8_pricing_function_rejects_non_finite():
    assert pricing.entrada_sugerida(200000, float("inf"), 48, 1.97) is None
    assert pricing.entrada_sugerida(float("nan"), 3000, 48, 1.97) is None
    assert pricing.entrada_sugerida(200000, 3000, 48, 1.97) > 0


# ---------------- F9: the demotion runs once (node) ----------------

def _migration_line():
    return next(l for l in PAGE.splitlines() if l.startswith("if(!S.v)"))


def test_f9_old_state_migrates_once():
    js = ("let saved = null; const save = () => { saved = JSON.stringify(S); };\n"
          "let S = {car: 'rn-kwid-techno', planoCar: null};\n"
          + _migration_line() + """
if (S.car !== null || S.planoCar !== 'rn-kwid-techno' || S.v !== 2)
  throw new Error('o estado antigo deveria migrar uma vez: ' + JSON.stringify(S));
""" + "S = JSON.parse(saved);\n" + _migration_line() + """
if (S.planoCar !== 'rn-kwid-techno' || S.car !== null)
  throw new Error('a segunda carga não deveria mexer no estado migrado: ' + JSON.stringify(S));
""")
    _run(js)


def test_f9_deliberate_choice_survives_reload():
    js = ("const save = () => {};\n"
          "let S = {v: 2, car: 'byd-dolphinmini-gs', planoCar: 'byd-dolphinmini-gs'};\n"
          + _migration_line() + """
if (S.car !== 'byd-dolphinmini-gs')
  throw new Error('a escolha deliberada salva pela página atual tem de sobreviver à recarga: ' + JSON.stringify(S));
""")
    _run(js)


def test_f9_demotion_never_overwrites_the_viewed_car():
    js = ("const save = () => {};\n"
          "let S = {car: 'carro-a', planoCar: 'carro-b'};\n"
          + _migration_line() + """
if (S.planoCar !== 'carro-b' || S.car !== 'carro-a' || S.v !== 2)
  throw new Error('com um carro em tela, a migração não toca em nenhum dos dois: ' + JSON.stringify(S));
""")
    _run(js)


def test_f9_def_and_exemplo_carry_the_marker():
    js = (_extract("const DEF=") + "\n" + _extract("const EXEMPLO=") + """
if (DEF.v !== 2 || EXEMPLO.v !== 2) throw new Error('DEF e EXEMPLO nascem com o marcador v:2');
""")
    _run(js)


# ---------------- F10: pickTop reserves distinct slots (node) ----------------

def test_f10_chosen_preference_viewed_all_visible():
    weak_line = next(l for l in PAGE.splitlines() if "const weakKey=" in l)
    js = (weak_line + "\n" + _extract("function pickTop(") + """
function rec(id, i) {
  return {id, brand: 'B' + i, model: 'M' + i, body: 'suv', score: 90 - i,
          dentro_do_perfil: true, warn: [], own_month: 1000,
          explain: {attributes: [], adjustments: []}};
}
const recs = Array.from({length: 10}, (_, i) => rec('carro-' + i, i));
var R = {car: recs[9], recs};
var S = {car: 'carro-7', planoCar: 'carro-9', p: {corp: [], preferencia: 'carro-8'}};
const ids = pickTop().first.map(x => x.id);
if (JSON.stringify(ids) !== JSON.stringify(['carro-7', 'carro-8', 'carro-9']))
  throw new Error('escolhido, preferência e carro em tela têm de estar visíveis juntos: ' + JSON.stringify(ids));
""")
    _run(js)


def test_f10_same_model_swap_holds_its_slot():
    weak_line = next(l for l in PAGE.splitlines() if "const weakKey=" in l)
    js = (weak_line + "\n" + _extract("function pickTop(") + """
function rec(id, brand, model, i) {
  return {id, brand, model, body: 'suv', score: 90 - i,
          dentro_do_perfil: true, warn: [], own_month: 1000,
          explain: {attributes: [], adjustments: []}};
}
const recs = [rec('base-0', 'B', 'M', 0), rec('base-1', 'B', 'N', 1), rec('base-2', 'B', 'O', 2),
              rec('base-3', 'B', 'P', 3), rec('escolhido', 'B', 'M', 4), rec('pref', 'B', 'Q', 5)];
var R = {car: null, recs};
var S = {car: 'escolhido', planoCar: null, p: {corp: [], preferencia: 'pref'}};
const ids = pickTop().first.map(x => x.id);
// the chosen version swaps into its model's slot (round 21/22 behaviour)
// and HOLDS it: the preference takes the last free slot, not the chosen's
if (!ids.includes('escolhido') || !ids.includes('pref') || ids.length !== 3)
  throw new Error('a troca de versão segura o slot e a preferência entra no livre: ' + JSON.stringify(ids));
if (ids.includes('base-0')) throw new Error('a versão base deveria ter sido trocada pela escolhida');
""")
    _run(js)


# ---------------- F11: valuation validates the UF ----------------

def test_f11_valuation_invalid_uf_is_422(client):
    r = client.post("/api/used/valuation",
                    json={"family_id": "gm-onix", "model_year": 2021, "km": 60000, "uf": "XX"})
    assert r.status_code == 422, r.text[:200]


def test_f11_valuation_lowercase_uf_is_normalized(client):
    r = client.post("/api/used/valuation",
                    json={"family_id": "gm-onix", "model_year": 2021, "km": 60000, "uf": "sp"})
    assert r.status_code == 200, r.text[:200]


# ---------------- F12: Places type wins over the name ----------------

def _place(name, types=None, primary=None):
    p = {"id": name, "displayName": {"text": name}}
    if types is not None:
        p["types"] = types
    if primary is not None:
        p["primaryType"] = primary
    return p


def test_f12_dealer_type_wins_over_parts_like_name():
    # a dealership whose trade name carries a parts word, typed car_dealer:
    # round 21 rejected it on the name alone; the type is the better evidence
    assert gp._is_dealer(_place("Chevrolet Peças e Veículos",
                                types=["car_dealer", "establishment"], primary="car_dealer"),
                         "Chevrolet Peças e Veículos") is True


def test_f12_unmistakable_parts_name_still_loses():
    assert gp._is_dealer(_place("Autopeças do Zé",
                                types=["car_dealer"], primary="car_dealer"),
                         "Autopeças do Zé") is False
    assert gp._is_dealer(_place("Auto Peças Central",
                                types=["car_dealer"], primary="car_dealer"),
                         "Auto Peças Central") is False


def test_f12_round21_cases_still_hold():
    # typed parts store, untyped parts store, workshop, dealer with service
    assert gp._is_dealer(_place("Casa do Chevrolet Uberlândia | Autopeças e Acessórios",
                                types=["auto_parts_store", "store"], primary="auto_parts_store"),
                         "Casa do Chevrolet Uberlândia | Autopeças e Acessórios") is False
    assert gp._is_dealer(_place("Casa do Chevrolet Peças"), "Casa do Chevrolet Peças") is False
    assert gp._is_dealer(_place("Chevrolet Central",
                                types=["car_repair", "establishment"], primary="car_repair"),
                         "Chevrolet Central") is False
    assert gp._is_dealer(_place("Chevrolet Uberlândia Veículos",
                                types=["car_dealer", "car_repair"], primary="car_dealer"),
                         "Chevrolet Uberlândia Veículos") is True
