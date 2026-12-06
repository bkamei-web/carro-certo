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
  brand_origin TEXT, price_source TEXT, updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS used_families (
  family_id TEXT PRIMARY KEY, brand TEXT, model TEXT, body TEXT, first_year INTEGER, last_year INTEGER,
  ref_new_price REAL, dep_rate REAL, brand_origin TEXT, aliases TEXT, fipe_code TEXT);
-- Asking prices from classifieds / dealer stock feeds. delisted_on = proxy for sale.
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, external_id TEXT, family_id TEXT NOT NULL,
  version_text TEXT, model_year INTEGER NOT NULL, km INTEGER NOT NULL, uf TEXT NOT NULL,
  seller_type TEXT NOT NULL CHECK (seller_type IN ('private','dealer')), asking_price REAL NOT NULL,
  listed_on TEXT NOT NULL, delisted_on TEXT, synthetic INTEGER DEFAULT 0,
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
"""


def connect():
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


@contextmanager
def session():
    con = connect()
    try:
        yield con
        con.commit()
    finally:
        con.close()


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
        # Columns added after the first deploy: SQLite has no "ADD COLUMN IF NOT EXISTS".
        # Runs before load_reference_data, which inserts the CSV columns (including fipe_code).
        cols = [r[1] for r in con.execute("PRAGMA table_info(used_families)")]
        if cols and "fipe_code" not in cols:
            con.execute("ALTER TABLE used_families ADD COLUMN fipe_code TEXT")
        load_reference_data(con)
        add_missing_families(con)
        n = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    return n
