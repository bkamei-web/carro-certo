import copy
import os
import tempfile
from datetime import date

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "rates.db"))

import pytest  # noqa: E402
from app import db, pricing, rates  # noqa: E402

OLINDA_ROWS = {"value": [
    {"InicioPeriodo": "2026-10-29", "FimPeriodo": "2026-11-05", "Segmento": "PESSOA FÍSICA", "Modalidade": "Aquisição de veículos - Prefixado",
     "Posicao": i + 1, "InstituicaoFinanceira": n, "TaxaJurosAoMes": m, "TaxaJurosAoAno": a, "cnpj8": "0"}
    for i, (n, m, a) in enumerate([("RNX S/A SCFI", 0.0, 0.0), ("CAIXA ECONOMICA FEDERAL", 1.0, 12.67), ("BCO GM S.A.", 1.17, 14.93),
                                   ("BCO PACCAR S.A.", 1.32, 17.09), ("BCO RCI BRASIL S.A.", 1.01, 12.83), ("ITAÚ UNIBANCO HOLDING S.A.", 2.08, 28.03)])]
    + [{"InicioPeriodo": "2026-10-22", "FimPeriodo": "2026-10-28", "Segmento": "PESSOA FÍSICA", "Modalidade": "x", "Posicao": 1,
        "InstituicaoFinanceira": "BCO GM S.A.", "TaxaJurosAoMes": 9.9, "TaxaJurosAoAno": 9.9, "cnpj8": "0"}]}


def fake_get(url, timeout):
    if "olinda" in url:
        return OLINDA_ROWS
    if "20749" in url:
        return [{"data": "01/09/2026", "valor": "26.18"}]
    return [{"data": "20/11/2026", "valor": "13.75"}, {"data": "31/12/2099", "valor": "99"}]


@pytest.fixture(scope="module", autouse=True)
def live():
    db.init_db()
    mp = pytest.MonkeyPatch()
    mp.setattr(rates, "_get_json", fake_get)
    rates.refresh()
    yield
    mp.undo()


def test_parse_bcb_snapshot():
    s = rates.snapshot()
    names = [b["label"] for b in s["banks"]]
    assert names == ["Caixa", "Banco GM", "Banco Renault (RCI)", "Itaú"]  # latest week only; 0% and truck banks dropped
    assert s["market_avg"]["month_pct"] == 1.96 and s["selic_pct"] == 13.75 and s["cdi_est_pct"] == 13.65  # future-dated Selic ignored
    assert rates.captive_for("Chevrolet", s)["month_pct"] == 1.17 and rates.captive_for("BYD", s) is None


def test_campaigns_expire():
    assert any(p["brand"] == "Nissan" for p in rates.promotions(date(2026, 11, 21)))
    assert rates.promotions(date(2026, 12, 3)) == []


def _state():
    from app.main import DEFAULT_STATE
    return copy.deepcopy(DEFAULT_STATE)


def test_effective_assumptions_by_brand():
    st = _state(); info = rates.apply_effective(st, pricing.car_by_id("gm-tracker-lt"))
    assert st["f"]["taxa"] == 1.96 and st["f"]["cdi"] == 13.65 and st["f"]["promo"] == 1.17 and "Banco GM" in st["f"]["_promo"]["name"]
    assert info["best_retail"][0]["label"] == "Caixa"
    st = _state(); rates.apply_effective(st, pricing.car_by_id("ns-kicks-advance"))
    assert rates.promotion_for(pricing.car_by_id("ns-kicks-advance")) is None  # official site: taxa zero is on the Kait, not the Kicks
    assert st["f"]["promo"] == 1.01 and "Banco Renault (RCI)" in st["f"]["_promo"]["name"]
    st = _state(); rates.apply_effective(st, pricing.car_by_id("byd-dolphin-gs"))
    assert st["f"]["_promo"] is None and st["f"]["_captive"] is None
    st = _state(); st["f"].update(taxa=1.5, promo=0.49, promoEnt=40)
    rates.apply_effective(st, pricing.car_by_id("byd-dolphin-gs"))
    assert st["f"]["taxa"] == 1.5 and st["f"]["promo"] == 0.49 and st["f"]["_promo"]["name"].endswith("(informada)")


def test_simulate_offers_captive_and_tool():
    from fastapi.testclient import TestClient
    from app.main import app
    from app.agent import run_tool, _default_state
    import json
    with TestClient(app) as c:
        j = c.post("/api/simulate", json={"car": "gm-tracker-lt"}).json()
        names = [o["name"] for o in j["finance"]["options"]]
        assert any("Banco GM" in n for n in names) and j["rates"]["captive"]["label"] == "Banco GM"
        j = c.post("/api/simulate", json={"car": "byd-dolphin-gs"}).json()
        assert {o["id"] for o in j["finance"]["options"]} == {"vista", "cdc"}
    out = json.loads(run_tool(_default_state(), "taxas_financiamento", {"marca": "Chevrolet"})[0])
    assert out["banco_da_montadora"]["banco"] == "Banco GM" and out["bancos_varejo"][0]["banco"] == "Caixa"
