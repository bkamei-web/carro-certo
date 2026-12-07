"""Round-14 item 10: the used sweep searches each family in two year bands
(2016-2020 + 2021-2026) so the thin old-year cells deepen."""
import os
import tempfile

# Like tests/test_core.py: the suite's shared test DB is set when test_core is imported,
# but this file must also be safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest

from app import db
from app.valuation.collect import collect_once, year_bands_for
from app.valuation.webmotors import ReefAPIError

STRADA = "fiat-strada"


@pytest.fixture(scope="module")
def seeded():
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            from app.valuation import synthetic
            synthetic.generate()


class _BandClient:
    """Returns one row per band, recording every (year_min, year_max) searched."""

    def __init__(self, fail_band=None, prefix="WM-BAND"):
        self.calls = []
        self.fail_band = fail_band
        self.prefix = prefix

    def search_all(self, make, model=None, year_min=None, year_max=None, max_pages=3,
                   page_size=50, condition=None):
        self.calls.append((year_min, year_max, condition))
        if self.fail_band is not None and (year_min, year_max) == self.fail_band:
            raise ReefAPIError("ReefAPI devolveu erro: band rejected")
        year = min(year_min + 2, year_max)  # 2018 old band, 2023 new band, 2027 0 km band
        return [{"source": "webmotors", "external_id": f"{self.prefix}-{year}",
                 "brand": "Fiat", "model": "Strada", "version": "Freedom 1.3",
                 "model_year": year, "km": 30000, "uf": "SP", "seller_type": "dealer",
                 "asking_price": 95000, "listed_on": "2026-11-12"}]


def test_used_run_searches_both_bands(seeded):
    client = _BandClient()
    out = collect_once(families=[STRADA], client=client)
    assert out["status"] == "ok" and out["families"] == 1
    assert [(lo, hi) for lo, hi, _ in client.calls] == [(2016, 2020), (2021, 2026)]
    assert out["inserted"] == 2
    with db.session() as con:
        years = sorted(r[0] for r in con.execute(
            "SELECT model_year FROM listings WHERE family_id=? AND synthetic=0 "
            "AND external_id IN ('WM-BAND-2018', 'WM-BAND-2023')", (STRADA,)).fetchall())
    assert years == [2018, 2023]


def test_explicit_years_collapse_to_one_band(seeded):
    client = _BandClient()
    out = collect_once(families=[STRADA], client=client, year_min=2019, year_max=2021)
    assert out["status"] == "ok"
    assert [(lo, hi) for lo, hi, _ in client.calls] == [(2019, 2021)]


def test_new_run_uses_single_zero_km_band(seeded):
    client = _BandClient()
    out = collect_once(families=[STRADA], client=client, condition="new")
    assert out["status"] == "ok" and out["condition"] == "new"
    assert [(lo, hi) for lo, hi, _ in client.calls] == [(2026, 2027)]
    assert all(c == "new" for _, _, c in client.calls)


def test_one_failed_band_still_ingests_the_other(seeded):
    client = _BandClient(fail_band=(2016, 2020), prefix="WM-BAND-FLAKY")
    out = collect_once(families=[STRADA], client=client)
    assert out["status"] == "ok" and out["families"] == 1
    assert out["inserted"] == 1  # only the 2021-2026 row
    assert [f["family_id"] for f in out.get("failed_families", [])] == []
    assert len(out.get("failed_bands", [])) == 1
    assert out["failed_bands"][0]["year_min"] == 2016
    assert "failed bands" in out["error"]


def test_year_bands_for_defaults_and_malformed():
    scope = {"year_min": 2016, "year_max": 2026}
    assert year_bands_for(scope, None, None) == [(2016, 2026)]
    scope = {"year_min": 2016, "year_max": 2026,
             "year_bands": [[2016, 2020], "junk", [2021, 2026], [2025, 2020]]}
    assert year_bands_for(scope, None, None) == [(2016, 2020), (2021, 2026)]
    assert year_bands_for(scope, 2019, 2021) == [(2019, 2021)]
    assert year_bands_for(scope, None, 2022) == [(2016, 2022)]
