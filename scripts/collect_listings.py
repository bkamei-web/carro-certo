"""Daily collection of real Webmotors listings (Railway Cron).

Usage:  python -m scripts.collect_listings                    # every family in data/market_scope.json
        python -m scripts.collect_listings --family fiat-toro # one family
        python -m scripts.collect_listings --dry-run          # count only, write nothing
        python -m scripts.collect_listings --condition new    # 0 km ads only (years 2026-2027,
                                                              # stored with condition='new', source
                                                              # 'webmotors-0km'; never mixes with
                                                              # the used-car medians)
Cron (daily 03:00 Brasília):  0 3 * * *  cd /srv && python -m scripts.collect_listings
Needs REEF_API_KEY (ReefAPI key for the Webmotors engine) in the environment.
A full 0 km sweep costs ~440 ReefAPI credits (2 per search page); a full used sweep
costs ~1,400 (two year bands per family, 2016-2020 + 2021-2026); the free 1,000
credits cover about two sweeps, Pro (US$15/mo) covers 10,000.
"""
import argparse
import json
import sys
from app import db
from app.valuation import collect


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--family", action="append", default=None, help="collect one family (repeatable)")
    p.add_argument("--dry-run", action="store_true", help="count ads, write nothing")
    p.add_argument("--condition", choices=["new", "used"], default=None,
                   help="new = only 0 km ads (years 2026-2027 by default); used = only used ads; omit = both (used run)")
    p.add_argument("--year-min", type=int, default=None, help="lowest model year (default: scope)")
    p.add_argument("--year-max", type=int, default=None, help="highest model year (default: scope)")
    args = p.parse_args(argv)
    db.init_db()
    out = collect.collect_once(families=args.family, dry_run=args.dry_run, condition=args.condition,
                               year_min=args.year_min, year_max=args.year_max)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
