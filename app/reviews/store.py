"""Storage, validation and ingestion of review data.

Two kinds of signal, kept apart because they measure different things:
  consumer_reputation  Reclame Aqui indicators of a BRAND (the automaker's after-sales service), per 6-month period
  expert_reviews       a publication's review of a MODEL or VERSION (road tests, comparisons, long-term tests)

Status flow (same as offers):
  approved      loaded from a curated/licensed CSV feed, or approved by a person
  needs_review  found by the web-search collector, or a number that does not add up
  rejected      set by a person
Only approved rows reach buyers. Rows are never scraped: CSV feeds, partner data, or search results reviewed by a person.
"""
from __future__ import annotations
import csv
import hashlib
import io
import json
from datetime import date
from urllib.parse import urlparse
from .. import db
from ..offers.store import match_models, _norm

SOURCES = {
    "reclame_aqui": {"kind": "consumer", "name": "Reclame Aqui", "domains": ["reclameaqui.com.br"]},
    "consumidor_gov": {"kind": "consumer", "name": "Consumidor.gov.br", "domains": ["consumidor.gov.br"]},
    "autoesporte": {"kind": "expert", "name": "Autoesporte", "domains": ["autoesporte.globo.com"]},
    "quatrorodas": {"kind": "expert", "name": "Quatro Rodas", "domains": ["quatrorodas.abril.com.br"]},
    # Its terms allow quoting excerpts with clear credit and a link to the original; we keep only a short paraphrased
    # verdict plus the article URL (shown as the source), never the article text.
    "autoentusiastas": {"kind": "expert", "name": "Autoentusiastas", "domains": ["autoentusiastas.com.br"]},
    # A reviewer's own stated score, typed in by a person who watched the video. Never data from the YouTube API
    # (its policies forbid mixing API data into external scores); API results are only listed as links (youtube.py).
    "youtube": {"kind": "expert", "name": "YouTube (canal especializado)", "domains": ["youtube.com", "youtu.be"]},
}
REVIEW_TYPES = ("avaliacao", "comparativo", "longa_duracao", "primeiras_impressoes")

SQL = """
CREATE TABLE IF NOT EXISTS consumer_reputation (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source TEXT NOT NULL, brand TEXT NOT NULL, company TEXT,
  period_start TEXT, period_end TEXT NOT NULL, ra_score REAL, consumer_score REAL, answered_pct REAL, solved_pct REAL,
  would_return_pct REAL, complaints INTEGER, evaluated INTEGER, avg_response TEXT, units_sold_12m INTEGER,
  source_url TEXT, evidence TEXT, via TEXT, status TEXT, review_reasons TEXT, synthetic INTEGER DEFAULT 0,
  captured_on TEXT, reviewed_by TEXT);
CREATE INDEX IF NOT EXISTS ix_cr_brand ON consumer_reputation(brand, status);
CREATE TABLE IF NOT EXISTS expert_reviews (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source TEXT NOT NULL, brand TEXT NOT NULL, model TEXT NOT NULL,
  version TEXT, model_ids TEXT, version_match INTEGER, review_type TEXT, score_raw REAL, score_scale REAL, position INTEGER,
  n_compared INTEGER, published_on TEXT NOT NULL, verdict TEXT, pros TEXT, cons TEXT, url TEXT, evidence TEXT, via TEXT,
  status TEXT, review_reasons TEXT, synthetic INTEGER DEFAULT 0, captured_on TEXT, reviewed_by TEXT);
CREATE INDEX IF NOT EXISTS ix_er_model ON expert_reviews(brand, model, status);
"""


def init():
    with db.session() as con:
        con.executescript(SQL)


def ra_formula(answered_pct, consumer_score, solved_pct, would_return_pct):
    """Reclame Aqui's published formula: AR = (IR*2 + MA*10*3 + IS*3 + IN*2) / 100, on 0-10."""
    if None in (answered_pct, consumer_score, solved_pct, would_return_pct):
        return None
    return (answered_pct * 2 + consumer_score * 10 * 3 + solved_pct * 3 + would_return_pct * 2) / 100


def _f(v):
    if v in (None, ""):
        return None
    if isinstance(v, str):
        v = v.strip().replace("%", "").replace(",", ".")
    return float(v)


def _i(v):
    f = _f(v)
    return None if f is None else int(round(f))


