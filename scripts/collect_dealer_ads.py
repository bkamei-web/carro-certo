"""Sweep Instagram dealer ads (Meta Ad Library via Apify) into the dealer_ads table.

Usage:  python -m scripts.collect_dealer_ads                 # whole catalog watchlist
        python -m scripts.collect_dealer_ads --model Titano  # one model
        python -m scripts.collect_dealer_ads --dry-run       # count only, write nothing
        python -m scripts.collect_dealer_ads --max-ads 50    # cap ads per model
Cron (weekly, e.g. Mondays 07:00 Brasília):  0 7 * * 1  cd /srv && python -m scripts.collect_dealer_ads
Needs APIFY_TOKEN (free Apify account) in the environment. A sweep costs
$0.20 per 1,000 ads returned; dry-run still spends credits, it only skips writing.
"""
import argparse
import json
import sys

from app import db
from app.dealer_ads import collect
from app.dealer_ads.queries import DEFAULT_QUERIES


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", action="append", default=None,
                   help="collect one model (repeatable, e.g. --model Titano --model Toro)")
    p.add_argument("--dry-run", action="store_true", help="count ads, write nothing")
    p.add_argument("--max-ads", type=int, default=None, help="cap ads per model (default 100)")
    args = p.parse_args(argv)
    queries = DEFAULT_QUERIES
    if args.model:
        wanted = {m.lower() for m in args.model}
        queries = [q for q in DEFAULT_QUERIES if q["model"].lower() in wanted]
        if not queries:
            print(json.dumps({"status": "error",
                              "error": f"unknown model(s): {', '.join(args.model)}"},
                             ensure_ascii=False))
            return 2
    db.init_db()
    out = collect.collect_once(queries=queries, max_ads=args.max_ads, dry_run=args.dry_run)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
