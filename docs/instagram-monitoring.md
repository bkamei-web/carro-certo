# Instagram monitoring — dealer ads (v1)

What it is: a sweep of the Meta Ad Library for active Instagram ads from
Brazilian car dealerships, across the whole Carro Certo catalog. It answers
"what are dealers advertising right now, for which model, since when". This
is a Carro Certo project: it has nothing to do with the Titano work — the
pickup-only watchlist of the first version came from that association and
was replaced by the full catalog.

## Why Apify, not the official API

| Route | Brazilian commercial ads? | What Breno needs | Cost |
| --- | --- | --- | --- |
| Official Meta Ad Library API (`ads_archive`) | **No.** It returns political/social-issue ads worldwide plus ads delivered in the EU/UK. A dealership ad shown only in Brazil is invisible to it. | Meta developer app + identity confirmation (gov ID) + app review / business verification (days–weeks) | Free per call |
| Public Ad Library web UI | Yes, all ads | Nothing — but no bulk access; scraping it yourself means fighting rate limits on datacenter IPs | Free, brittle |
| **Apify Ad Library Scraper actor (chosen)** | **Yes** — it reads the same public Ad Library through residential proxies | **Free Apify account + API token** (`APIFY_TOKEN`) | $0.20 per 1,000 ads; free plan includes $5/month in credits |

The official API was ruled out on coverage, not on price: even with a token
and a verified app, it would return zero Brazilian dealership ads. Apify is
the only route that works without Breno buying anything — the $5/month free
credit covers roughly 25,000 ads.

## Cost

A sweep costs $0.20 per 1,000 ads returned. The watchlist is 98 queries
(one per unique brand+model in the catalog), at most 100 ads each, so one
full sweep costs **at most 98 × 100 × $0.20/1,000 = $1.96**. The real cost
is lower: most models return far fewer than 100 active ads. A single full
test sweep fits in the free plan's $5/month with room to spare — but a
**weekly** full-catalog sweep can exceed it: up to ~$7.84/month at the
100-ads-per-model cap, and the first real sweep will show the actual
per-model counts. If the weekly cost is too high, lower `DEALER_ADS_MAX_ADS`
or sweep less often; the per-model counts in `GET /api/admin/dealer-ads`
show which models are worth watching closely.

## How it works

- **Watchlist**: `app/dealer_ads/queries.py` — built from
  `data/catalog_new.csv`: one Apify run per unique (brand, model), 187
  versions deduped to 98 queries. Keyword = the full "Brand Model" phrase
  (a bare model name is too noisy: "Toro" is also a bull, "Strada" is a
  street). Country `BR`, active ads only, at most `DEALER_ADS_MAX_ADS`
  (default 100) ads per model. The pickups are in the list naturally, as
  catalog models — nothing is special-cased.
- **Collector**: `app/dealer_ads/apify.py` (Apify REST client, plain httpx —
  no `apify-client` dependency) + `app/dealer_ads/collect.py` (sweep,
  storage, run record). Actor: `lagenuina_agency~meta-ad-library-scraper`
  (overridable with `APIFY_ADS_ACTOR`).
- **Storage**: `dealer_ads` table (one row per source + ad + query) and
  `dealer_ad_runs` (one row per sweep). Re-collection refreshes `last_seen`
  and the ad fields but keeps `first_seen`, so long-running ads are visible.
  Only Instagram ads are kept: rows whose platforms are known and exclude
  Instagram are dropped; rows with no platform info are kept as `unknown`.
- **Review**: `GET /api/admin/dealer-ads` (same `X-Admin-Token` auth as the
  other admin endpoints) returns counts by model, the advertisers, recent
  ads, and the last sweep. Optional `?brand=` / `?model=` filters.
- **Trigger**: `POST /api/admin/dealer-ads/collect` starts a sweep in the
  background (same pattern as the listings collect endpoint).

## Running it

```bash
# once, locally or on Railway
export APIFY_TOKEN=<token from apify.com → Settings → Integrations>

python -m scripts.collect_dealer_ads                 # whole catalog watchlist
python -m scripts.collect_dealer_ads --model Titano  # one model
python -m scripts.collect_dealer_ads --dry-run       # count only, write nothing
```

A sweep spends Apify credits ($0.20/1,000 ads returned) — dry-run also
spends credits, it only skips writing to the database. Without a token the
script fails cleanly (`APIFY_TOKEN is not set... No run was started, so
nothing was charged`) and records an `error` run.

## Deploy (Railway)

1. Create a free Apify account (no credit card) and copy the API token.
2. Add the `APIFY_TOKEN` variable to the `carro-certo` service (production).
3. Optional: a second Cron service like `carro-certo-collect`, from the same
   repo, with a weekly schedule (e.g. `0 7 * * 1`, Mondays 07:00 Brasília).
   The sweep must run inside the web service — the SQLite database lives on
   its volume, so a Cron that ran the script in its own container would
   collect into a database nobody reads. Use the same pattern as the
   listings Cron: the Cron service's start command POSTs to the web
   service's endpoint (needs `CARROCERTO_ADMIN_TOKEN` on the Cron service):

   ```bash
   python -c "import urllib.request, os; req = urllib.request.Request('https://carro-certo-production.up.railway.app/api/admin/dealer-ads/collect', data=b'', headers={'X-Admin-Token': os.environ['CARROCERTO_ADMIN_TOKEN']}, method='POST'); print(urllib.request.urlopen(req, timeout=120).read().decode())"
   ```

   The script (`python -m scripts.collect_dealer_ads`) is for local runs and
   for one-off manual runs on a machine with the database file.

## Limits (v1)

- Keyword search matches ad text, so a model name inside an unrelated ad
  can slip in; advertiser names come from the ad itself, so review the
  `page_name` column before treating a row as a dealer ad.
- No per-dealer targeting yet: the repo has only brand-level dealer counts,
  so v1 monitors by model. To watch one dealership, add its Facebook Page
  ID — the actor accepts `pageIds` as well as keywords (a small collector
  change).
- No creative files are stored — only text, dates, platforms and links.
  `media_urls` keeps the actor's image/video URLs, which expire.
- No spend or reach: the Ad Library only publishes those for political /
  EU ads, not for Brazilian commercial ads.
- The actor is a third-party scraper of a public page: if Meta changes the
  Ad Library, the actor (maintained by its author) is the part that adapts,
  not this repo.
- A full sweep is 98 queries; a weekly full-catalog sweep can exceed the
  $5/month free credit (see Cost above). Watch the actual per-model counts
  before committing to a weekly cadence.

## What Breno still needs to provide

- **A free Apify account + `APIFY_TOKEN`** (apify.com → sign up → Settings →
  Integrations → API token). Nothing else: no Meta app, no Facebook login,
  no payment.

## Verification status (2026-12-06)

- No token was available, so no real Apify run happened. The no-token run
  returns the clean `APIFY_TOKEN is not set` error above.
- The full pipeline was exercised offline with fixture rows through the
  same normalize → store → summary path (temp DB only, never production):
  4 ads stored across Titano (2), Toro (1), Hilux (1); 1 Facebook-only
  row correctly filtered out.
- Tests: `tests/test_dealer_ads.py`, 16 tests (normalize, storage upsert,
  collect with fake clients, mocked Apify run flow, admin endpoint,
  catalog watchlist: 187 versions → 98 deduped queries).
