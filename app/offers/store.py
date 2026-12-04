"""Validation and storage of extracted offers.

Status flow:
  auto_approved  number re-found in the page's own text, validity date present, model sure of the reading
  needs_review   read only from an image, missing validity or down payment, low confidence, or found via web search
  approved / rejected  set by a person (admin endpoints)
  ended          not on the official page anymore in a later successful crawl
Only auto_approved/approved offers reach buyers.
"""
from __future__ import annotations
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from .. import db, pricing

SQL = """
CREATE TABLE IF NOT EXISTS offers (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source_id TEXT, kind TEXT, brand TEXT, model TEXT, model_ids TEXT,
  version TEXT, offer_type TEXT, rate_month_pct REAL, down_min_pct REAL, term_max INTEGER, list_price REAL, offer_price REAL,
  bonus_value REAL, valid_from TEXT, valid_until TEXT, audience TEXT, conditions TEXT, evidence TEXT, evidence_in TEXT,
  confidence TEXT, source_url TEXT, via TEXT, status TEXT, review_reasons TEXT, first_seen TEXT, last_seen TEXT, reviewed_by TEXT);
CREATE TABLE IF NOT EXISTS bank_rates (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source_id TEXT, bank TEXT, product TEXT, rate_from_month_pct REAL,
  rate_example_month_pct REAL, cet_example_year_pct REAL, term_example INTEGER, evidence TEXT, source_url TEXT, via TEXT,
  status TEXT, review_reasons TEXT, first_seen TEXT, last_seen TEXT);
CREATE TABLE IF NOT EXISTS crawl_runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, started_at TEXT, finished_at TEXT, source_id TEXT, method TEXT, pages INTEGER,
  blocked INTEGER, offers INTEGER, auto_approved INTEGER, needs_review INTEGER, error TEXT);
"""


def init():
    with db.session() as con:
        con.executescript(SQL)


def _norm(s):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()).strip()


def _num_variants(x, pct=False):
    if x is None:
        return []
    if pct:
        v = {f"{x:.2f}".replace(".", ","), f"{x:.2f}", f"{x:g}".replace(".", ","), f"{x:g}"}
        return [s + "%" for s in v] + [s + " %" for s in v]
    out = []
    for v in dict.fromkeys((int(x), int(round(x)))):  # 1.866,90 is shown as "1.866", not "1.867"
        out += [f"{v:,}".replace(",", "."), str(v)]
    return out


def _found(text, variants):
    t = re.sub(r"\s+", " ", text or "")
    return any(s in t for s in variants)


def match_models(brand, model):
    """Catalog version ids this offer applies to (all of the brand when model is None)."""
    b, m = _norm(brand), _norm(model)
    ids = []
    for c in pricing.catalog():
        if _norm(c["brand"]) != b and not (b in _norm(c["brand"]) or _norm(c["brand"]) in b):
            continue
        if not m or _norm(c["model"]) in m or m in _norm(c["model"] + " " + c["version"]):
            ids.append(c["id"])
    return ids


def validate_offer(o: dict, src: dict, page_text: str | None, today: date | None = None):
    """Returns (offer or None if invalid, status, reasons)."""
    today = today or date.today()
    reasons = []
    if not any(_norm(b) in _norm(o["brand"]) or _norm(o["brand"]) in _norm(b) for b in src["brands"]):
        return None, None, ["marca diferente da fonte"]
    sub = o["offer_type"] == "assinatura"
    for k, lo, hi in [("rate_month_pct", 0, 5), ("down_min_pct", 0, 100), ("term_max", 1, 96),
                      ("list_price", 20000, 3000000), ("offer_price", 300, 60000) if sub else ("offer_price", 20000, 3000000),
                      ("bonus_value", 0, 200000)]:
        if o.get(k) is not None and not lo <= o[k] <= hi:
            return None, None, [f"{k} fora da faixa plausível"]
    for k in ("valid_until", "valid_from"):
        if o.get(k):
            try:
                date.fromisoformat(o[k])
            except ValueError:
                o[k] = None
                reasons.append(f"{k} ilegível")
    if o.get("valid_until") and date.fromisoformat(o["valid_until"]) < today:
        return None, None, ["oferta já vencida"]
    if o["offer_type"] == "taxa_financiamento" and o.get("rate_month_pct") is None:
        return None, None, ["taxa sem valor"]
    if o["offer_type"] in ("preco_promocional", "assinatura") and o.get("offer_price") is None:
        return None, None, ["preço sem valor"]
    o["model_ids"] = match_models(o["brand"], o.get("model"))
    if not o["model_ids"]:
        reasons.append("modelo não encontrado no catálogo")
    if page_text is None:
        reasons.append("obtida por busca na web (site oficial não acessível)")
    else:
        key = {"taxa_financiamento": _num_variants(o.get("rate_month_pct"), pct=True),
               "preco_promocional": _num_variants(o.get("offer_price")),
               "assinatura": _num_variants(o.get("offer_price")),
               "bonus_usado": _num_variants(o.get("bonus_value"))}.get(o["offer_type"], [])
        if not key or not _found(page_text, key):
            reasons.append("número lido só na imagem; conferir")
    if not o.get("valid_until") and not sub:  # subscription prices are standing list prices; a weekly re-read keeps them fresh
        reasons.append("sem validade informada")
    if o["offer_type"] == "taxa_financiamento" and o.get("down_min_pct") is None:
        reasons.append("entrada mínima não informada")
    if o["confidence"] != "alta":
        reasons.append(f"leitura com confiança {o['confidence']}")
    return o, ("needs_review" if reasons else "auto_approved"), reasons


