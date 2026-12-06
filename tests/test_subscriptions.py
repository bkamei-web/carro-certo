"""Real subscription-price scrapers (Unidas Livre + VW Sign&Drive).

Fixtures are small fragments shaped like the real home pages (Unidas cards with
'a partir de' prices; VW Next.js flight payloads with min/max installments in
cents). Nothing here hits the network: fetch is monkeypatched in the CLI test.
"""
import json
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import subscribe
from app.offers import store
from scripts import collect_subscriptions as cs
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


MODELS = [("Renault", "Kwid"), ("Volkswagen", "Polo"), ("Volkswagen", "T-Cross"),
          ("Volkswagen", "Taos"), ("Hyundai", "HB20")]

UNIDAS_HTML = """
<p>Veja: a partir de: R$ 9.999,99/mês</p>
<div class="card">
  <img alt="Renault Kwid Techno" src="kwid.png">
  <h3>Renault Kwid Techno 1.0 5P 2027</h3>
  <p>Completo</p><p>Cores disponíveis:</p>
  <h5>a partir de:</h5><h4>R$ 1.839,99<!-- -->/mês</h4>
</div>
<div class="card">
  <img alt="Volkswagen Polo Robust" src="polo.png">
  <h3>Volkswagen Polo Robust 1.0 MT 2027</h3>
  <p>Completo</p><p>Cores disponíveis:</p>
  <h5>a partir de:</h5><h4>R$ 1.986,99<!-- -->/mês</h4>
</div>
<div class="card">
  <img alt="Volkswagen Polo Highline" src="polo-h.png">
  <h3>Volkswagen Polo Highline 1.0 170 TSI AT 2027</h3>
  <p>Completo</p><p>Cores disponíveis:</p>
  <h5>a partir de:</h5><h4>R$ 2.799,99<!-- -->/mês</h4>
</div>
<div class="card">
  <img alt="Hyundai i20 Comfort" src="i20.png">
  <h3>Hyundai i20 Comfort 1.0 MT 2027</h3>
  <p>Completo</p><p>Cores disponíveis:</p>
  <h5>a partir de:</h5><h4>R$ 2.199,99<!-- -->/mês</h4>
</div>
"""


def _vw_version(name, lo, hi, best=None):
    v = {"vehicleId": "00000000-0000-0000-0000-000000000000", "modelCode": "XX",
         "name": name, "slug": name.lower().replace(" ", "-"), "version": name,
         "modelYear": 2027, "manufacturedAt": 2026,
         "minMonthlyInstallment": lo, "maxMonthlyInstallment": hi}
    if best:
        v["bestOffer"] = best
        v["availableDeadlines"] = [12, 18, 24, 36]
        v["availableMonthlyKms"] = [500, 1000, 1500, 2000, 2500]
    return v


def _flight_html(*versions):
    chunk = "x" + "".join(json.dumps(v) for v in versions)
    return '<script>self.__next_f.push([1,' + json.dumps(chunk) + '])</script>'


VW_HTML = _flight_html(
    _vw_version("T-Cross 1.0 200 TSI Auto 26/26", 264900, 301900,
                {"offerId": "o1", "deadline": 12, "deadlineInfo": "x", "fastDelivery": True,
                 "monthlyKm": 500, "colorCode": "0Q0Q", "colorName": "Branco Puro",
                 "monthlyInstallment": 264900, "showAvailabilityForm": False,
                 "commission": 0, "isDefaultCommission": True}),
    _vw_version("Taos 1.4 250 TSI Highline Auto 26/27", 452900, 516900),
    _vw_version("Virtus 1.0 200 TSI Comfortline Auto 26/27", 299900, 339900),
)

# Same version object as raw escaped RSC payload (no flight wrapper): the fallback path.
VW_RAW_ESCAPED = (
    r'\"name\":\"Nivus 1.0 200 TSI Highline Auto 26/27\",\"slug\":\"nivus-highline-200-tsi-2026-2027\",'
    r'\"version\":\"Highline 200 TSI\",\"modelYear\":2027,\"manufacturedAt\":2026,'
    r'\"minMonthlyInstallment\":297900,\"maxMonthlyInstallment\":333900'
)


