"""Round 25 — the four display fixes from the round-24 offer review.

1. Switch-block body discipline: a buyer who declared pickup(s) gets
   pickups only (hard); any other cross-category firing carries an
   explicit "outra categoria" notice; same-category and no-declaration
   firings carry none.
2. A zero financed base reads as "cabe à vista com a sua entrada",
   never as a parcela that "cai para R$ 0" (text only — math pinned
   unchanged). The plan block cannot hit the case: its taxa-zero
   reprice runs on the plan car's own CDC base, and pricing.loan
   returns None for a non-positive base, so no zero installment is
   ever produced there.
3. The card badge has a 2% floor; a sub-2% qualified price still
   shows in the plan block as the chosen car's detail.
4. The plan block's "nearest advertiser" framing stops at 300 km;
   beyond that the block shows only the announced UFs.

Integrity (as in round 24): offers change no score, order, anchor or
valuation — the fixes touch only the ofertas display content.
"""
import json
import os
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import db, pricing
from app.dealer_ads import qualify
from app.main import _ofertas_display, app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _wipe(con):
    con.execute("DELETE FROM dealer_ads")
    con.execute("DELETE FROM dealer_ad_runs")
    con.execute("DELETE FROM dealer_offers")
    con.execute("DELETE FROM dealer_offer_quarantine")


def _run_row(con, finished):
    con.execute(
        "INSERT INTO dealer_ad_runs (source, started_at, finished_at, ads_seen, "
        "ads_new, ads_updated, queries, status, error) VALUES "
        "('apify-meta-ad-library', ?, ?, 100, 100, 0, 98, 'ok', NULL)",
        (finished, finished))


_seq = [1000]


def _ad(con, brand, model, page, price, *, started, local=None, tz=0):
    _seq[0] += 1
    aid = f"r25-{_seq[0]}"
    con.execute(
        """INSERT INTO dealer_ads (source, ad_archive_id, query, brand, model,
             platform, page_name, page_id, ad_text, title, cta_text, link_url,
             ad_library_url, creative_type, media_urls, started_on, ended_on,
             is_active, first_seen, last_seen, raw_json, preco_anunciado,
             preco_de, parcela_anunciada, prazo_parcelas, taxa_zero, bonus_rs,
             ipva_gratis, emplac_gratis, preco_confianca, valores_extraidos,
             local_inferido, provavel_usado, canal_direto)
           VALUES ('t', ?, ?, ?, ?, 'instagram', ?, ?, 'texto', 'titulo', '',
             '', ?, 'IMAGE', '[]', ?, NULL, 1, ?, ?, '{}', ?, NULL, NULL, NULL,
             ?, NULL, 0, 0, 'alta', '[]', ?, 0, 0)""",
        (aid, f"{brand} {model}", brand, model, page, f"pid-{page}",
         f"https://www.facebook.com/ads/library/?id={aid}", started,
         started + "T00:00:00+00:00", "2026-12-08T10:00:00+00:00",
         price, 1 if tz else 0, local))


def _seed(models_ads):
    """{(brand, model): [(page, price, local), ...]} -> qualified registry,
    fresh for the real clock."""
    now = datetime.now(timezone.utc)
    started = (now.date() - timedelta(days=2)).isoformat()
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, now.isoformat(timespec="seconds"))
        for (brand, model), ads in models_ads.items():
            for page, price, local in ads:
                _ad(con, brand, model, page, price, started=started, local=local)
        qualify.qualify_all(con)


def _cluster(preco, pages=("Loja A", "Loja B", "Loja C"), local=None):
    return [(pg, preco, local) for pg in pages]


# ---------------- fix 1 + 2: the switch block, called directly ----------------

def _rec(brand, model):
    c = min((c for c in pricing.catalog()
             if c["brand"] == brand and c["model"] == model),
            key=lambda c: c["price"])
    return {"id": c["id"], "brand": brand, "model": model,
            "version": c["version"], "price": c["price"],
            "seats": c["seats"], "body": c["body"], "fuel": c["fuel"],
            "fuel_label": "Flex", "trans": c["trans"],
            "pcd": {"elegivel": False}}


def _direct(corp, E=20000.0):
    """Boreal (SUV médio, cluster at R$ 150 mil) and Strada (pickup,
    cluster at R$ 90 mil) offered to a Corolla Cross plan; only the
    declared body types and the down payment vary."""
    _seed({("Renault", "Boreal"): _cluster(150000.0),
           ("Fiat", "Strada"): _cluster(90000.0)})
    plan_car = pricing.car_by_id("tyt-ccross-xrx-hev")
    st = {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 2,
                "comb": "indif", "cambio": "indif", "corp": corp,
                "uso": "misto"},
          "f": {"prazo": 48, "taxa": 1.97, "tarifas": 1200.0},
          "u": {"tem": False}, "c": {}}
    fo = {"E": E, "emplacamento": 950.0, "options": []}
    chosen = {"parc": 6000.0, "n": 48}
    out = _ofertas_display([_rec("Renault", "Boreal"), _rec("Fiat", "Strada")],
                           None, plan_car, st, fo, chosen)
    assert out is not None
    return {t["model"]: t for t in out["troca"]}


