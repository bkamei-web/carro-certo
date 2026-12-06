"""Daily collection of real Webmotors listings (Railway Cron).

Usage:  python -m scripts.collect_listings                    # every family in data/market_scope.json
        python -m scripts.collect_listings --family fiat-toro # one family
        python -m scripts.collect_listings --dry-run          # count only, write nothing
Cron (daily 03:00 Brasília):  0 3 * * *  cd /srv && python -m scripts.collect_listings
Needs REEF_API_KEY (ReefAPI key for the Webmotors engine) in the environment.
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
    args = p.parse_args(argv)
    db.init_db()
    out = collect.collect_once(families=args.family, dry_run=args.dry_run)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
