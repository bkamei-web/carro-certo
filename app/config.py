"""Market parameters. Every number here is a reference value with a date.
Replace with live feeds (ANP, BCB/Focus, SEFAZ) in production; see README."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = Path(os.environ.get("CARROCERTO_DB", ROOT / "carrocerto.db"))
ADMIN_TOKEN = os.environ.get("CARROCERTO_ADMIN_TOKEN", "")  # empty = admin routes disabled

# Real market feeds (see README, "Trade-in valuation"). No key is ever written to a file:
# the ReefAPI key (Webmotors listings) lives only in the Railway variables as REEF_API_KEY.
REEF_API_KEY = os.environ.get("REEF_API_KEY", "")
# Valuation rule: "median" = median of real regional ads (production); "regression" = hedonic ridge model.
VALUATION_MODE = os.environ.get("CARROCERTO_VALUATION_MODE", "median")
VALUATION_MIN_ADS = int(os.environ.get("CARROCERTO_VALUATION_MIN_ADS", "5"))
# Instagram dealer-ad monitoring (Meta Ad Library via Apify; see docs/instagram-monitoring.md).
# The token lives only in the environment (Railway variable APIFY_TOKEN) and is never
# written to a file. Free Apify account; the actor costs $0.20 per 1,000 ads returned.
APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "")
APIFY_ADS_ACTOR = os.environ.get(
    "APIFY_ADS_ACTOR", "lagenuina_agency~meta-ad-library-scraper")
DEALER_ADS_COUNTRY = os.environ.get("DEALER_ADS_COUNTRY", "BR")
DEALER_ADS_MAX_ADS = int(os.environ.get("DEALER_ADS_MAX_ADS", "100"))
# Daily listings collection runs as a separate Railway Cron (scripts/collect_listings.py),
# never as a thread inside the web service, so it never runs twice on scaled replicas.
LISTINGS_COLLECT = os.environ.get("CARROCERTO_LISTINGS_COLLECT", "daily")


def persistent_secret(env_name: str, make) -> str:
    """A secret from the environment, or else one generated once and kept in secrets.json next to the database
    (on the persistent volume), so a fresh deploy works without hand-made keys and restarts keep the same value."""
    import json
    if os.environ.get(env_name):
        return os.environ[env_name]
    path = DB_PATH.parent / "secrets.json"
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError):
        data = {}
    if env_name not in data:
        data[env_name] = make()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(data))
            path.chmod(0o600)
        except OSError:
            pass  # read-only disk: the value lives for this process only
    return data[env_name]
AS_OF = "2026-11"
REF_YEAR = 2026

# IPVA, automobile (flex/gasoline), % a.a. Reference rates; confirm with each SEFAZ.
# EV/hybrid exemptions differ by state and are not modelled.
IPVA = {"AC": 2, "AL": 3, "AP": 3, "AM": 3, "BA": 2.5, "CE": 3, "DF": 3, "ES": 2, "GO": 3.75,
        "MA": 2.5, "MT": 3, "MS": 3, "MG": 4, "PA": 2.5, "PB": 2.5, "PR": 1.9, "PE": 2.4, "PI": 2.5,
        "RJ": 4, "RN": 3, "RS": 3, "RO": 3, "RR": 3, "SC": 2, "SP": 4, "SE": 2.5, "TO": 2}
# Relative insurance risk by state (theft/robbery and repair-cost proxy). Calibrate with insurer quotes.
INS_UF = {"AC": .85, "AL": .95, "AP": .9, "AM": 1, "BA": 1.05, "CE": 1.05, "DF": 1, "ES": .95, "GO": 1.05,
          "MA": .95, "MT": 1, "MS": .95, "MG": 1, "PA": 1.05, "PB": .95, "PR": .95, "PE": 1.1, "PI": .9,
          "RJ": 1.3, "RN": 1, "RS": 1, "RO": .95, "RR": .85, "SC": .9, "SP": 1.2, "SE": .95, "TO": .9}
REGION = {**{u: "N" for u in ["AC", "AP", "AM", "PA", "RO", "RR", "TO"]},
          **{u: "NE" for u in ["AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"]},
          **{u: "CO" for u in ["DF", "GO", "MT", "MS"]},
          **{u: "SE" for u in ["ES", "MG", "RJ", "SP"]},
          **{u: "S" for u in ["PR", "RS", "SC"]}}

DEFAULT_PRICES = {"gas": 6.47, "eta": 4.35, "die": 7.19, "kwh": 0.95, "kwh_pub": 2.00}
# Fallbacks only: live values come from the Banco Central (app/rates.py). BCB Sep/2026: 26.18% a.a.; Selic 13.75%.
DEFAULT_FINANCE = {"cdc_rate": 1.96, "promo_rate": 0.99, "promo_term": 36, "promo_down": 50,
                   "cdi": 13.65, "fees": 1200, "ir_on_cdi": 0.15}
IOF_FIXED, IOF_DAILY = 0.0038, 0.000082

# Used-car channel priors, as a share of the model-predicted PRIVATE ASKING price.
# The engine replaces these with ratios learned from transaction data (shrinkage, k = prior weight).
CHANNEL_PRIORS = {
    "private_sale": 0.94,   # private ask -> private closed deal
    "dealer_tradein": 0.82, # dealer trade-in appraisal (on top of new-car purchase)
    "instant_buyer": 0.79,  # instant-buy platforms / dealer buys outright
    "auction": 0.72,
}
CHANNEL_PRIOR_WEIGHT = 25
DEALER_LISTING_PREMIUM_PRIOR = 0.08
# Adjustments not observable in listings (need inspection data) — priors, flagged as such in output.
CONDITION_ADJ = {"excelente": 0.03, "bom": 0.0, "regular": -0.07, "ruim": -0.15}
HISTORY_ADJ = {"nenhum": 0.0, "sinistro": -0.12, "leilao": -0.25}


# Tiered IPVA for cars in 2026 where the state rate depends on power or value (SEFAZ / press, Dec 2026).
# Each rule: (measure, upper limit inclusive, rate %); the last one has no limit.
IPVA_TIERS = {
    "AL": [("hp", 80, 2.75), ("hp", 160, 3.0), (None, None, 3.25)],
    "CE": [("hp", 100, 2.5), ("hp", 180, 3.0), (None, None, 3.5)],
    "GO": [("hp", 100, 3.0), (None, None, 3.75)],
    "MA": [("price", 150000, 2.5), (None, None, 3.0)],
    "PI": [("price", 150000, 2.5), (None, None, 3.0)],
    "SE": [("price", 120000, 2.5), (None, None, 3.0)],
    "TO": [("hp", 100, 2.5), (None, None, 3.5)],
    "AM": [("hp", 85, 1.5), (None, None, 2.0)],   # by engine: up to 1.0 litre 1.5%; power stands in for displacement
    "MT": [("hp", 85, 2.0), (None, None, 3.0)],
}