def _date(v):
    if not v:
        return None
    return date.fromisoformat(str(v)[:10]).isoformat()


def _url_ok(url, source):
    host = (urlparse(url or "").hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in SOURCES[source]["domains"])


def _known_brand(brand):
    from .. import pricing
    b = _norm(brand)
    return next((c["brand"] for c in pricing.catalog() if _norm(c["brand"]) == b), None)


def match_catalog(brand, model, version=None):
    """Catalog ids a review applies to, and whether it matched specific versions (1) or the whole model (0).
    An exact model name wins over a prefix ('HB20' does not pull in 'HB20S')."""
    from .. import pricing
    cat = {c["id"]: c for c in pricing.catalog()}
    nm = lambda t: _norm(str(t or "").replace("-", " "))  # noqa: E731  'T-Cross' == 'T CROSS'
    exact = [i for i, c in cat.items() if _norm(c["brand"]) == _norm(brand) and nm(c["model"]) == nm(model)]
    ids = exact or match_models(brand, model)
    if version:
        v = set(_norm(version).split())  # whole words: 'AT' must not match inside 'Platinum'
        vids = [i for i in ids if v <= set(_norm(cat[i]["version"]).split()) or set(_norm(cat[i]["version"]).split()) <= v]
        if vids:
            return vids, 1
    return ids, 0


# ---------------- validation ----------------
def validate_consumer(r: dict, today: date | None = None):
    """Returns (normalized row or None if invalid, reasons that send it to review)."""
    today = today or date.today()
    src = r.get("source") or "reclame_aqui"
    if SOURCES.get(src, {}).get("kind") != "consumer":
        return None, [f"fonte '{src}' não é de consumidores"]
    brand = _known_brand(r.get("brand"))
    if not brand:
        return None, [f"marca '{r.get('brand')}' fora do catálogo"]
    row = {"source": src, "brand": brand, "company": r.get("company") or brand,
           "period_start": _date(r.get("period_start")), "period_end": _date(r.get("period_end")),
           "ra_score": _f(r.get("ra_score")), "consumer_score": _f(r.get("consumer_score")), "answered_pct": _f(r.get("answered_pct")),
           "solved_pct": _f(r.get("solved_pct")), "would_return_pct": _f(r.get("would_return_pct")),
           "complaints": _i(r.get("complaints")), "evaluated": _i(r.get("evaluated")), "avg_response": r.get("avg_response") or None,
           "units_sold_12m": _i(r.get("units_sold_12m")), "source_url": r.get("source_url") or None, "evidence": r.get("evidence") or None,
           "synthetic": int(bool(_i(r.get("synthetic")) or 0))}
    if not row["period_end"]:
        return None, ["sem data final do período"]
    if row["period_end"] > today.isoformat():
        return None, ["período termina no futuro"]
    for k, hi in [("ra_score", 10), ("consumer_score", 10), ("answered_pct", 100), ("solved_pct", 100), ("would_return_pct", 100)]:
        if row[k] is not None and not 0 <= row[k] <= hi:
            return None, [f"{k} fora de 0-{hi}"]
    calc = ra_formula(row["answered_pct"], row["consumer_score"], row["solved_pct"], row["would_return_pct"])
    if row["ra_score"] is None and calc is None:
        return None, ["sem nota nem indicadores para calcular a nota"]
    reasons = []
    if row["ra_score"] is None:
        row["ra_score"] = round(calc, 2)
    elif calc is not None and abs(calc - row["ra_score"]) > 0.3:
        reasons.append(f"nota publicada {row['ra_score']} difere da calculada pelos indicadores ({calc:.1f})")
    if row["source_url"] and not _url_ok(row["source_url"], src):
        reasons.append("link fora do domínio da fonte")
    if row["evaluated"] is None:
        reasons.append("sem número de reclamações avaliadas (confiança não pode ser medida)")
    return row, reasons


def validate_expert(r: dict, today: date | None = None):
    today = today or date.today()
    src = r.get("source")
    if SOURCES.get(src, {}).get("kind") != "expert":
        return None, [f"fonte '{src}' não é de especialistas"]
    brand = _known_brand(r.get("brand"))
    if not brand:
        return None, [f"marca '{r.get('brand')}' fora do catálogo"]
    model = (r.get("model") or "").strip()
    if not model:
        return None, ["sem modelo"]
    row = {"source": src, "brand": brand, "model": model, "version": (r.get("version") or "").strip() or None,
           "review_type": r.get("review_type") or "avaliacao", "score_raw": _f(r.get("score_raw")), "score_scale": _f(r.get("score_scale")),
           "position": _i(r.get("position")), "n_compared": _i(r.get("n_compared")), "published_on": _date(r.get("published_on")),
           "verdict": (r.get("verdict") or "").strip()[:300] or None, "url": r.get("url") or None, "evidence": r.get("evidence") or None,
           "synthetic": int(bool(_i(r.get("synthetic")) or 0))}
    pros, cons = r.get("pros") or [], r.get("cons") or []
    row["pros"] = json.dumps(pros if isinstance(pros, list) else [p.strip() for p in str(pros).split("|") if p.strip()], ensure_ascii=False)
    row["cons"] = json.dumps(cons if isinstance(cons, list) else [c.strip() for c in str(cons).split("|") if c.strip()], ensure_ascii=False)
    if row["review_type"] not in REVIEW_TYPES:
        return None, [f"tipo '{row['review_type']}' desconhecido"]
    if not row["published_on"] or row["published_on"] > today.isoformat():
        return None, ["data de publicação ausente ou no futuro"]
    has_score = row["score_raw"] is not None and row["score_scale"]
    has_rank = row["position"] and row["n_compared"] and row["n_compared"] >= 2
    if not has_score and not has_rank:
        return None, ["sem nota nem posição em comparativo"]
    if has_score and not 0 <= row["score_raw"] <= row["score_scale"]:
        return None, ["nota fora da escala"]
    if has_rank and not 1 <= row["position"] <= row["n_compared"]:
        return None, ["posição fora do comparativo"]
    ids, row["version_match"] = match_catalog(brand, model, row["version"])
    if not ids:
        return None, [f"modelo '{brand} {model}' fora do catálogo"]
    row["model_ids"] = json.dumps(ids)
    reasons = []
    if not row["url"] or not _url_ok(row["url"], src):
        reasons.append("link ausente ou fora do domínio da fonte")
    return row, reasons


def _hash(row, keys):
    return hashlib.sha1("|".join(_norm(row.get(k)) for k in keys).encode()).hexdigest()[:20]


SEARCH_REASON = "encontrado por busca na web: conferir no link antes de aprovar"
AUTO_MAX_AGE_DAYS = 4 * 365


def _same_url(a, b):
    n = lambda u: (u or "").split("#")[0].rstrip("/").replace("://www.", "://").lower()  # noqa: E731
    return n(a) == n(b)


def upsert(kind: str, r: dict, via: str, today: date | None = None, cited: set | None = None) -> dict:
    """Validates and stores one row. via: 'feed' (curated CSV/partner, approved when clean) or 'search'. A search result
    is approved on its own when every check passes and its link is one the web search actually cited (so the page
    exists on the publication's own domain); anything else waits in the queue."""
    init()
    today = today or date.today()
    row, reasons = (validate_consumer if kind == "consumer" else validate_expert)(r, today)
    if row is None:
        return {"status": "invalid", "reasons": reasons}
    if via == "search":
        url = row.get("url") if kind == "expert" else row.get("source_url")
        if not (url and cited and any(_same_url(url, c) for c in cited)):
            reasons = reasons + [SEARCH_REASON]
        elif kind == "expert" and (today - date.fromisoformat(row["published_on"])).days > AUTO_MAX_AGE_DAYS:
            reasons = reasons + ["publicada há mais de 4 anos"]
    status = "approved" if not reasons else "needs_review"
    if status == "approved" and via == "search":
        row["reviewed_by"] = "auto"
    table = "consumer_reputation" if kind == "consumer" else "expert_reviews"
    key = ("source", "brand", "period_end") if kind == "consumer" else ("source", "brand", "model", "version", "published_on", "review_type")
    row.update(hash=_hash(row, key), via=via, status=status, review_reasons=json.dumps(reasons, ensure_ascii=False), captured_on=today.isoformat())
    cols = list(row)
    with db.session() as con:
        prev = con.execute(f"SELECT status FROM {table} WHERE hash=?", (row["hash"],)).fetchone()
        if prev and prev["status"] in ("approved", "rejected") and prev["status"] != status and via == "search":
            return {"status": prev["status"], "reasons": ["já revisado"], "unchanged": True}  # a search never overrides a person
        con.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
                    f"ON CONFLICT(hash) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in cols if c != 'hash')}", [row[c] for c in cols])
    return {"status": status, "reasons": reasons}


