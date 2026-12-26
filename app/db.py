"""SQLite storage. Schema is plain SQL so it ports to Postgres unchanged (swap the driver)."""
import csv
import sqlite3
from contextlib import contextmanager
from .config import DB_PATH, DATA_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS catalog_versions (
  id TEXT PRIMARY KEY, brand TEXT, model TEXT, version TEXT, body TEXT, price REAL, fuel TEXT, flex INTEGER,
  trans TEXT, seats INTEGER, trunk_l INTEGER, hp INTEGER, kml_city REAL, kml_hwy REAL, kwh_100km REAL,
  ev_range_km REAL, safety INTEGER, tech INTEGER, dep_rate REAL, ins_factor REAL, service_year REAL,
  brand_origin TEXT, price_source TEXT, status TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS used_families (
  family_id TEXT PRIMARY KEY, brand TEXT, model TEXT, body TEXT, first_year INTEGER, last_year INTEGER,
  ref_new_price REAL, dep_rate REAL, brand_origin TEXT, aliases TEXT, fipe_code TEXT);
-- Asking prices from classifieds / dealer stock feeds. delisted_on = proxy for sale.
-- condition: 'new' (0 km) or 'used'; NULL = legacy rows collected before the column
-- existed. The used-car medians treat NULL as used (legacy behaviour, unchanged);
-- only rows explicitly marked 'new' are excluded.
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, external_id TEXT, family_id TEXT NOT NULL,
  version_text TEXT, model_year INTEGER NOT NULL, km INTEGER NOT NULL, uf TEXT NOT NULL,
  seller_type TEXT NOT NULL CHECK (seller_type IN ('private','dealer')), asking_price REAL NOT NULL,
  listed_on TEXT NOT NULL, delisted_on TEXT, synthetic INTEGER DEFAULT 0, condition TEXT,
  UNIQUE(source, external_id));
CREATE INDEX IF NOT EXISTS ix_listings_family ON listings(family_id, model_year);
CREATE INDEX IF NOT EXISTS ix_listings_family_uf ON listings(family_id, uf, listed_on);
-- One row per run of the daily listings collection (scripts/collect_listings.py / Railway Cron).
CREATE TABLE IF NOT EXISTS feed_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, started_at TEXT NOT NULL,
  finished_at TEXT, listings_inserted INTEGER DEFAULT 0, duplicates INTEGER DEFAULT 0,
  unmatched INTEGER DEFAULT 0, invalid INTEGER DEFAULT 0, families INTEGER DEFAULT 0,
  status TEXT NOT NULL, error TEXT);
-- Closed prices: licensed transaction indices, dealer appraisal logs, auctions, user-reported deals.
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, channel TEXT NOT NULL
    CHECK (channel IN ('private_sale','dealer_tradein','instant_buyer','auction')),
  family_id TEXT NOT NULL, model_year INTEGER NOT NULL, km INTEGER, uf TEXT, price REAL NOT NULL,
  closed_on TEXT NOT NULL, synthetic INTEGER DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS ix_tx_family ON transactions(family_id, channel);
-- Instagram dealer ads (Meta Ad Library via the Apify actor). One row per
-- (source, ad, query): the same ad can match several watchlist terms.
-- Never invented: a row exists only if the source returned that ad.
CREATE TABLE IF NOT EXISTS dealer_ads (
  source TEXT NOT NULL, ad_archive_id TEXT NOT NULL, query TEXT NOT NULL,
  brand TEXT NOT NULL, model TEXT NOT NULL, platform TEXT NOT NULL,
  page_name TEXT, page_id TEXT, ad_text TEXT, title TEXT, cta_text TEXT,
  link_url TEXT, ad_library_url TEXT, creative_type TEXT, media_urls TEXT,
  started_on TEXT, ended_on TEXT, is_active INTEGER DEFAULT 1,
  first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, raw_json TEXT,
  preco_anunciado REAL, preco_de REAL, parcela_anunciada REAL,
  prazo_parcelas INTEGER, taxa_zero INTEGER, bonus_rs REAL,
  ipva_gratis INTEGER, emplac_gratis INTEGER, preco_confianca TEXT,
  valores_extraidos TEXT, local_inferido TEXT, provavel_usado INTEGER,
  canal_direto INTEGER,
  PRIMARY KEY (source, ad_archive_id, query));
