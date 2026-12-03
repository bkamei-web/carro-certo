"""Storage and validation of spec values.

A value is kept only when it can be checked against the official document:
  numbers   the number, as written (with its unit), must appear in the document's own text
  equipment the item's row label must appear in the text (the tick for each trim is often only in the image)
Anything else is dropped, not queued: nobody has to review spec sheets by hand. Every value keeps its source link.
"""
from __future__ import annotations
import json
import re
import unicodedata
from datetime import date
from .. import db
from ..offers.store import _norm
from ..reviews.store import match_catalog
from .fields import FIELDS

SQL = """
CREATE TABLE IF NOT EXISTS spec_docs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, url TEXT, brand TEXT, model TEXT, kind TEXT, status TEXT, note TEXT,
  versions_found INTEGER, values_kept INTEGER, values_dropped INTEGER, captured_on TEXT);
CREATE TABLE IF NOT EXISTS spec_values (
  id INTEGER PRIMARY KEY AUTOINCREMENT, catalog_id TEXT NOT NULL, field TEXT NOT NULL, num_value REAL, bool_value INTEGER,
  evidence TEXT, verified TEXT, source_url TEXT, doc_id INTEGER, sheet_version TEXT, match_score REAL, model_year INTEGER,
  captured_on TEXT, UNIQUE(catalog_id, field, source_url, sheet_version));
CREATE INDEX IF NOT EXISTS ix_spec_values ON spec_values(catalog_id);
"""
UNIT_FACTORS = {"m": 1000, "cm": 10, "mm": 1, "kgfm": 9.80665, "kgf.m": 9.80665, "kgf m": 9.80665, "nm": 1, "n.m": 1, "n m": 1,
                "kw": 1.35962, "hp": 1.01387, "cv": 1, "ps": 1, "l": 1, "litros": 1, "kg": 1, "s": 1, "km/h": 1, "kwh": 1, "pol": 1, "in": 1}
FIELD_BASE_UNIT = {"length_mm": "mm", "width_mm": "mm", "height_mm": "mm", "wheelbase_mm": "mm", "ground_clearance_mm": "mm",
                   "torque_nm": "nm", "hp": "cv"}


def init():
    with db.session() as con:
        con.executescript(SQL)


def _plain(s):
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s)


def number_variants(x):
    """How a number can be written in a Brazilian spec sheet: 5457 / 5.457 / 5,457; 6.7 / 6,7 / 6,70."""
    if x is None:
        return []
    out = set()
    if float(x).is_integer():
        v = int(x)
        out |= {str(v), f"{v:,}".replace(",", "."), f"{v:,}"}
    for d in (1, 2, 3):
        s = f"{x:.{d}f}"
        out |= {s, s.replace(".", ","), s.rstrip("0").rstrip(".") if "." in s else s, s.replace(".", ",").rstrip("0").rstrip(",")}
    return [o for o in out if o and o not in ("0",)]


def found_in_text(raw_value, text):
    t = re.sub(r"\s+", " ", text or "")
    for v in number_variants(raw_value):
        if re.search(rf"(?<![\d.,]){re.escape(v)}(?![\d])", t):
            return True
    return False


def to_base_unit(field, value, unit):
    """Converts a value as written ('4,30 m', '24,5 kgfm', '120 kW') to the field's unit."""
    u = _plain(unit).replace("·", ".").replace(" ", " ").strip().rstrip(".")
    if field in FIELD_BASE_UNIT and u and u in UNIT_FACTORS:
        return value * UNIT_FACTORS[u]
    return value


def validate(field, spec, text):
    """Returns (value, verified) or None to drop. spec = {'value', 'unit', 'evidence'} from the extraction."""
    if field not in FIELDS or spec is None or spec.get("value") is None:
        return None
    label, unit, kind, lo, hi, _ = FIELDS[field]
    if kind == "bool":
        ev = _plain(spec.get("evidence"))
        if len(ev) >= 5 and ev[:60] in _plain(text):
            return bool(spec["value"]), "imagem" if spec.get("from_image") else "texto"
        return None
    raw = float(spec["value"])
    if not found_in_text(raw, text):
        return None
    value = round(to_base_unit(field, raw, spec.get("unit") or unit), 2)
    if kind == "int":
        value = round(value)
    if lo is not None and not lo <= value <= hi:
        return None
    return value, "texto"