def _hash(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False, default=str).encode()).hexdigest()[:20]


def save_offers(src, items, via):
    """items: list of (offer, status, reasons). Returns ids seen in this run."""
    now = datetime.now().isoformat(timespec="seconds")
    seen = []
    with db.session() as con:
        con.executescript(SQL)
        for o, status, reasons in items:
            h = _hash(src["id"], _norm(o["brand"]), _norm(o.get("model")), _norm(o.get("version")), o["offer_type"], o.get("rate_month_pct"),
                      o.get("down_min_pct"), o.get("term_max"), o.get("offer_price"), o.get("bonus_value"), o.get("valid_until"))
            row = con.execute("SELECT id, status FROM offers WHERE hash=?", (h,)).fetchone()
            if row:
                keep = row["status"] if row["status"] in ("approved", "rejected") else status
                con.execute("UPDATE offers SET last_seen=?, status=?, review_reasons=? WHERE id=?",
                            (now, keep, json.dumps(reasons, ensure_ascii=False), row["id"]))
                seen.append(row["id"])
                continue
            cur = con.execute("""INSERT INTO offers (hash, source_id, kind, brand, model, model_ids, version, offer_type, rate_month_pct, down_min_pct,
                term_max, list_price, offer_price, bonus_value, valid_from, valid_until, audience, conditions, evidence, evidence_in, confidence,
                source_url, via, status, review_reasons, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (h, src["id"], src["kind"], o["brand"], o.get("model"), json.dumps(o.get("model_ids", [])), o.get("version"), o["offer_type"],
                 o.get("rate_month_pct"), o.get("down_min_pct"), o.get("term_max"), o.get("list_price"), o.get("offer_price"), o.get("bonus_value"),
                 o.get("valid_from"), o.get("valid_until"), o.get("audience"), o.get("conditions"), o.get("evidence"), o.get("evidence_in"),
                 o.get("confidence"), o.get("source_url"), via, status, json.dumps(reasons, ensure_ascii=False), now, now))
            seen.append(cur.lastrowid)
    return seen


def end_missing(src_id, seen_ids):
    """After a successful official-site crawl, offers of that source that disappeared are marked ended."""
    with db.session() as con:
        con.executescript(SQL)
        q = "UPDATE offers SET status='ended' WHERE source_id=? AND via='site' AND status IN ('auto_approved','approved','needs_review')"
        if seen_ids:
            q += f" AND id NOT IN ({','.join('?' * len(seen_ids))})"
        con.execute(q, (src_id, *seen_ids))


def save_bank_rates(src, rates, via):
    now = datetime.now().isoformat(timespec="seconds")
    with db.session() as con:
        con.executescript(SQL)
        for r in rates:
            reasons = []
            if r.get("rate_example_month_pct") is not None and not 0.3 <= r["rate_example_month_pct"] <= 5:
                continue
            if via != "site":
                reasons.append("obtida por busca na web")
            status = "needs_review" if reasons else "auto_approved"
            h = _hash(src["id"], r["product"], r.get("rate_from_month_pct"), r.get("rate_example_month_pct"), r.get("cet_example_year_pct"))
            con.execute("""INSERT INTO bank_rates (hash, source_id, bank, product, rate_from_month_pct, rate_example_month_pct, cet_example_year_pct,
                term_example, evidence, source_url, via, status, review_reasons, first_seen, last_seen) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(hash) DO UPDATE SET last_seen=excluded.last_seen""",
                (h, src["id"], src["brands"][0], r["product"], r.get("rate_from_month_pct"), r.get("rate_example_month_pct"),
                 r.get("cet_example_year_pct"), r.get("term_example"), r.get("evidence"), r.get("source_url"), via, status,
                 json.dumps(reasons, ensure_ascii=False), now, now))


def live_offers(brand=None, offer_type=None, today=None):
    """Offers buyers may see: approved/auto-approved and not past their validity."""
    today = (today or date.today()).isoformat()
    init()
    q = "SELECT * FROM offers WHERE status IN ('auto_approved','approved') AND (valid_until IS NULL OR valid_until >= ?)"
    args = [today]
    if brand:
        q += " AND brand=?"
        args.append(brand)
    if offer_type:
        q += " AND offer_type=?"
        args.append(offer_type)
    with db.session() as con:
        rows = [dict(r) for r in con.execute(q + " ORDER BY brand, model", args)]
    for r in rows:
        r["model_ids"] = json.loads(r["model_ids"] or "[]")
    return rows


def retail_0km_reference(max_age_days=21, min_banks=3):
    """Median of the example rates retail banks publish for NEW cars (no used-car mix). None if too few banks."""
    init()
    with db.session() as con:
        rows = con.execute("""SELECT bank, rate_example_month_pct r, source_url, last_seen FROM bank_rates
                              WHERE status IN ('auto_approved','approved') AND product = '0km' AND rate_example_month_pct IS NOT NULL
                              AND julianday('now') - julianday(last_seen) <= ? ORDER BY last_seen DESC""", (max_age_days,)).fetchall()
    per_bank = {}
    for r in rows:
        per_bank.setdefault(r["bank"], dict(r))
    if len(per_bank) < min_banks:
        return None
    vals = sorted(b["r"] for b in per_bank.values())
    mid = len(vals) // 2
    med = vals[mid] if len(vals) % 2 else (vals[mid - 1] + vals[mid]) / 2
    return {"month_pct": round(med, 2), "banks": list(per_bank.values())}
