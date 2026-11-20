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
  ref_new_price REAL, dep_rate REAL, brand_origin TEXT, aliases TEXT);
-- Asking prices from classifieds / dealer stock feeds. delisted_on = proxy for sale.
CREATE TABLE IF NOT EXISTS listings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, external_id TEXT, family_id TEXT NOT NULL,
  version_text TEXT, model_year INTEGER NOT NULL, km INTEGER NOT NULL, uf TEXT NOT NULL,
  seller_type TEXT NOT NULL CHECK (seller_type IN ('private','dealer')), asking_price REAL NOT NULL,
  listed_on TEXT NOT NULL, delisted_on TEXT, synthetic INTEGER DEFAULT 0,
  UNIQUE(source, external_id));
CREATE INDEX IF NOT EXISTS ix_listings_family ON listings(family_id, model_year);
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


def init_db():
    with session() as con:
        load_reference_data(con)
        n = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    return n