# ---------------- Unidas ----------------

def test_unidas_parses_from_prices_one_row_per_model():
    rows = cs.parse_unidas(UNIDAS_HTML, models=MODELS)
    by_model = {r["modelo"]: r for r in rows}
    assert set(by_model) == {"Kwid", "Polo", "I20"}
    assert by_model["Kwid"]["mensalidade"] == "1839.99" and by_model["Kwid"]["marca"] == "Renault"
    # two Polo versions on the page collapse to one row at the lowest price
    assert by_model["Polo"]["mensalidade"] == "1986.99" and by_model["Polo"]["versao"] == ""
    # a model the catalog does not carry is still emitted with the name read off the card
    assert by_model["I20"]["mensalidade"] == "2199.99" and by_model["I20"]["marca"] == "Hyundai"


def test_unidas_invents_no_term_or_km_allowance():
    rows = cs.parse_unidas(UNIDAS_HTML, models=MODELS)
    assert rows and all(r["prazo_meses"] == "" and r["km_mes"] == "" and r["km_excedente"] == "" for r in rows)
    assert all("a partir de" in r["nota"] for r in rows)
    # the stray price before any brand becomes no row at all
    assert len(cs.parse_unidas.skipped) == 1


def test_unidas_brand_is_a_whole_word():
    # 'Ram' must not match inside 'Rampage': the model is Rampage, not 'Page Rt'
    html = ('<img alt="RAM Rampage RT" src="r.png"><h3>RAM Rampage RT 2.0 Turbo Flex Auto 2027</h3>'
            '<h5>a partir de:</h5><h4>R$ 5.899,99/mês</h4>')
    rows = cs.parse_unidas(html, models=[("Ram", "Rampage")])
    assert [(r["marca"], r["modelo"]) for r in rows] == [("Ram", "Rampage")]


# ---------------- VW ----------------

def test_vw_parses_min_max_and_best_offer():
    rows = cs.parse_vw(VW_HTML, models=MODELS)
    by_ver = {r["versao"]: r for r in rows}
    assert set(by_ver) == {"1.0 200 TSI Auto 26/26", "1.4 250 TSI Highline Auto 26/27"}
    tcross = by_ver["1.0 200 TSI Auto 26/26"]
    assert (tcross["modelo"], tcross["mensalidade"]) == ("T-Cross", "2649")
    assert "máx 3019" in tcross["nota"] and "12/18/24/36" in tcross["nota"] and "500/1000/1500/2000/2500" in tcross["nota"]
    assert (tcross["prazo_meses"], tcross["km_mes"]) == ("12", "500")
    assert "melhor oferta da home: 12 meses/500 km/Branco Puro" in tcross["nota"]
    taos = by_ver["1.4 250 TSI Highline Auto 26/27"]
    assert (taos["modelo"], taos["mensalidade"]) == ("Taos", "4529")
    # no bestOffer on the page for this version: no term or km is invented
    assert taos["prazo_meses"] == "" and taos["km_mes"] == "" and "máx 5169" in taos["nota"]
    # a version whose model was not passed in gets no row
    assert all(r["modelo"] != "Virtus" for r in rows)


def test_vw_fallback_reads_the_raw_escaped_payload():
    assert cs._vw_version_dicts(VW_RAW_ESCAPED) == []
    rows = cs.parse_vw(VW_RAW_ESCAPED, models=MODELS + [("Volkswagen", "Nivus")])
    assert len(rows) == 1
    assert (rows[0]["modelo"], rows[0]["versao"], rows[0]["mensalidade"]) == ("Nivus", "1.0 200 TSI Highline Auto 26/27", "2979")
    assert "máx 3339" in rows[0]["nota"] and rows[0]["prazo_meses"] == ""


def test_vw_ignores_stray_numbers():
    html = _flight_html(_vw_version("T-Cross 1.0 200 TSI Auto 26/26", 264900, 301900))
    html += '<p>De R$ 119.990 por R$ 109.990</p><p>minMonthlyInstallment 99999999</p>'
    rows = cs.parse_vw(html, models=MODELS)
    assert [r["mensalidade"] for r in rows] == ["2649"]


