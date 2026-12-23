"""Round 37 — closing the data gaps of the 9 Chinese electrified niche
brands (Breno's order, 2026-12-16): Caoa Changan and Jetour enter the
catalog with electrified models only; missing electrified versions of
Caoa Chery, Omoda and Jaecoo are completed; the Jetour sales network
(85 stores from the official locator) enters the store base.

These tests pin the round's data invariants on the real CSVs:
- the 21 new catalog rows exist with the researched list prices;
- Caoa Changan / Jetour rows are electrified-only (niche rule);
- NO pre-existing catalog row was repriced, renamed or re-fueled —
  in particular the Jaecoo 5 rows, whose powertrain inconsistency
  (sold in Brazil as HEV-only, catalogued as ICE) is documented in
  docs/rodada37.md as a stop-and-report finding for a future decision,
  deliberately NOT corrected in this round;
- the Jetour store base is complete and geocoded, and the coverage /
  network files agree with it.
"""
import csv
import os

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def _rows(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return list(csv.DictReader(f))


CATALOG = _rows("catalog_new.csv")
BY_ID = {r["id"]: r for r in CATALOG}
ELECTRIFIED = {"ev", "phev", "hev", "mhev", "reev"}

NEW_PRICES = {
    "changan-cs55-phev": 194990,
    "changan-avatr11-5": 599990,
    "changan-avatr11-4": 619900,
    "jetour-s06-advance": 199900,
    "jetour-s06-premium": 229900,
    "jetour-t1-advance": 249900,
    "jetour-t1-premium": 264900,
    "jetour-t2-advance": 289900,
    "jetour-t2-premium": 299900,
    "jetour-t2-xwd": 349900,
    "jetour-s08-premium": 259900,
    "jetour-g700-5": 469900,
    "jetour-g700-6": 499900,
    "chery-tiggo9-phev": 309990,
    "omoda-5-hev-luxury": 167990,
    "omoda-5-hev-prestige": 186990,
    "omoda-e5-elite": 160990,
    "omoda-e5-prestige": 185990,
    "omoda-7-phev-prestige": 279990,
    "jaecoo-7-phev-elite": 190990,
    "jaecoo-7-phev-prestige": 257990,
}


def test_catalog_grew_by_exactly_the_round_rows():
    assert len(CATALOG) == 208
    for vid, price in NEW_PRICES.items():
        assert vid in BY_ID, vid
        assert int(BY_ID[vid]["price"]) == price, vid


def test_new_brands_are_electrified_only():
    for brand in ("Caoa Changan", "Jetour"):
        rows = [r for r in CATALOG if r["brand"] == brand]
        assert rows, brand
        assert all(r["fuel"] in ELECTRIFIED for r in rows), brand
        assert all(r["brand_origin"] == "cn" for r in rows), brand


def test_new_rows_have_complete_energy_fields():
    for vid in NEW_PRICES:
        r = BY_ID[vid]
        if r["fuel"] == "ev":
            assert float(r["kwh_100km"]) > 0 and int(r["ev_range_km"]) > 0, vid
        elif r["fuel"] in ("phev", "reev"):
            assert float(r["kml_city"]) > 0 and float(r["kwh_100km"]) > 0, vid
            assert int(r["ev_range_km"]) > 0, vid
        elif r["fuel"] == "hev":
            assert float(r["kml_city"]) > 0, vid


def test_copied_versions_inherit_source_specs():
    for new, src in (("omoda-7-phev-prestige", "omoda-7-phev"),
                     ("jaecoo-7-phev-elite", "jaecoo-7-phev"),
                     ("jaecoo-7-phev-prestige", "jaecoo-7-phev")):
        for field in ("body", "fuel", "seats", "trunk_l", "hp", "kml_city",
                      "kml_hwy", "kwh_100km", "ev_range_km", "dep_rate",
                      "ins_factor", "service_year"):
            assert BY_ID[new][field] == BY_ID[src][field], (new, field)


def test_jaecoo5_corrected_to_hev_by_breno_decision():
    # The Jaecoo 5 is sold in Brazil as HEV-only (SHS-H: 1.5 turbo + e-motor,
    # 224 hp combined, Inmetro 15.5/13.7 km/l). It was catalogued as ICE
    # ("1.6 Turbo", 147 hp); the R37 audit pinned it as stop-and-report and
    # Breno ordered the correction on 2026-12-17 ("Corrija o jaecoo 5").
    # Prices were NOT part of the correction and stay as catalogued.
    for vid in ("jaecoo-5-comfort", "jaecoo-5-prestige"):
        assert BY_ID[vid]["fuel"] == "hev", vid
        assert int(BY_ID[vid]["hp"]) == 224, vid
        assert float(BY_ID[vid]["kml_city"]) == 15.5, vid
        assert float(BY_ID[vid]["kml_hwy"]) == 13.7, vid
    assert BY_ID["jaecoo-5-comfort"]["version"] == "SHS-H Comfort"
    assert BY_ID["jaecoo-5-prestige"]["version"] == "SHS-H Prestige"
    assert int(BY_ID["jaecoo-5-comfort"]["price"]) == 154990
    assert int(BY_ID["jaecoo-5-prestige"]["price"]) == 179990


def test_existing_niche_rows_not_repriced():
    assert int(BY_ID["chery-tiggo7-phev"]["price"]) == 199990
    assert int(BY_ID["chery-tiggo8-phev"]["price"]) == 239990
    assert int(BY_ID["jaecoo-7-phev"]["price"]) == 229990
    assert int(BY_ID["omoda-7-phev"]["price"]) == 254990
    assert int(BY_ID["omoda-5"]["price"]) == 164990


def test_equipment_copies_for_new_versions_only():
    eq = {r["id"] for r in _rows("equipment.csv")}
    for vid in ("omoda-5-hev-luxury", "omoda-5-hev-prestige",
                "omoda-7-phev-prestige", "jaecoo-7-phev-elite",
                "jaecoo-7-phev-prestige"):
        assert vid in eq, vid
    # New models carry no researched equipment row: extras.equipment()
    # returns None ("not researched"), an honest app-supported state.
    for vid in ("changan-cs55-phev", "jetour-s06-advance", "chery-tiggo9-phev",
                "omoda-e5-elite"):
        assert vid not in eq, vid


def test_jetour_store_base_complete_and_geocoded():
    stores = _rows("dealer_stores.csv")
    jetour = [s for s in stores if s["brand"] == "Jetour"]
    assert len(jetour) == 85
    assert all(s["tipo"] == "vendas" for s in jetour)
    assert all(s["lat"] and s["lng"] for s in jetour)
    assert len({s["uf"] for s in jetour}) == 23
    assert len(stores) == 4183  # 4002 na Rodada 37; Rodada 40: redes Changan/BYD/GWM/Leapmotor


def test_coverage_and_network_agree_with_bases():
    cov = {r["brand"]: r for r in _rows("dealer_stores_coverage.csv")}
    assert cov["Jetour"]["completa"] == "sim"
    assert int(cov["Jetour"]["lojas"]) == 85
    # Rodada 40: a rede Caoa Changan entrou (42 lojas do localizador oficial)
    assert cov["Caoa Changan"]["completa"] == "sim"
    assert int(cov["Caoa Changan"]["lojas"]) == 42
    net = {r["brand"]: r for r in _rows("dealer_network.csv")}
    assert int(net["Jetour"]["points"]) == 88  # 85 vendas + 3 pos-vendas
    assert int(net["Jetour"]["states"]) == 23
