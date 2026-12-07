"""Round-16 push B (phase 2): documented direct-sale ranges (item 3) and the
"why" of the median when it moves a lot (item 10).

Item 3: the 2026-12-07 re-search found NO published direct-sale source for
Hilux SRV/SRX for a rural producer, for the Jeep Compass (CNPJ) or for the
BYD Song Plus (CNPJ) — so no CSV row was added and the honest "no range"
behavior stands (see docs/venda-direta-descontos.md). What this file proves
is the other half of item 3: the Taos 17% row that has been in the CSV since
round 15, phase 3 was never verified live in anyone's ranking — here vd_range
returns it for the right buyer type and a CNPJ simulate applies the 17%.

Item 10: the trade-in block now carries the sample basis for the valued year
— the same by_year row GET /api/used/market/{family} reports (n, avg_km) —
plus one short line ("Avaliado com 72 anúncios, média de 147 mil km"). No
previous median is stored or shown (there is no history table); the
explanation is the current sample. The local test DB is the synthetic
bootstrap, so absolute live numbers differ — the tests assert the mechanism
and the relations, not live prices.

States are the round-14 persona payloads (rodada14_run.py). The local test DB
is the synthetic bootstrap, so absolute live numbers differ — the tests assert
the mechanism and the relations, not live prices.
"""
import os
import tempfile

# Like tests/test_round15_push_c.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing
from app import extras
from app import db
from app.valuation import engine
from app.valuation import median as median_mod

PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3, "avaliacoes": 3}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital",
         "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38, "garagem": True,
         "app": False, "bonus": None}
    d.update(kw)
    return d


def _u(fam, ano, km, saldo=0):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom", "dono": False, "rev": False,
            "hist": "nenhum", "saldo": saldo, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


_F = {"prazo": 48}
_C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0, "emplac": 950, "anos": 4,
      "ipva": None, "seg": 0, "assinatura": 0}


def _sim(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(_F), "c": dict(_C), "q": None, "comparar": []})


def _valdir():
    return _p(comprador="rural", regime="simples", vd=23, cidade="Sorriso", uf="MT", reg="interior",
              orc=330000, parcMax=6000, renda=45000, cash=100000, idade=51)


def _paulo_suvm():
    """Dr. Paulo, but asking for an SUV médio/grande: with his own corp
    (["suvm", "suv"]) the Taos is 18th locally (24th live in round 15), so
    the top-10 case needs the suvm-focused variant — same buyer, same budget,
    same trade-in, only the body filter narrowed to SUV médio/grande."""
    return _p(comprador="cnpj", regime="presumido", cidade="Curitiba", uf="PR", kmMes=1100,
              corp=["suvm", "suvg"], orc=240000, parcMax=5000, renda=30000, cash=80000, idade=47)


def _by_year_2019():
    """The fixture's own by_year row for Hilux 2019 — the expected sample basis,
    read from the fixture instead of hardcoding the live 72 ads."""
    ms = engine.market_stats("tyt-hilux")
    return next(r for r in ms["by_year"] if r["model_year"] == 2019)


# ---------- item 10: the sample basis of the trade-in ----------

def test_valdir_hilux_2019_carries_sample(client):
    """Valdir (Hilux 2019, 165 mil km): the trade-in block carries the sample
    basis for the valued year — the same n / avg_km the market tab reports for
    2019 — and the one-line explanation the buyer can read."""
    r = _sim(_valdir(), _u("tyt-hilux", 2019, 165000))
    used = r["used"]
    assert used["market_value"] is not None  # it valued; this is the valued case
    row = _by_year_2019()
    assert used["amostra_ano"]["n"] == row["n"]
    assert used["amostra_ano"]["avg_km"] == round(row["avg_km"])
    assert used["amostra_ano"]["avg_ask"] == round(row["avg_ask"])
    texto = used["amostra_texto"]
    assert texto == (f"Avaliado com {row['n']} anúncios, "
                     f"média de {round(row['avg_km'] / 1000)} mil km")
    assert "anúncios" in texto and "mil km" in texto


def test_valuation_endpoint_carries_sample(client):
    """POST /api/used/valuation returns the same sample basis and line — the
    endpoint response carries it, not only the simulate response."""
    resp = client.post("/api/used/valuation", json={"family_id": "tyt-hilux", "model_year": 2019,
                                                    "km": 165000, "uf": "MT"})
    assert resp.status_code == 200, resp.text
    out = resp.json()
    row = _by_year_2019()
    assert out["amostra_ano"]["n"] == row["n"]
    assert out["amostra_ano"]["avg_km"] == round(row["avg_km"])
    assert out["amostra_texto"] == (f"Avaliado com {row['n']} anúncios, "
                                    f"média de {round(row['avg_km'] / 1000)} mil km")


def _seed_thin_year(year, synthetic, kms, prices):
    """Six ads of one Hilux year with no bootstrap rows (the bootstrap starts
    in 2010): a thin sample, just above the 5-ad minimum. synthetic=1 rows are
    what the regression path counts; synthetic=0 rows are what the median
    path counts — the caller picks which path it is seeding for."""
    with db.session() as con:
        for i, (km, price) in enumerate(zip(kms, prices)):
            con.execute(
                """INSERT INTO listings
                   (source, external_id, family_id, model_year, km, uf, seller_type,
                    asking_price, listed_on, synthetic)
                   VALUES ('test-thin', ?, 'tyt-hilux', ?, ?, 'MT', 'private', ?, '2026-11-15', ?)""",
                (f"thin-{year}-{synthetic}-{i}", year, km, price, synthetic))


def _drop_thin_year(year):
    """The test DB is shared by the whole suite: leave it as found."""
    with db.session() as con:
        con.execute("DELETE FROM listings WHERE source='test-thin' AND model_year=?", (year,))


def test_thin_sample_renders(client):
    """A thin sample (n just above 5) still renders correctly: 6 ads, the
    line reads '6 anúncios' with their average km — no crash, no invented
    valuation, no empty text."""
    _seed_thin_year(2009, 1, [120000, 135000, 110000, 150000, 125000, 140000],
                    [95000, 100000, 105000, 98000, 102000, 108000])
    try:
        resp = client.post("/api/used/valuation", json={"family_id": "tyt-hilux", "model_year": 2009,
                                                        "km": 130000, "uf": "MT"})
        assert resp.status_code == 200, resp.text
        out = resp.json()
        assert out["market_value"] is not None
        assert out["amostra_ano"] == {"n": 6, "avg_km": 130000, "avg_ask": 101333}
        assert out["amostra_texto"] == "Avaliado com 6 anúncios, média de 130 mil km"
    finally:
        _drop_thin_year(2009)


def test_median_path_carries_sample(client):
    """The production (median) path carries the same fields: 6 real ads of a
    year with no bootstrap rows value on the median, with n_ads 6 and the
    sample line. Called directly — the test suite runs in regression mode,
    so the endpoint would dispatch to the regression path."""
    _seed_thin_year(2008, 0, [120000, 135000, 110000, 150000, 125000, 140000],
                    [95000, 100000, 105000, 98000, 102000, 108000])
    try:
        out = median_mod.value_used_median("tyt-hilux", 2008, 130000, "MT")
        assert out["n_ads"] == 6
        assert out["amostra_ano"] == {"n": 6, "avg_km": 130000, "avg_ask": 101333}
        assert out["amostra_texto"] == "Avaliado com 6 anúncios, média de 130 mil km"
    finally:
        _drop_thin_year(2008)


# ---------- item 3: the Taos 17% row, verified ----------

def test_taos_vd_range_cnpj(client):
    """vd_range returns the Taos row for the right buyer type: 17% exact,
    Mundo do Automóvel para PcD 19/11/2026, this model and this version —
    and nothing for a rural producer (the row is CNPJ-only)."""
    taos = pricing.car_by_id("vw-taos-highline")
    rows = extras.vd_range(taos, "cnpj")
    assert rows and len(rows) == 1
    row = rows[0]
    assert row["modelo"] == "Taos" and row["min"] == 17.0 and row["max"] == 17.0
    assert row["fonte"] == ("https://mundodoautomovelparapcd.com.br/"
                            "volkswagen-taos-para-cnpj-em-novembro-de-2026-atualizacao/amp/")
    assert row["data"] == "2026-11-19" and row["exato"] is True and row["outra_versao"] is False
    # MEI falls back to the CNPJ row; a rural producer gets nothing (no row for produtor)
    assert extras.vd_range(taos, "mei")[0]["max"] == 17.0
    assert extras.vd_range(taos, "produtor") is None


def test_taos_17pct_in_simulate_paulo(client):
    """Dr. Paulo (CNPJ Presumido, blank %), SUV médio/grande: the Taos is in
    his top 10 and the 17% is applied on its card — effective price
    R$ 174.217 on R$ 209.900 — with the documented range on the card, not
    the typed % (he typed none)."""
    r = _sim(_paulo_suvm(), _u("jeep-compass", 2021, 50000))
    pos = next(i for i, x in enumerate(r["recs"]) if x["model"] == "Taos")
    assert pos < 10, f"Taos at position {pos + 1}, expected top 10"
    taos = r["recs"][pos]
    assert taos["price"] == 209900
    assert taos["preco_efetivo"] == pytest.approx(209900 * 0.83, abs=1)
    vd = taos["vd"]
    assert vd["pct"] == 17.0 and vd["documentado_min"] == 17.0 and vd["documentado_max"] == 17.0
    assert vd["digitado"] == 0.0
    assert "mundodoautomovelparapcd" in (vd["fonte"] or "")


def test_no_range_still_none_for_compass_song_plus_hilux_produtor(client):
    """The round-16 re-search found no published source for these three, so
    they still return no range — the honest behavior, not an invented %.
    (For the Hilux SRV the check is vd_documented, the function the plan
    uses: vd_range alone also finds the Chassi/CS/Power Pack row, which is
    another version and does not count as a price for the SRV.)"""
    assert extras.vd_range({"brand": "Jeep", "model": "Compass", "version": "Sport T270"}, "cnpj") is None
    assert extras.vd_range({"brand": "BYD", "model": "Song Plus", "version": "Premium DM-i"}, "cnpj") is None
    srv = pricing.car_by_id("tyt-hilux-srv")
    st = {"p": {"comprador": "rural", "vd": 0}, "car": srv["id"]}
    assert pricing.vd_documented(srv, st) is None  # SRV/SRX: CNPJ 9,6% exists, produtor has none
