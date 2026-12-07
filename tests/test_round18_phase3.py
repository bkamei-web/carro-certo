"""Round 18, phase 3 — item 3: the two "Yuan" rows in Marcos's ranking.

Round 17 reported "duas linhas do Yuan Plus" in Marcos's ranking: 24th
(score 70) with 250 km of range and 28th (score 67) with 378 km. The
investigation (2026-12-07) shows they are NOT two versions of one model:

* 24th is the BYD Yuan **Pro** (byd-yuanpro) — a different, smaller model
  (compact SUV, 45,12 kWh Blade battery, 177 cv, R$ 182.990). Its official
  Inmetro PBEV range IS 250 km: BYD Brasil's spec sheet for the Yuan Pro
  (ficha técnica, revised 09/07/2026) gives "Autonomia elétrica PBEV 250 km"
  and energy consumption 0,51 MJ/km — 0,51 x 100 / 3,6 = 14,2 kWh/100 km.
  The catalog carried 14,5 kWh/100 km, an estimate that contradicts the
  PBEV figure; this phase corrects it to 14,2. The 250 km range was
  already right and stays.
* 28th is the BYD Yuan **Plus** AWD 2027 (byd-yuanplus-awd) — the only
  Yuan Plus in the catalog (74,88 kWh, 449 cv, R$ 269.990). Its official
  PBEV range is 378 km at 0,58 MJ/km = 16,1 kWh/100 km (BYD Brasil spec
  sheet, revised 09/07/2026; Inmetro PBEV 2026 table, Yuan Plus GS 560EV),
  fixed in round 17, item 8. It stays.

So there is no duplicate to remove and no stale Yuan Plus row: the round-17
report misread "Yuan Pro" as an entry version of the Yuan Plus. These tests
pin both rows to their official PBEV figures so the confusion cannot come
back as a data regression. No ranking change is intended: with ~R$ 6.298/mo
of ownership cost and 15,6%/yr measured depreciation, the Yuan Plus AWD at
~28th for Marcos is honest.
"""
import csv
from pathlib import Path

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog_new.csv"


def _rows():
    with open(CATALOG, encoding="utf-8") as fh:
        return {r["id"]: r for r in csv.DictReader(fh)}


def test_yuan_pro_and_yuan_plus_are_distinct_models():
    rows = _rows()
    pro, plus = rows["byd-yuanpro"], rows["byd-yuanplus-awd"]
    assert pro["model"] == "Yuan Pro" and plus["model"] == "Yuan Plus"
    assert pro["id"] != plus["id"]
    # exactly one Yuan Plus row in the catalog — no duplicate version
    assert [r["id"] for r in rows.values() if r["model"] == "Yuan Plus"] == ["byd-yuanplus-awd"]


def test_yuan_pro_matches_official_pbev():
    """Yuan Pro: PBEV 250 km, 0,51 MJ/km -> 14,2 kWh/100 km (BYD Brasil
    spec sheet / Inmetro PBEV table, Yuan Pro GS 290EV)."""
    pro = _rows()["byd-yuanpro"]
    assert float(pro["ev_range_km"]) == 250
    assert float(pro["kwh_100km"]) == 14.2


def test_yuan_plus_awd_matches_official_pbev():
    """Yuan Plus AWD 2027: PBEV 378 km, 0,58 MJ/km -> 16,1 kWh/100 km
    (BYD Brasil spec sheet / Inmetro PBEV 2026, Yuan Plus GS 560EV)."""
    plus = _rows()["byd-yuanplus-awd"]
    assert float(plus["ev_range_km"]) == 378
    assert float(plus["kwh_100km"]) == 16.1
