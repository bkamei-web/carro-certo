"""Round 40 — dealer-network completion for Caoa Changan, BYD, GWM and
Leapmotor (Breno's approval, 2026-12-22): full traversals of the four
official locators replace the partial/absent bases, and the four brands
become coverage-complete, so the nearest-dealership rule (and its distance
demerit) now fires for them too.

These tests pin the round's data invariants on the real CSVs:
- the new per-brand counts and the new file total;
- inclusion criteria: sales points only — no workshop-only, no parts-only,
  none of Leapmotor's 12 unconfirmed [*] locator entries;
- every included store is geocoded, tipo=vendas, dated 2026-12, sourced
  from the brand's official locator;
- coverage and network files agree with the store base;
- the nearest-dealer rule answers for the four brands.
"""
import csv
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

COUNTS = {"Caoa Changan": 42, "BYD": 258, "GWM": 131, "Leapmotor": 84}
TOTAL_STORES = 4183

FONTES = {
    "Caoa Changan": "https://caoachangan.com.br/concessionarias",
    "BYD": "https://www.byd.com/br/find-store",
    "GWM": "https://www.gwmmotors.com.br/pt/concessionarias",
    "Leapmotor": "https://www.leapmotor.com.br/concessionarias.html",
}


def _rows(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


STORES = _rows("dealer_stores.csv")


def _brand(b):
    return [s for s in STORES if s["brand"] == b]


def test_store_counts_and_total():
    assert len(STORES) == TOTAL_STORES
    for brand, n in COUNTS.items():
        assert len(_brand(brand)) == n, brand


def test_new_rows_are_sales_geocoded_and_sourced():
    for brand, fonte in FONTES.items():
        for s in _brand(brand):
            assert s["tipo"] == "vendas", s
            assert s["lat"] and s["lng"], s
            assert s["fonte"] == fonte, s
            assert s["data"] == "2026-12", s


def test_inclusion_criteria_no_workshop_parts_or_unconfirmed():
    for s in _brand("Leapmotor"):
        assert "OFICINA" not in s["loja"], s
        assert "PECAS" not in s["loja"], s
        assert "[*]" not in s["loja"], s
    for s in _brand("GWM"):
        assert "Oficina" not in s["loja"], s
    # Leapmotor sales points (PV) DO enter the base
    assert any("PV" in s["loja"] for s in _brand("Leapmotor"))
    # GWM: the two Araguaina entries at the same address were consolidated
    assert len([s for s in _brand("GWM") if s["cidade"] == "Araguaína"]) == 1


def test_coverage_and_network_agree_with_bases():
    cov = {r["brand"]: r for r in _rows("dealer_stores_coverage.csv")}
    for brand, n in COUNTS.items():
        assert cov[brand]["completa"] == "sim", brand
        assert int(cov[brand]["lojas"]) == n, brand
    net = {r["brand"]: r for r in _rows("dealer_network.csv")}
    assert int(net["BYD"]["points"]) == 258
    assert int(net["GWM"]["points"]) == 135  # 131 vendas + 3 so-oficina + 1 duplicada
    assert int(net["Caoa Changan"]["points"]) == 42
    assert int(net["Leapmotor"]["points"]) == 108  # entradas listadas no localizador


def test_spot_checks_from_the_locators():
    byd_nl = [s for s in _brand("BYD") if s["loja"] == "BYD Nova Lima"]
    assert len(byd_nl) == 1 and "Januario Carneiro" in byd_nl[0]["endereco"]
    changan_bh = [s for s in _brand("Caoa Changan") if s["cidade"] == "Belo Horizonte"]
    assert len(changan_bh) == 1 and "Estoril" in changan_bh[0]["loja"]


def test_nearest_dealer_now_answers_for_the_four_brands():
    from app import extras
    for brand in COUNTS:
        out = extras.nearest_dealer(brand, "MG", "Belo Horizonte")
        assert not out["sem_dados"], (brand, out)
        assert out["loja"] and out["distancia_km"] is not None