CREATE INDEX IF NOT EXISTS ix_dealer_ads_brand_model ON dealer_ads(brand, model, last_seen);
-- Qualified dealer offers (round 24): one row per model whose announced
-- prices/conditions passed the qualification (cluster of >= 3 advertisers
-- within +-5%, sanity ceiling vs the model's cheapest list price, P25
-- cross-check against the app's own 0km listings, 30-day recency, no
-- probable-used / direct-sale ads). Precomputed at sweep end and by the
-- admin extract endpoint; /api/simulate only READS this registry and
-- never lets it touch score, order or anchor.
CREATE TABLE IF NOT EXISTS dealer_offers (
  brand TEXT NOT NULL, model TEXT NOT NULL,
  preco_oferta REAL, n_anunciantes INTEGER DEFAULT 0, n_anuncios INTEGER DEFAULT 0,
  tabela_min REAL, desconto_pct REAL, abaixo_p25 INTEGER DEFAULT 0,
  ufs TEXT, anunciantes TEXT, anuncio_url TEXT, anuncio_pagina TEXT, anuncio_local TEXT,
  taxa_zero_lojas INTEGER DEFAULT 0, bonus_rs REAL, bonus_lojas INTEGER DEFAULT 0,
  ipva_gratis_lojas INTEGER DEFAULT 0, emplac_gratis_lojas INTEGER DEFAULT 0,
  parcela_min REAL, varredura_em TEXT, calculado_em TEXT,
  PRIMARY KEY (brand, model));
-- Price-bearing ads excluded from the qualified registry, counted by
-- reason (round 24, C2): usado, canal_direto, recencia, confianca_baixa,
-- teto_sanidade, cruzamento_p25, sem_cluster, sem_tabela.
CREATE TABLE IF NOT EXISTS dealer_offer_quarantine (
  motivo TEXT PRIMARY KEY, anuncios INTEGER NOT NULL);
-- Price / offer alerts (round 28, item 2): one row per (e-mail, model).
-- The snapshot (last_offer_price / last_list_price) is what the subscriber
-- was last told; it moves only when an e-mail is actually sent, and the
-- weekly cap reads last_sent_at. Unsubscribe is by the row's token.
CREATE TABLE IF NOT EXISTS price_alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL, family_id TEXT NOT NULL, version_id TEXT,
  brand TEXT, model TEXT, cidade TEXT, uf TEXT,
  token TEXT NOT NULL UNIQUE, active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, last_sent_at TEXT,
  last_offer_price REAL, last_list_price REAL,
  UNIQUE(email, family_id));
-- Write counter for the valuation caches (round 23, F4): bumped by every
-- write path that can change what the fitted/ratio/depreciation caches see
-- (INSERT via ingest, DELETE via purge_synthetic, UPDATE via re-attribution),
-- because a MAX(id) version does not move on UPDATE/DELETE.
CREATE TABLE IF NOT EXISTS data_epoch (
  id INTEGER PRIMARY KEY, v INTEGER NOT NULL);
-- One row per sweep of the dealer-ads watchlist (scripts/collect_dealer_ads.py).
CREATE TABLE IF NOT EXISTS dealer_ad_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, started_at TEXT NOT NULL,
  finished_at TEXT, ads_seen INTEGER DEFAULT 0, ads_new INTEGER DEFAULT 0,
  ads_updated INTEGER DEFAULT 0, queries INTEGER DEFAULT 0,
  status TEXT NOT NULL, error TEXT);
