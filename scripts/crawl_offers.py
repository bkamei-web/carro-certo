"""Weekly crawl of automaker and bank offer pages.

Usage:  python -m scripts.crawl_offers                 # all sources
        python -m scripts.crawl_offers byd nissan      # some sources
Cron (Mondays 06:15 Brasília):  15 6 * * 1  cd /srv && python -m scripts.crawl_offers
Needs ANTHROPIC_API_KEY (Claude reads the screenshots) and Chromium (Playwright)."""
import json
import sys
from app import db
from app.offers import run

if __name__ == "__main__":
    db.init_db()
    for s in run.crawl_all(sys.argv[1:] or None):
        print(json.dumps(s, ensure_ascii=False))