def save_document(doc: dict, extraction: dict, text: str, today: date | None = None) -> dict:
    """Validates an extraction against the document text and stores the kept values per catalog version.
    doc = {'url', 'brand', 'model', 'kind'}; extraction = {'model_year', 'versions': [{'name', 'specs': {field: spec}}]}."""
    from .. import pricing
    init()
    today = today or date.today()
    brand, model = doc["brand"], doc["model"]
    all_ids, _ = match_catalog(brand, model)
    cat = {c["id"]: c for c in pricing.catalog()}
    kept = dropped = 0
    with db.session() as con:
        cur = con.execute("INSERT INTO spec_docs (url, brand, model, kind, status, note, versions_found, captured_on) VALUES (?,?,?,?,?,?,?,?)",
                          (doc["url"], brand, model, doc.get("kind"), "ok", doc.get("note"), len(extraction.get("versions", [])), today.isoformat()))
        doc_id = cur.lastrowid
        versions = extraction.get("versions") or []
        for v in versions:
            ids, specific = match_catalog(brand, model, v.get("name"))
            if not specific and len(versions) == 1 and len(all_ids) == 1:
                ids, specific = all_ids, 1  # one trim on both sides
            for field, spec in (v.get("specs") or {}).items():
                res = validate(field, spec, text)
                if res is None:
                    dropped += spec is not None and spec.get("value") is not None
                    continue
                value, verified = res
                # the named trim(s) get every value; body-level values (dimensions, trunk, seats) also go to the model's
                # other trims, ranked below a value read for that exact trim
                pairs = [(cid, 1.0) for cid in (ids if specific else [])]
                if FIELDS[field][5]:
                    pairs += [(cid, 0.5) for cid in all_ids if cid not in dict(pairs)]
                for cid, score in pairs:
                    if field == "trunk_l" and cat.get(cid, {}).get("body") in ("picape", "picapem"):
                        continue  # a pickup's 'porta-malas' in the catalog is the bed: use cargo_l
                    sv = v.get("name") or ""
                    con.execute("""INSERT INTO spec_values (catalog_id, field, num_value, bool_value, evidence, verified, source_url, doc_id,
                                   sheet_version, match_score, model_year, captured_on) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                                   ON CONFLICT(catalog_id, field, source_url, sheet_version) DO UPDATE SET num_value=excluded.num_value,
                                   bool_value=excluded.bool_value, evidence=excluded.evidence, verified=excluded.verified, doc_id=excluded.doc_id,
                                   match_score=excluded.match_score, model_year=excluded.model_year, captured_on=excluded.captured_on""",
                                (cid, field, None if isinstance(value, bool) else value, int(value) if isinstance(value, bool) else None,
                                 (spec.get("evidence") or "")[:200], verified, doc["url"], doc_id, sv, score,
                                 extraction.get("model_year") or 0, today.isoformat()))
                    kept += 1
        con.execute("UPDATE spec_docs SET values_kept=?, values_dropped=? WHERE id=?", (kept, dropped, doc_id))
    pricing.catalog.cache_clear()
    return {"doc_id": doc_id, "versions": len(versions), "values_kept": kept, "values_dropped": dropped}


def record_failure(doc: dict, status: str, note: str, today: date | None = None):
    init()
    with db.session() as con:
        con.execute("INSERT INTO spec_docs (url, brand, model, kind, status, note, captured_on) VALUES (?,?,?,?,?,?,?)",
                    (doc.get("url"), doc["brand"], doc["model"], doc.get("kind"), status, note, (today or date.today()).isoformat()))


def specs_for_all():
    """Best value per catalog version and field: specific trim over whole model, newest model year, newest capture."""
    init()
    with db.session() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM spec_values ORDER BY match_score DESC, model_year DESC, captured_on DESC, id DESC")]
    out = {}
    for r in rows:
        f = out.setdefault(r["catalog_id"], {})
        if r["field"] in f:
            continue
        val = bool(r["bool_value"]) if FIELDS[r["field"]][2] == "bool" else r["num_value"]
        f[r["field"]] = {"value": val, "source": r["source_url"], "verified": r["verified"], "evidence": r["evidence"],
                         "sheet_version": r["sheet_version"], "captured_on": r["captured_on"]}
    return out


def coverage():
    """Per catalog model: how many trims have a sheet, latest document status, so the admin knows what to upload."""
    from .. import pricing
    init()
    specs = specs_for_all()
    with db.session() as con:
        docs = [dict(r) for r in con.execute("SELECT * FROM spec_docs ORDER BY id DESC")]
    latest, read_ok, to_download = {}, {d["url"] for d in docs if d["status"] == "ok"}, {}
    for d in docs:
        latest.setdefault((d["brand"], d["model"]), d)
        # every official link a site refused, still unread: the admin offers each one for a browser download
        if d["status"] in ("bloqueado", "robots") and d["url"] and not d["url"].startswith("upload:") and d["url"] not in read_ok:
            lst = to_download.setdefault((d["brand"], d["model"]), [])
            if d["url"] not in lst:
                lst.append(d["url"])
    models = {}
    for c in pricing.catalog():
        m = models.setdefault((c["brand"], c["model"]), {"marca": c["brand"], "modelo": c["model"], "versoes": 0, "com_ficha": 0, "campos": 0})
        m["versoes"] += 1
        n = len(specs.get(c["id"], {}))
        m["com_ficha"] += n > 0
        m["campos"] = max(m["campos"], n)
    from .collect import brand_domains
    doms = brand_domains()
    for k, m in models.items():
        m["dominios"] = doms.get(k[0], [])
        m["baixar"] = to_download.get(k, [])
        d = latest.get(k)
        m["ultimo_documento"] = {"status": d["status"], "url": d["url"], "nota": d["note"], "em": d["captured_on"], "valores": d["values_kept"]} if d else None
    rank = {"bloqueado": 0, "robots": 0, "nao_encontrado": 1, "sem_ficha": 1, "erro": 1}
    # what needs a person first (blocked sites: upload the PDF), then not found, never searched, partial, complete
    return sorted(models.values(), key=lambda m: (m["com_ficha"] == m["versoes"] and m["versoes"] > 0,
                                                  rank.get((m["ultimo_documento"] or {}).get("status"), 2 if not m["ultimo_documento"] else 3),
                                                  m["marca"], m["modelo"]))