"""


def connect():
    # timeout=30 + busy_timeout: a concurrent writer (a sweep, a collection)
    # waits instead of failing instantly with "database is locked".
    con = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=30000")
    return con


@contextmanager
def session():
    con = connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()


def bump_data_epoch(con) -> None:
    """Advance the write counter the valuation cache version folds in
    (app/valuation/engine.py data_version). Called by the listings/
    transactions write paths whenever they actually change a row; the table
    is created lazily so databases that predate the counter keep working."""
    con.execute("CREATE TABLE IF NOT EXISTS data_epoch (id INTEGER PRIMARY KEY, v INTEGER NOT NULL)")
    con.execute("INSERT INTO data_epoch (id, v) VALUES (1, 1) "
                "ON CONFLICT(id) DO UPDATE SET v = v + 1")


def _num(v):
    try:
        f = float(v)
        return int(f) if f.is_integer() and "." not in str(v) else f
    except (TypeError, ValueError):
        return v


def load_reference_data(con):
    con.executescript(SCHEMA)
    for table, fname, key in [("catalog_versions", "catalog_new.csv", "id"),
                              ("used_families", "used_families.csv", "family_id")]:
        with open(DATA_DIR / fname, newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        cols = list(rows[0].keys())
        con.execute(f"DELETE FROM {table}")
        con.executemany(
            f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
            [[_num(r[c]) for c in cols] for r in rows])


def add_missing_families(con):
    """Every catalog model gets a used-car family, so partner listings of new models (Leapmotor, GAC...) are matched and
    their resale can be measured. Generated families cover the last three model years until a curated row replaces them."""
    from .config import REF_YEAR
    import re
    known = set()
    for f in con.execute("SELECT brand, model, aliases FROM used_families"):
        b = f["brand"].lower().replace("caoa ", "")
        known.add((b, f["model"].lower()))
        known.update((b, a.strip().lower()) for a in f["aliases"].split("|"))
    models = {}
    for c in con.execute("SELECT brand, model, body, price, dep_rate, brand_origin FROM catalog_versions"):
        models.setdefault((c["brand"], c["model"]), []).append(dict(c))
    for (brand, model), vs in models.items():
        if (brand.lower().replace("caoa ", ""), model.lower()) in known:
            continue
        fid = "auto-" + re.sub(r"[^a-z0-9]+", "-", f"{brand} {model}".lower()).strip("-")
        deps = sorted(v["dep_rate"] for v in vs)
        con.execute("""INSERT OR REPLACE INTO used_families (family_id, brand, model, body, first_year, last_year, ref_new_price,
                       dep_rate, brand_origin, aliases) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (fid, brand, model, vs[0]["body"], REF_YEAR - 2, REF_YEAR, min(v["price"] for v in vs),
                     deps[len(deps) // 2], vs[0]["brand_origin"], model.lower()))


def init_db():
    with session() as con:
        # WAL is a property of the database file, so it is set once here (startup
        # always runs init_db) instead of on every connection.
        con.execute("PRAGMA journal_mode=WAL")
        # Columns added after the first deploy: SQLite has no "ADD COLUMN IF NOT EXISTS".
        # Runs before load_reference_data, which inserts the CSV columns (including fipe_code).
        cols = [r[1] for r in con.execute("PRAGMA table_info(used_families)")]
        if cols and "fipe_code" not in cols:
            con.execute("ALTER TABLE used_families ADD COLUMN fipe_code TEXT")
        lcols = [r[1] for r in con.execute("PRAGMA table_info(listings)")]
        if lcols and "condition" not in lcols:
            con.execute("ALTER TABLE listings ADD COLUMN condition TEXT")
        # Round 42: catalog lifecycle marking (status in catalog_new.csv —
        # 'discontinued'/'suspended' rows stay in the table so the used-car
        # side and add_missing_families keep seeing them; pricing.catalog()
        # is what stops offering them as new cars).
        ccols = [r[1] for r in con.execute("PRAGMA table_info(catalog_versions)")]
        if ccols and "status" not in ccols:
            con.execute("ALTER TABLE catalog_versions ADD COLUMN status TEXT")
        # Offer extraction columns on dealer_ads (2026-12-08): the price /
        # conditions read out of each ad's text by app/dealer_ads/offers.py.
        # Additive and nullable: rows collected before the extraction keep
        # NULLs until the backfill endpoint fills them.
        dcols = [r[1] for r in con.execute("PRAGMA table_info(dealer_ads)")]
        for col, decl in [("preco_anunciado", "REAL"), ("preco_de", "REAL"),
                          ("parcela_anunciada", "REAL"), ("prazo_parcelas", "INTEGER"),
                          ("taxa_zero", "INTEGER"), ("bonus_rs", "REAL"),
                          ("ipva_gratis", "INTEGER"), ("emplac_gratis", "INTEGER"),
                          ("preco_confianca", "TEXT"), ("valores_extraidos", "TEXT"),
                          ("local_inferido", "TEXT"), ("provavel_usado", "INTEGER"),
                          ("canal_direto", "INTEGER")]:
            if dcols and col not in dcols:
                con.execute(f"ALTER TABLE dealer_ads ADD COLUMN {col} {decl}")
        load_reference_data(con)
        add_missing_families(con)
        n = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    return n