def test_pickup_declared_only_pickup_offers_fire():
    troca = _direct(["picape", "picapem"])
    assert "Strada" in troca
    assert "Boreal" not in troca  # João's case: no SUV for a pickup buyer


def test_cross_category_fires_with_the_notice():
    troca = _direct(["sedan", "hatch"])
    boreal = troca["Boreal"]
    assert boreal["aviso_categoria"]
    assert "outra categoria" in boreal["aviso_categoria"]
    assert "sedã/hatch" in boreal["aviso_categoria"]


def test_same_category_fires_without_notice():
    troca = _direct(["suvm"])
    assert troca["Boreal"]["aviso_categoria"] is None


def test_no_declared_type_no_notice_no_hard_rule():
    troca = _direct([])
    assert troca["Boreal"]["aviso_categoria"] is None
    assert "Strada" in troca  # nothing declared: pickups are not blocked


def test_zero_financed_base_reads_as_cash_fit():
    troca = _direct(["suvm"], E=200000.0)
    boreal = troca["Boreal"]
    assert boreal["a_vista"] is True
    assert boreal["parcela_oferta"] == 0  # math unchanged
    assert "cabe à vista" in boreal["texto"]
    assert "sem parcela" in boreal["texto"]
    assert "para R$ 0" not in boreal["texto"]
    assert "R$ 150.000" in boreal["texto"]   # the announced price
    assert "200.000" in boreal["texto"]      # against the buyer's entrada


def test_positive_financed_base_keeps_the_installment_text():
    troca = _direct(["suvm"])
    boreal = troca["Boreal"]
    assert boreal["a_vista"] is False
    assert boreal["parcela_oferta"] > 0
    assert "a parcela cai de" in boreal["texto"]


# ---------------- fix 3 + 4: badge floor and nearest framing ----------------

BASE = {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 4, "cash": 20000},
        "u": {"tem": False}, "f": {"prazo": 48}, "c": {}}
BOREAL_ID = "rn-boreal-techno"


def _sim(client, **over):
    import copy
    body = copy.deepcopy(BASE)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(body.get(k), dict):
            body[k].update(v)
        else:
            body[k] = v
    r = client.post("/api/simulate", json=body)
    assert r.status_code == 200, r.text[:400]
    return r.json()


def test_badge_floor_two_percent(client):
    # Boreal cluster at R$ 199 mil = -1,5% under the R$ 201.990 list:
    # qualified, shown in the plan block, but no badge anywhere.
    _seed({("Renault", "Boreal"): _cluster(
        199000.0, ("Loja A", "Loja B", "Loja C", "Loja D", "Loja E"))})
    r = _sim(client, car=BOREAL_ID)
    of = r["ofertas"]
    assert of is not None and of["plano"]["preco"] == 199000.0
    assert BOREAL_ID not in of["por_carro"]
    # a real discount (-25,7%) keeps its badge
    _seed({("Renault", "Boreal"): _cluster(150000.0)})
    r = _sim(client, car=BOREAL_ID)
    badge = r["ofertas"]["por_carro"][BOREAL_ID]
    assert badge["desconto_pct"] >= 2


def test_nearest_advertiser_beyond_300km_falls_back_to_ufs(client):
    _seed({("Renault", "Boreal"): [
        ("Loja A", 150000.0, "Manaus/AM"), ("Loja B", 150000.0, "Belém/PA"),
        ("Loja C", 150000.0, "Manaus/AM")]})
    r = _sim(client, car=BOREAL_ID)  # the buyer is in Goiânia/GO
    plano = r["ofertas"]["plano"]
    assert "anunciante_proxima" not in plano
    assert "AM" in plano["ufs"]


def test_nearest_advertiser_within_300km_is_shown(client):
    _seed({("Renault", "Boreal"): [
        ("Loja A", 150000.0, "Goiânia/GO"), ("Loja B", 150000.0, None),
        ("Loja C", 150000.0, None)]})
    r = _sim(client, car=BOREAL_ID)
    prox = r["ofertas"]["plano"]["anunciante_proxima"]
    assert prox["local"] == "Goiânia/GO" and prox["km"] <= 300


# ---------------- client hooks ----------------

def test_page_renders_the_round25_texts():
    assert "aviso_categoria" in PAGE
    assert "a_vista" in PAGE and "cabe à vista" in PAGE


def test_oferta_block_without_nearest_shows_only_ufs_in_node():
    i = PAGE.index("function oOferta()")
    j = PAGE.index("const sumPag=")
    js = PAGE[i:j]
    harness = """
const esc=s=>String(s), brl=v=>'R$ '+v, nf=v=>String(v);
let R={ofertas:{plano:{preco:150000,tabela:201990,desconto_pct:25.7,
  n_concessionarias:3,ufs:['AM','PA'],coletado_em:'2026-12-08',
  condicoes:{},anuncio:{url:'https://example.com/ad',pagina:'Loja',local:null}}}};
""" + js + """
const html=oOferta();
if (!html.includes('Anunciando em: AM, PA')) { console.error('missing UF fallback'); process.exit(1); }
if (html.includes('mais perto')) { console.error('nearest framing leaked'); process.exit(1); }
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(harness)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout
