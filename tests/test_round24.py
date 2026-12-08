"""Round 24 — qualified dealer offers (especificacao-ofertas.md).

Part A is the qualification (app/dealer_ads/qualify.py): cluster of
>= 3 advertisers within +-5%, sanity ceiling, P25 cross-check against
the app's own 0km listings, recency of 30 days, probable-used and
direct-sale ads out, conditions at >= 2 advertisers, quarantine counted
by reason. Part B is display only: the /api/simulate "ofertas" block
(badge per car, plan detail, "pode te fazer mudar") — and the integrity
rule over everything: offers never change score, order, anchor or
valuation, proven here by diffing full simulate responses with and
without a seeded registry.
"""
import json
import os
import subprocess
import tempfile
from datetime import date, datetime, timedelta, timezone

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import db, pricing
from app.dealer_ads import qualify
from app.dealer_ads.offers import extract_offer
from app.main import app

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()

SWEEP = "2026-12-08T19:11:38+00:00"
RECENT = "2026-12-05"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _wipe(con):
    con.execute("DELETE FROM dealer_ads")
    con.execute("DELETE FROM dealer_ad_runs")
    con.execute("DELETE FROM dealer_offers")
    con.execute("DELETE FROM dealer_offer_quarantine")


def _run_row(con, finished=SWEEP):
    con.execute(
        "INSERT INTO dealer_ad_runs (source, started_at, finished_at, ads_seen, "
        "ads_new, ads_updated, queries, status, error) VALUES "
        "('apify-meta-ad-library', ?, ?, 100, 100, 0, 98, 'ok', NULL)",
        (finished, finished))


_seq = [0]


def _ad(con, brand, model, page, price, *, confianca="alta", usado=0, canal=0,
        started=RECENT, local=None, tz=0, bonus=None, ipva=0, emplac=0,
        parcela=None):
    _seq[0] += 1
    aid = f"r24-{_seq[0]}"
    con.execute(
        """INSERT INTO dealer_ads (source, ad_archive_id, query, brand, model,
             platform, page_name, page_id, ad_text, title, cta_text, link_url,
             ad_library_url, creative_type, media_urls, started_on, ended_on,
             is_active, first_seen, last_seen, raw_json, preco_anunciado,
             preco_de, parcela_anunciada, prazo_parcelas, taxa_zero, bonus_rs,
             ipva_gratis, emplac_gratis, preco_confianca, valores_extraidos,
             local_inferido, provavel_usado, canal_direto)
           VALUES ('t', ?, ?, ?, ?, 'instagram', ?, ?, 'texto', 'titulo', '',
             '', ?, 'IMAGE', '[]', ?, NULL, 1, ?, ?, '{}', ?, NULL, ?, NULL,
             ?, ?, ?, ?, ?, '[]', ?, ?, ?)""",
        (aid, f"{brand} {model}", brand, model, page, f"pid-{page}",
         f"https://www.facebook.com/ads/library/?id={aid}", started,
         started + "T00:00:00+00:00", "2026-12-08T10:00:00+00:00",
         price, parcela, 1 if tz else 0, bonus, 1 if ipva else 0,
         1 if emplac else 0, confianca, local, usado, canal))


def _qualify(ads_by_model, sweep=SWEEP):
    """Seed the given {(brand, model): [ad-kwargs]} and qualify."""
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, sweep)
        for (brand, model), ads in ads_by_model.items():
            for kw in ads:
                _ad(con, brand, model, **kw)
        out = qualify.qualify_all(con)
        reg = qualify.load_registry(con)
        quar = qualify.quarantine_counts(con)
    return out, reg, quar


def _cluster(preco, pages=("Loja A", "Loja B", "Loja C"), **kw):
    return [dict(page=pg, price=preco, **kw) for pg in pages]


# ---------------- A4: new text signals ----------------

def test_usado_new_signals():
    assert extract_offer("Kwid 2024, única unidade, aproveite")["provavel_usado"]
    assert extract_offer("Strada com apenas 12.000 km rodados")["provavel_usado"]
    assert extract_offer("Toro com 45 mil km, revisões na concessionária")["provavel_usado"]
    assert extract_offer("Preço abaixo da FIPE, só esta semana")["provavel_usado"]
    assert extract_offer("Consórcio contemplado, carta de R$ 80.000")["provavel_usado"]
    stale = date.today().year - 3
    assert extract_offer(f"Hilux {stale} impecável")["provavel_usado"]


def test_usado_signals_do_not_flag_new_car_talk():
    # "0 km" is the new-car claim itself; a bare range figure is an EV's
    # autonomy, not an odometer; last model year is legitimate 0km stock.
    assert not extract_offer("Dolphin Mini 0 km, zero km, a pronta entrega")["provavel_usado"]
    assert not extract_offer("Elétrico com autonomia de 450 km na cidade")["provavel_usado"]
    last_year = date.today().year - 1
    assert not extract_offer(f"Novo Kicks {last_year} 0 km, a partir de R$ 119.990")["provavel_usado"]


def test_canal_direto_signals():
    assert extract_offer("Condições especiais para CNPJ, fale com nossa equipe")["canal_direto"]
    assert extract_offer("Venda direta de fábrica para frotista")["canal_direto"]
    assert extract_offer("Preço especial para produtor rural")["canal_direto"]
    assert extract_offer("Preço PcD com isenção de IPI: R$ 89.990")["canal_direto"]
    # a plain PcD mention next to a retail price is NOT the direct channel
    assert not extract_offer("Novo Versa a partir de R$ 105.990. Temos condições para PcD, consulte.")["canal_direto"]
    assert not extract_offer("Novo Onix a partir de R$ 89.990 à vista")["canal_direto"]


# ---------------- Part A: qualification ----------------

def test_cluster_of_three_qualifies_at_its_lowest_price():
    out, reg, quar = _qualify({("Renault", "Boreal"): [
        dict(page="Loja A", price=150000.0), dict(page="Loja B", price=152000.0),
        dict(page="Loja C", price=155000.0), dict(page="Loja D", price=190000.0)]})
    e = reg[("Renault", "Boreal")]
    assert e["preco_oferta"] == 150000.0
    assert e["n_anunciantes"] == 3
    assert e["desconto_pct"] == pytest.approx(25.7, abs=0.1)
    assert quar.get("sem_cluster") == 1  # the R$ 190 mil ad stands alone


def test_two_advertisers_do_not_make_an_offer():
    out, reg, quar = _qualify({("Renault", "Boreal"): _cluster(150000.0, ("Loja A", "Loja B"))})
    assert ("Renault", "Boreal") not in reg
    assert quar.get("sem_cluster") == 2


def test_band_splits_clusters_and_the_biggest_wins():
    out, reg, quar = _qualify({("Renault", "Boreal"): [
        dict(page="Loja A", price=170000.0),
        dict(page="Loja B", price=150000.0), dict(page="Loja C", price=152000.0),
        dict(page="Loja D", price=155000.0)]})
    assert reg[("Renault", "Boreal")]["preco_oferta"] == 150000.0
    assert quar.get("sem_cluster") == 1  # the lone R$ 170 mil ad


def test_ceiling_needs_five_advertisers():
    # tabela_min of the Boreal is R$ 201.990; R$ 120 mil is -40,6% (beyond 35%)
    four = _cluster(120000.0, ("A", "B", "C", "D"))
    out, reg, quar = _qualify({("Renault", "Boreal"): four})
    assert ("Renault", "Boreal") not in reg
    assert quar.get("teto_sanidade") == 4
    five = _cluster(120000.0, ("A", "B", "C", "D", "E"))
    out, reg, quar = _qualify({("Renault", "Boreal"): five})
    assert reg[("Renault", "Boreal")]["preco_oferta"] == 120000.0


def test_below_listings_p25_needs_five_advertisers():
    db.init_db()
    with db.session() as con:
        fam = con.execute("SELECT family_id FROM used_families WHERE brand='Renault' "
                          "AND model='Boreal'").fetchone()["family_id"]
        con.execute("DELETE FROM listings WHERE family_id=?", (fam,))
        for i in range(8):  # the app's own 0km base asks ~R$ 180 mil
            con.execute(
                "INSERT INTO listings (source, external_id, family_id, model_year, "
                "km, uf, seller_type, asking_price, listed_on, condition) VALUES "
                "('t', ?, ?, 2026, 0, 'SP', 'dealer', 180000, '2026-12-01', 'new')",
                (f"p25-{i}", fam))
    out, reg, quar = _qualify({("Renault", "Boreal"): _cluster(150000.0)})
    assert ("Renault", "Boreal") not in reg  # 150 mil < P25 180 mil, only 3 lojas
    assert quar.get("cruzamento_p25") == 3
    out, reg, quar = _qualify({("Renault", "Boreal"): _cluster(150000.0, ("A", "B", "C", "D", "E"))})
    assert reg[("Renault", "Boreal")]["abaixo_p25"] == 1
    with db.session() as con:  # leave the shared base as it was
        con.execute("DELETE FROM listings WHERE source='t'")


def test_recency_window_is_30_days_from_the_sweep():
    old = _cluster(150000.0, started="2026-10-20")  # 49 days before the sweep
    out, reg, quar = _qualify({("Renault", "Boreal"): old})
    assert ("Renault", "Boreal") not in reg
    assert quar.get("recencia") == 3


def test_used_direct_and_low_confidence_ads_never_count():
    ads = _cluster(150000.0, ("A", "B")) + [
        dict(page="C", price=150000.0, usado=1),
        dict(page="D", price=150000.0, canal=1),
        dict(page="E", price=150000.0, confianca="baixa")]
    out, reg, quar = _qualify({("Renault", "Boreal"): ads})
    assert ("Renault", "Boreal") not in reg  # only 2 eligible advertisers
    assert quar.get("usado") == 1
    assert quar.get("canal_direto") == 1
    assert quar.get("confianca_baixa") == 1


def test_conditions_qualify_with_two_advertisers_and_no_price():
    ads = [dict(page="A", price=None, tz=1), dict(page="B", price=None, tz=1, ipva=1),
           dict(page="C", price=None, ipva=1)]
    out, reg, quar = _qualify({("Nissan", "Kait"): ads})
    e = reg[("Nissan", "Kait")]
    assert e["preco_oferta"] is None
    assert e["taxa_zero_lojas"] == 2
    assert e["ipva_gratis_lojas"] == 2
    out, reg, quar = _qualify({("Nissan", "Kait"): [dict(page="A", price=None, tz=1)]})
    assert ("Nissan", "Kait") not in reg  # one advertiser is not a condition


def test_sweep_freshness_cutoff_is_21_days():
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, "2026-12-08T19:00:00+00:00")
        assert qualify.sweep_freshness(con, today=date(2026, 12, 29))[0] is True
        assert qualify.sweep_freshness(con, today=date(2026, 12, 30))[0] is False


# ---------------- Part B: simulate display + integrity ----------------

BASE = {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 4, "cash": 20000},
        "u": {"tem": False}, "f": {"prazo": 48}, "c": {}}
BOREAL_ID = "rn-boreal-techno"


def _seed_live_registry():
    """A registry as of *now* (fresh for the real clock): a 3-dealer
    Boreal cluster at R$ 150 mil, one advertiser in Goiânia/GO."""
    now = datetime.now(timezone.utc)
    sweep = now.isoformat(timespec="seconds")
    started = (now.date() - timedelta(days=3)).isoformat()
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, sweep)
        for pg, local in (("Renault Tecar Goiânia", "Goiânia/GO"),
                          ("Renault Leauto", None), ("Renault Prime", None)):
            _ad(con, "Renault", "Boreal", pg, 150000.0, started=started, local=local)
        qualify.qualify_all(con)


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


def test_simulate_badge_plano_and_integrity(client):
    db.init_db()
    with db.session() as con:
        _wipe(con)
        qualify.qualify_all(con)
    sem = _sim(client, car=BOREAL_ID)
    assert sem["ofertas"] is None
    _seed_live_registry()
    com = _sim(client, car=BOREAL_ID)
    of = com["ofertas"]
    assert of is not None
    assert of["por_carro"][BOREAL_ID]["preco"] == 150000.0
    assert "Anunciado a partir de" in of["por_carro"][BOREAL_ID]["selo"]
    assert of["plano"]["preco"] == 150000.0
    assert of["plano"]["n_concessionarias"] == 3
    assert of["plano"]["anunciante_proxima"]["local"] == "Goiânia/GO"
    assert of["plano"]["anunciante_proxima"]["km"] <= 1  # same city
    # INTEGRITY: ranking, anchor, plan car, finance and valuation are
    # identical with and without the offers block
    for key in ("recs", "ancora", "car", "finance", "used", "cabe_no_bolso"):
        assert com[key] == sem[key], key


def test_simulate_offers_vanish_with_a_stale_sweep(client):
    _seed_live_registry()
    with db.session() as con:
        old = (datetime.now(timezone.utc) - timedelta(days=25)).isoformat(timespec="seconds")
        con.execute("UPDATE dealer_ad_runs SET finished_at=?, started_at=?", (old, old))
    r = _sim(client, car=BOREAL_ID)
    assert r["ofertas"] is None


def test_switch_block_fires_on_a_big_installment_gap(client):
    _seed_live_registry()
    # plan car: Corolla Cross XRX Hybrid (R$ 223.790) financed in 48x;
    # the Boreal's announced R$ 150 mil must cut the installment hard.
    r = _sim(client, car="tyt-ccross-xrx-hev")
    troca = (r["ofertas"] or {}).get("troca") or []
    boreal = [t for t in troca if t["model"] == "Boreal"]
    assert boreal, f"troca={troca}"
    b = boreal[0]
    assert b["economia_mes"] >= 150 or b["parcela_oferta"] <= b["parcela_atual"] * 0.92
    assert b["na_sua_regiao"] is True  # a Goiânia/GO advertiser, buyer in GO
    assert len(troca) <= 2


def test_switch_block_never_suggests_the_plan_car_itself(client):
    _seed_live_registry()
    r = _sim(client, car=BOREAL_ID)
    troca = (r["ofertas"] or {}).get("troca") or []
    assert all(t["model"] != "Boreal" for t in troca)


def test_switch_block_respects_the_declared_gearbox():
    """Direct call of the display builder with fabricated recs: the
    cheapest Strada is manual; a buyer who declared cambio=auto must
    never be offered it, however good the announced price."""
    from app.main import _ofertas_display
    now = datetime.now(timezone.utc)
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, now.isoformat(timespec="seconds"))
        started = (now.date() - timedelta(days=2)).isoformat()
        for pg in ("Loja A", "Loja B", "Loja C"):
            _ad(con, "Fiat", "Strada", pg, 90000.0, started=started)
        qualify.qualify_all(con)
    strada = next(c for c in pricing.catalog()
                  if c["brand"] == "Fiat" and c["model"] == "Strada" and c["trans"] == "manual")
    plan_car = pricing.car_by_id("tyt-ccross-xrx-hev")
    rec = {"id": strada["id"], "brand": "Fiat", "model": "Strada",
           "version": strada["version"], "price": strada["price"],
           "seats": 5, "body": "picape", "fuel": "ice", "fuel_label": "Flex",
           "trans": "manual", "pcd": {"elegivel": False}}
    fo = {"E": 20000.0, "emplacamento": 950.0, "options": []}
    chosen = {"parc": 4000.0, "n": 48}

    def st(cambio):
        return {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 2,
                      "comb": "indif", "cambio": cambio, "corp": [], "uso": "misto"},
                "f": {"prazo": 48, "taxa": 1.97, "tarifas": 1200.0},
                "u": {"tem": False}, "c": {}}

    out = _ofertas_display([rec], None, plan_car, st("indif"), fo, chosen)
    assert out and any(t["model"] == "Strada" for t in out["troca"])
    out = _ofertas_display([rec], None, plan_car, st("auto"), fo, chosen)
    assert not out or all(t["model"] != "Strada" for t in out["troca"])


def test_simulate_above_list_cluster_price_is_not_an_offer(client):
    """A corroborated cluster priced ABOVE the model's cheapest list
    (the ads price a dearer version) is data, not an offer: no badge,
    no plan price block."""
    now = datetime.now(timezone.utc)
    db.init_db()
    with db.session() as con:
        _wipe(con)
        _run_row(con, now.isoformat(timespec="seconds"))
        started = (now.date() - timedelta(days=2)).isoformat()
        for pg in ("Loja A", "Loja B", "Loja C"):
            _ad(con, "Renault", "Boreal", pg, 215000.0, started=started)
        qualify.qualify_all(con)
    r = _sim(client, car=BOREAL_ID)
    assert r["ofertas"] is None


def test_bonus_below_500_is_a_parsing_artifact_not_displayed():
    from app.main import _oferta_condicoes
    e = {"taxa_zero_lojas": 0, "bonus_lojas": 3, "bonus_rs": 45.0,
         "ipva_gratis_lojas": 0, "emplac_gratis_lojas": 0}
    assert "bonus" not in _oferta_condicoes(e)
    e["bonus_rs"] = 10000.0
    assert _oferta_condicoes(e)["bonus"]["valor"] == 10000.0


def test_admin_summary_carries_offers_and_quarantine(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-token")
    _seed_live_registry()
    r = client.get("/api/admin/dealer-ads", headers={"X-Admin-Token": "test-token"})
    assert r.status_code == 200
    d = r.json()
    assert any(o["model"] == "Boreal" for o in d["ofertas"])
    assert "quarentena" in d and "ofertas_frescas" in d


# ---------------- client hooks ----------------

def test_page_renders_the_offer_blocks():
    assert "ofertas.por_carro" in PAGE and "oferta" in PAGE
    assert "Oferta que pode te fazer mudar" in PAGE
    assert "function oOferta()" in PAGE
    assert "Preço anunciado em publicidade, coletado em" in PAGE


def test_oferta_block_renders_in_node():
    i = PAGE.index("function oOferta()")
    j = PAGE.index("const sumPag=")
    js = PAGE[i:j]
    harness = """
const esc=s=>String(s), brl=v=>'R$ '+v, nf=v=>String(v);
let R={ofertas:{plano:{preco:150000,tabela:201990,desconto_pct:25.7,
  n_concessionarias:3,ufs:['GO','DF'],coletado_em:'2026-12-08',
  condicoes:{taxa_zero:{lojas:4}},
  parcela_taxa_zero:{de:3200,para:2600,prazo:48,lojas:4},
  anunciante_proxima:{pagina:'Renault Tecar Goiânia',local:'Goiânia/GO',km:3},
  anuncio:{url:'https://example.com/ad',pagina:'Renault Tecar Goiânia',local:'Goiânia/GO'}}}};
""" + js + """
const html=oOferta();
for (const needle of ['R$ 150000','Taxa zero','R$ 3200','R$ 2600','Goiânia/GO','publicidade'])
  if (!html.includes(needle)) { console.error('missing: '+needle); process.exit(1); }
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(harness)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout
