"""Nearest-dealership rule (regra-rede-mais-proxima §9.1): unit tests on a
SYNTHETIC store base — never the real data files — with cities at known
coordinates, so the distances are exact by construction.

The store/coverage/coordinate loaders of app.extras are monkeypatched with
small in-memory tables; app.pricing.recommend is exercised end-to-end for
the SOFT_CUTS behaviour (test 7).
"""
import copy
import os
import tempfile

# Like tests/test_golden_personas.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import extras, pricing
from app.main import app


@pytest.fixture(scope="module")
def client():
    """Bootstraps the synthetic test DB (catalog tables) for the recommend run."""
    with TestClient(app) as c:
        yield c

# Buyer at the seat of "São Paulo" (real coordinates). A store due east at
# the same latitude is ~102 km per degree of longitude, so the longitudes
# below land at ~10 km (perto) and ~80 km (longe) by construction.
SP = {"latitude": -23.5505, "longitude": -46.6333}
PERTO = ("-23.5505", "-46.5350")   # ~10 km east of the seat
LONGE = ("-23.5505", "-45.8490")   # ~80 km east of the seat


def _store(brand, loja, lat, lng, tipo="vendas", cidade="Cidade Loja", uf="SP"):
    return {"brand": brand, "loja": loja, "endereco": "Rua Sintética, 1", "cidade": cidade,
            "uf": uf, "lat": lat, "lng": lng, "tipo": tipo,
            "fonte": "https://example.com/localizador", "data": "2026-12"}


def _patch(monkeypatch, stores, completa):
    """completa: {brand: "sim"/"nao"} — brands absent from the dict have no coverage row."""
    monkeypatch.setattr(extras, "_dealer_stores", lambda: stores)
    monkeypatch.setattr(extras, "_dealer_coverage",
                        lambda: {extras._plain(b): {"brand": b, "completa": v} for b, v in completa.items()})
    monkeypatch.setattr(extras, "_municipios_coord", lambda: {("SP", "sao paulo"): SP})


# ---------- 1. bands and limits ----------

@pytest.mark.parametrize("km,fator", [(0, 1.0), (49, 1.0), (50, 1.0),
                                      (51, .95), (99, .95), (100, .95),
                                      (101, .90), (199, .90), (200, .90),
                                      (201, .85)])
def test_distance_factor_bands_and_limits(km, fator):
    """§2: 50 exact does not cut; 100 exact is .95; 200 exact is .90."""
    assert extras.dealer_distance_factor(km) == fator


# ---------- 2. exact points ----------

def test_distance_factor_points():
    """§2: the cut is a multiplier on the running score. On a base of 80 the
    losses are exactly the spec's −4 / −8 / −12; on the spec table's base of
    85 they are 4,25 / 8,5 / 12,75 before the display rounding — the same
    magnitudes the calibration text quotes as ~4 / ~8 / ~12."""
    for km, perda in [(80, 4), (150, 8), (300, 12)]:
        f = extras.dealer_distance_factor(km)
        assert 80 - round(80 * f) == perda
    assert 85 * extras.dealer_distance_factor(80) == pytest.approx(85 - 4.25)
    assert 85 * extras.dealer_distance_factor(150) == pytest.approx(85 - 8.5)
    assert 85 * extras.dealer_distance_factor(300) == pytest.approx(85 - 12.75)


# ---------- 3. no buyer city ----------

def test_no_city_no_distance(monkeypatch):
    _patch(monkeypatch, [_store("Marca", "Loja Perto", *PERTO)], {"Marca": "sim"})
    nd = extras.nearest_dealer("Marca", "SP", "")
    assert nd["sem_dados"] is True and nd["motivo"] == "sem cidade informada"
    assert nd["distancia_km"] is None


# ---------- 4. brand with no store base ----------

def test_brand_without_stores(monkeypatch):
    _patch(monkeypatch, [], {})
    nd = extras.nearest_dealer("Marca", "SP", "São Paulo")
    assert nd["sem_dados"] is True and nd["motivo"] == "sem base de lojas"
    assert nd["distancia_km"] is None


# ---------- 5. incomplete base: no distance even with a near store ----------

def test_incomplete_base_no_distance_even_with_near_store(monkeypatch):
    _patch(monkeypatch, [_store("Marca", "Loja Perto", *PERTO)], {"Marca": "nao"})
    nd = extras.nearest_dealer("Marca", "SP", "São Paulo")
    assert nd["sem_dados"] is True and nd["motivo"] == "base incompleta"
    assert nd["distancia_km"] is None


# ---------- 6. service-only stores do not count ----------

def test_service_stores_do_not_count(monkeypatch):
    stores = [_store("Marca", "Oficina Perto", *PERTO, tipo="servico"),
              _store("Marca", "Loja Longe", *LONGE)]
    _patch(monkeypatch, stores, {"Marca": "sim"})
    nd = extras.nearest_dealer("Marca", "SP", "São Paulo")
    assert nd["sem_dados"] is False and nd["loja"] == "Loja Longe"
    assert 50 < nd["distancia_km"] <= 100


# ---------- 7. the cut does not take the +5 "cabe em tudo" bonus ----------

def test_distance_cut_keeps_fits_all_bonus(monkeypatch, client):
    """A Chevrolet that fits everything the buyer asked for, with the brand's
    only (synthetic) store moved from ~10 km to ~80 km: the distance cut
    appears (−5% on the score) and the +5 bonus line survives — the curto
    "concessionária longe" is in SOFT_CUTS, so the cut alone would otherwise
    cost −9 instead of −4 (cut + lost bonus)."""
    from app.main import DEFAULT_STATE

    def run(lat, lng):
        _patch(monkeypatch, [_store("Chevrolet", "Loja Sintética", lat, lng)], {"Chevrolet": "sim"})
        st = copy.deepcopy(DEFAULT_STATE)
        st["p"]["cidade"], st["p"]["uf"] = "São Paulo", "SP"
        return {r["id"]: r for r in pricing.recommend(st)}

    perto = run(*PERTO)
    longe = run(*LONGE)
    fits = [cid for cid, r in perto.items() if r["brand"] == "Chevrolet" and r["dentro_do_perfil"]
            and any(a["pontos"] == 5 and "Cabe em tudo" in a["motivo"]
                    for a in r["explain"]["adjustments"])]
    assert fits, "no Chevrolet fits everything in the baseline run — the fixture changed"
    for cid in fits:
        adj = longe[cid]["explain"]["adjustments"]
        cut = next((a for a in adj if a["motivo"].startswith("A concessionária Chevrolet mais próxima")), None)
        assert cut is not None and cut["pontos"] < 0, cid
        assert any(a["pontos"] == 5 and "Cabe em tudo" in a["motivo"] for a in adj), cid
        assert longe[cid]["dentro_do_perfil"] is True, cid
        assert pricing.SOFT_CUTS.__contains__("concessionária longe")


# ---------- 8. nearest is the minimum; ties break by name ----------

def test_nearest_is_minimum_and_tie_breaks_by_name(monkeypatch):
    stores = [_store("Marca", "Zulu Motors", *PERTO),
              _store("Marca", "Alpha Motors", *PERTO),  # same point: exact tie on the rounded km
              _store("Marca", "Loja Longe", *LONGE)]
    _patch(monkeypatch, stores, {"Marca": "sim"})
    nd = extras.nearest_dealer("Marca", "SP", "São Paulo")
    assert nd["loja"] == "Alpha Motors"
    assert nd["distancia_km"] <= 50


# ---------- 9. shared network: Omoda and Jaecoo, same stores ----------

def test_shared_network_same_distance(monkeypatch):
    stores = [_store("Omoda", "Loja Única", *LONGE), _store("Jaecoo", "Loja Única", *LONGE)]
    _patch(monkeypatch, stores, {"Omoda": "sim", "Jaecoo": "sim"})
    a = extras.nearest_dealer("Omoda", "SP", "São Paulo")
    b = extras.nearest_dealer("Jaecoo", "SP", "São Paulo")
    assert a["sem_dados"] is False and b["sem_dados"] is False
    assert a["distancia_km"] == b["distancia_km"] and a["loja"] == b["loja"]


# ---------- API shape: rede carries mais_proxima ----------

def test_network_exposes_mais_proxima(monkeypatch):
    _patch(monkeypatch, [_store("Ford", "Loja Perto", *PERTO)], {"Ford": "sim"})
    n = extras.network("Ford", "SP", "São Paulo")
    mp = n["mais_proxima"]
    assert mp["sem_dados"] is False and mp["loja"] == "Loja Perto"
    assert mp["distancia_km"] <= 50 and mp["fonte"] and mp["data"] == "2026-12"