# ---------------- import + CSV + CLI ----------------

def test_unidas_livre_is_registered_with_the_brands_on_its_home():
    p = next(p for p in subscribe._data()["programs"] if p["id"] == "unidas_livre")
    assert p["nome"] == "Unidas Livre" and p["tipo"] == "locadora"
    assert p["url"] == "https://livre.com.br/" and p["fonte"] == "https://livre.com.br/"
    assert {"Renault", "Volkswagen", "Hyundai", "Chevrolet", "Nissan", "Jeep",
            "Fiat", "BYD", "Ford", "Ram", "GWM"} <= set(p["marcas"])


def test_import_quotes_accepts_the_produced_rows(client, monkeypatch):
    saved = []
    monkeypatch.setattr(store, "save_offers", lambda src, items, via: saved.extend(items))
    unidas = [r for r in cs.parse_unidas(UNIDAS_HTML, models=MODELS) if r["modelo"] != "I20"]
    rows = unidas + cs.parse_vw(VW_HTML, models=MODELS)
    res = subscribe.import_quotes(rows)
    assert res["erros"] == [] and res["importadas"] == 4, res
    assert len(saved) == 4
    # the one non-catalog model is reported, not silently dropped or invented
    i20 = [r for r in cs.parse_unidas(UNIDAS_HTML, models=MODELS) if r["modelo"] == "I20"]
    res2 = subscribe.import_quotes(i20)
    assert res2["importadas"] == 0 and len(res2["erros"]) == 1 and "não está no catálogo" in res2["erros"][0]


def test_csv_writer_uses_the_import_format_with_21_day_validity(tmp_path):
    rows = cs.parse_vw(VW_HTML, models=MODELS)
    out = tmp_path / "out.csv"
    assert cs.rows_to_csv(rows, out, today=date(2026, 12, 6)) == 2
    lines = out.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ("programa,marca,modelo,versao,mensalidade,prazo_meses,km_mes,km_excedente,uf,"
                        "inclui,fonte_url,data,nota,valido_ate")
    assert ",2026-12-06," in lines[1] and lines[1].endswith(",2026-12-27")


def test_cli_writes_the_csv_and_prints_a_json_summary(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cs, "fetch", lambda url, client=None: VW_HTML)
    out = tmp_path / "prices.csv"
    assert cs.main(["--program", "vw_signdrive", "--out", str(out)]) == 0
    printed = json.loads(capsys.readouterr().out)
    # the CLI uses the full catalog, so the fixture's Virtus version counts too
    assert printed["programs"]["vw_signdrive"]["rows"] == 3
    assert printed["programs"]["vw_signdrive"]["models"] == ["T-Cross", "Taos", "Virtus"]
    assert printed["rows_total"] == 3 and printed["out"] == str(out)
    assert len(out.read_text(encoding="utf-8").splitlines()) == 4


def test_cli_default_output_is_the_new_file_not_the_seed(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cs, "fetch", lambda url, client=None: UNIDAS_HTML)
    captured = {}

    def _capture(rows, path, today=None):
        captured["out"] = path
        return len(rows)

    monkeypatch.setattr(cs, "rows_to_csv", _capture)
    assert cs.main(["--program", "unidas_livre"]) == 0
    assert captured["out"] == cs.DATA_DIR / "subscription_prices_new.csv"
    assert captured["out"].name != "subscription_prices.csv"


def test_seed_file_keeps_no_expired_rows():
    """The 18 expired Fiat rows (fiat_assinatura, May/Sep 2026) were deleted at Breno's request:
    the seed file keeps only rows the app would actually seed (dated within the last 60 days)."""
    import csv
    from app.config import DATA_DIR
    with open(DATA_DIR / "subscription_prices.csv", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert rows and all(r["programa"] == "vw_signdrive" for r in rows)
    assert all(date.fromisoformat(r["data"]) >= date.today() - timedelta(days=60) for r in rows)