def ingest_csv(kind: str, text: str, today: date | None = None) -> dict:
    """Curated feed. consumer columns: see data/feed_templates/consumer_reputation.csv; expert: expert_reviews.csv."""
    out = {"approved": 0, "needs_review": 0, "invalid": 0, "errors": []}
    for n, r in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        try:
            res = upsert(kind, r, "feed", today)
        except (ValueError, TypeError) as e:
            res = {"status": "invalid", "reasons": [str(e)]}
        out[res["status"] if res["status"] in out else "needs_review"] += 1
        if res["status"] == "invalid":
            out["errors"].append(f"linha {n}: {'; '.join(res['reasons'])}")
    return out


def seed_curated(kind: str, text: str, today: date | None = None) -> dict:
    """Researched data shipped with the code (press reports of Reclame Aqui brand indicators, Quatro Rodas tests). Rows
    that are valid and whose only open points are a link to the press article instead of the source's own page, or no count
    of evaluated complaints, are approved as curated; anything a person already rejected stays rejected."""
    out = ingest_csv(kind, text, today)
    ok_reasons = {"link fora do domínio da fonte", "sem número de reclamações avaliadas (confiança não pode ser medida)"}
    table = "consumer_reputation" if kind == "consumer" else "expert_reviews"
    n = 0
    with db.session() as con:
        for r in con.execute(f"SELECT id, review_reasons FROM {table} WHERE status='needs_review' AND via='feed'").fetchall():
            if set(json.loads(r["review_reasons"] or "[]")) <= ok_reasons:
                con.execute(f"UPDATE {table} SET status='approved', reviewed_by='curadoria' WHERE id=?", (r["id"],))
                n += 1
    out["curados"] = n
    return out


def auto_approve_pending(today: date | None = None) -> dict:
    """Approves queued search results whose only open point is 'found by search' and whose link is on the source's own
    domain (the collector only keeps cited links), recent enough for experts. Everything else stays for a person."""
    init()
    today = today or date.today()
    out = {"consumer": 0, "expert": 0, "ficaram_na_fila": 0}
    with db.session() as con:
        for kind, table, url_col in (("consumer", "consumer_reputation", "source_url"), ("expert", "expert_reviews", "url")):
            for r in con.execute(f"SELECT * FROM {table} WHERE status='needs_review'").fetchall():
                reasons = json.loads(r["review_reasons"] or "[]")
                ok = reasons == [SEARCH_REASON] and r[url_col] and _url_ok(r[url_col], r["source"])
                if ok and kind == "expert":
                    ok = bool(r["published_on"]) and (today - date.fromisoformat(r["published_on"])).days <= AUTO_MAX_AGE_DAYS
                if ok:
                    con.execute(f"UPDATE {table} SET status='approved', reviewed_by='auto' WHERE id=?", (r["id"],))
                    out[kind] += 1
                else:
                    out["ficaram_na_fila"] += 1
    return out


def review(kind: str, item_id: int, approve: bool, who: str = "admin"):
    init()
    table = "consumer_reputation" if kind == "consumer" else "expert_reviews"
    with db.session() as con:
        cur = con.execute(f"UPDATE {table} SET status=?, reviewed_by=? WHERE id=?", ("approved" if approve else "rejected", who, item_id))
        return cur.rowcount == 1


def queue(status="needs_review"):
    init()
    with db.session() as con:
        return {"consumer": [dict(r) for r in con.execute("SELECT * FROM consumer_reputation WHERE status=? ORDER BY brand", (status,))],
                "expert": [dict(r) for r in con.execute("SELECT * FROM expert_reviews WHERE status=? ORDER BY brand, model", (status,))]}


def approved():
    """All approved rows, for the ranking."""
    init()
    with db.session() as con:
        cons = [dict(r) for r in con.execute("SELECT * FROM consumer_reputation WHERE status='approved'")]
        exp = [dict(r) for r in con.execute("SELECT * FROM expert_reviews WHERE status='approved'")]
    for e in exp:
        e["model_ids"] = json.loads(e["model_ids"] or "[]")
        e["pros"], e["cons"] = json.loads(e["pros"] or "[]"), json.loads(e["cons"] or "[]")
    return cons, exp
