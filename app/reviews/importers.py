"""Importers for open data sources. Files are downloaded by a person and uploaded (the government sites
block automated downloads from some networks, and we do not get around that).

  consumidor_gov  Consumidor.gov.br monthly open-data CSV (Senacon). Complaint rows are aggregated per automaker
                  and month into a consumer reputation, like Reclame Aqui's but from the public platform.
  latin_ncap      "Todos os resultados desde 2020" PDF from latinncap.com: adult, child, vulnerable road users and
                  safety assist percentages per model. Parsed rows wait for review (the PDF layout wraps names).
  pbev            Inmetro PBE Veicular PDF: official city/highway km/l, MJ/km and EV range per version. Matched to
                  catalog versions; strong matches are applied, the rest wait for review.
  recalls         Recall campaigns (Senacon "Recall - Campanhas de Chamamento" or a curated CSV): shown as alerts.

    python -m app.reviews.importers consumidor_gov arquivo.csv
    python -m app.reviews.importers latin_ncap LatinNCAP_todos_os_resultados_desde_2020.pdf
    python -m app.reviews.importers pbev tabela-pbev.pdf
    python -m app.reviews.importers recalls recalls.csv
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import re
from collections import defaultdict
from datetime import date
from .. import db
from ..offers.store import _norm
from . import store

SQL = """
CREATE TABLE IF NOT EXISTS safety_ratings (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source TEXT, brand TEXT, model TEXT, model_ids TEXT, airbags INTEGER,
  stars INTEGER, adult_pct REAL, child_pct REAL, vru_pct REAL, assist_pct REAL, protocol TEXT, note TEXT, source_url TEXT,
  status TEXT, review_reasons TEXT, captured_on TEXT, reviewed_by TEXT);
CREATE TABLE IF NOT EXISTS recalls (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, source TEXT, brand TEXT, model TEXT, model_ids TEXT, started_on TEXT,
  units INTEGER, defect TEXT, risk TEXT, source_url TEXT, status TEXT, review_reasons TEXT, captured_on TEXT, reviewed_by TEXT);
CREATE TABLE IF NOT EXISTS pbev_consumption (
  id INTEGER PRIMARY KEY AUTOINCREMENT, hash TEXT UNIQUE, catalog_id TEXT, pbev_brand TEXT, pbev_model TEXT, pbev_version TEXT,
  propulsion TEXT, kml_city REAL, kml_hwy REAL, kwh_100km REAL, ev_range_km REAL, match_score REAL, table_ref TEXT,
  status TEXT, review_reasons TEXT, captured_on TEXT, reviewed_by TEXT);
"""
BRAND_ALIASES = {"chery": "Caoa Chery", "chery chirey": "Caoa Chery", "caoa chery": "Caoa Chery", "gm": "Chevrolet",
                 "chevrolet": "Chevrolet", "vw": "Volkswagen", "great wall": "GWM", "ram": "Ram", "citroen": "Citroën"}
DROP_WORDS = {"novo", "nova", "nuevo", "new", "cabine", "simples", "dupla"}
# Brands that appear in sources even when the catalog does not sell them: used only to split rows and names.
KNOWN_BRANDS = {"audi", "bmw", "byd", "caoa", "chery", "chevrolet", "citroen", "fiat", "ford", "gac", "geely", "great wall", "gwm", "honda",
                "hyundai", "jac", "jaecoo", "jeep", "kia", "leapmotor", "mercedes", "mitsubishi", "nissan", "omoda", "peugeot", "ram",
                "renault", "suzuki", "toyota", "volkswagen", "volvo", "zeekr", "mini", "lexus", "porsche", "chirey"}


def _starts_with_brand(text):
    t = _norm(text)
    return any(t == b or t.startswith(b + " ") for b in KNOWN_BRANDS)


def init():
    store.init()
    with db.session() as con:
        con.executescript(SQL)


def _undouble(text):
    """PDF text where each glyph was drawn twice ('VVWW', 'AAUUDDII') back to one ('VW', 'AUDI')."""
    t = (text or "").strip()
    return t[::2] if len(t) >= 2 and len(t) % 2 == 0 and t[::2] == t[1::2] and not t.isdigit() else t


def _brand(text):
    """Catalog brand for a name as written by a source ('CHERY - CHIREY', 'GM', 'Toyota do Brasil')."""
    from .. import pricing
    t = _norm(re.sub(r"[-/]", " ", _undouble(text)))
    brands = sorted({c["brand"] for c in pricing.catalog()}, key=len, reverse=True)
    for k, v in BRAND_ALIASES.items():
        if t == k or t.startswith(k + " "):
            return v
    return next((b for b in brands if _norm(b) == t or t.startswith(_norm(b) + " ") or f" {_norm(b)} " in f" {t} "), None)


def _model_ids(brand, model_text):
    """Catalog ids for a model name that may list aliases ('JETTA / VENTO', 'NOVO KICKS', 'TIGGO 2 / TIGGO 2 PRO').
    The model name must match exactly ('Yaris' is not 'Yaris Cross'); extra words must name a version ('Dolphin Plus')."""
    from .. import pricing
    cat = [c for c in pricing.catalog() if c["brand"] == brand]
    ids = []
    for alias in re.split(r"/", model_text or ""):
        words = [w for w in _norm(re.sub(r"[-]", " ", alias)).split() if w not in DROP_WORDS]
        for c in cat:
            m = _norm(re.sub(r"[-]", " ", c["model"])).split()
            ok = words == m or (len(words) > len(m) and words[:len(m)] == m and set(words[len(m):]) <= set(_norm(c["version"]).split()))
            if words and ok and c["id"] not in ids:
                ids.append(c["id"])
    return ids


def _hash(*parts):
    return hashlib.sha1("|".join(_norm(p) for p in parts).encode()).hexdigest()[:20]


def _upsert(table, row, key):
    """Insert or refresh a row; a person's decision (approved/rejected) is never overwritten by a re-import."""
    row["hash"] = key
    cols = list(row)
    with db.session() as con:
        prev = con.execute(f"SELECT status FROM {table} WHERE hash=?", (key,)).fetchone()
        if prev and prev["status"] in ("approved", "rejected"):
            row["status"] = prev["status"]
        con.execute(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))}) "
                    f"ON CONFLICT(hash) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in cols if c not in ('hash', 'reviewed_by'))}",
                    [row[c] for c in cols])
    return row["status"]


# ---------------- Consumidor.gov.br ----------------
CGOV_COLS = {"nome_fantasia": "company", "segmento_de_mercado": "segment", "respondida": "answered",
             "avaliacao_reclamacao": "evaluation", "nota_do_consumidor": "score", "data_finalizacao": "closed_on",
             "data_abertura": "opened_on", "situacao": "status", "area": "area"}
CGOV_AUTOMAKER_SEGMENT = "fabricantes"  # 'Fabricantes - Eletroeletrônicos, Produtos de Telefonia e Informática, Automóveis...'


def _cgov_key(h):
    return re.sub(r"[^a-z0-9]+", "_", _norm(h)).strip("_")


def parse_consumidor_gov(text: str):
    """Rows of the monthly CSV ('Região;UF;...;Nome Fantasia;Segmento de Mercado;...;Respondida;Situação;
    Avaliação Reclamação;Nota do Consumidor'), separator ';'. Yields only complaints against automakers."""
    sample = text[:4000]
    sep = ";" if sample.count(";") > sample.count(",") else ","
    rd = csv.reader(io.StringIO(text), delimiter=sep)
    header = [_cgov_key(h) for h in next(rd)]
    idx = {CGOV_COLS[h]: i for i, h in enumerate(header) if h in CGOV_COLS}
    missing = {"company", "answered", "evaluation", "score"} - set(idx)
    if missing:
        raise ValueError(f"colunas não encontradas: {sorted(missing)}; cabeçalho lido: {header[:30]}")
    for r in rd:
        if len(r) < len(header):
            continue
        g = lambda k: r[idx[k]].strip() if k in idx else ""  # noqa: E731
        brand = _brand(g("company"))
        if not brand:
            continue
        seg, area = _norm(g("segment")), _norm(g("area"))
        if seg and CGOV_AUTOMAKER_SEGMENT not in seg and "veicul" not in area and "automo" not in area + seg:
            continue  # e.g. a bank or consórcio with the brand's name: not the automaker
        yield {"brand": brand, "company": g("company"), "answered": _norm(g("answered")).startswith("s"),
               "evaluation": _norm(g("evaluation")), "score": _num(g("score")),
               "date": (g("closed_on") or g("opened_on"))[:10]}


def cgov_score(answered_pct, score_1_5, solved_pct):
    """Our 0-10 index for Consumidor.gov.br, built like Reclame Aqui's but without 'would return' (the platform does
    not ask it): (answered% x 2 + consumer score on 0-10 x 10 x 3 + solved% x 3) / 80. Not an official index."""
    return (answered_pct * 2 + (score_1_5 - 1) / 4 * 10 * 10 * 3 + solved_pct * 3) / 80


def _date_iso(s):
    s = s.strip()
    if re.match(r"\d{2}/\d{2}/\d{4}", s):
        d, m, y = s[:10].split("/")
        return f"{y}-{m}-{d}"
    return s[:10] if re.match(r"\d{4}-\d{2}-\d{2}", s) else None


def import_consumidor_gov(text: str, source_url="https://www.consumidor.gov.br/pages/dadosabertos/externo/", today=None):
    """Aggregates per brand over the file's period (usually one month) and stores one consumer_reputation row each."""
    agg = defaultdict(lambda: {"n": 0, "answered": 0, "evaluated": 0, "solved": 0, "scores": [], "dates": [], "companies": set()})
    for r in parse_consumidor_gov(text):
        a = agg[r["brand"]]
        a["n"] += 1
        a["answered"] += r["answered"]
        if r["evaluation"] in ("resolvida", "nao resolvida"):
            a["evaluated"] += 1
            a["solved"] += r["evaluation"] == "resolvida"
        if r["score"]:
            a["scores"].append(r["score"])
        if (d := _date_iso(r["date"])):
            a["dates"].append(d)
        a["companies"].add(r["company"])
    out = {}
    for brand, a in agg.items():
        if not a["evaluated"] or not a["scores"] or not a["dates"]:
            out[brand] = {"status": "skipped", "reasons": ["sem reclamações avaliadas com nota e data"]}
            continue
        ans, solv, ms = 100 * a["answered"] / a["n"], 100 * a["solved"] / a["evaluated"], sum(a["scores"]) / len(a["scores"])
        out[brand] = store.upsert("consumer", {
            "source": "consumidor_gov", "brand": brand, "company": ", ".join(sorted(a["companies"]))[:200],
            "period_start": min(a["dates"]), "period_end": max(a["dates"]), "ra_score": round(cgov_score(ans, ms, solv), 2),
            "consumer_score": round((ms - 1) / 4 * 10, 2), "answered_pct": round(ans, 1), "solved_pct": round(solv, 1),
            "would_return_pct": None, "complaints": a["n"], "evaluated": a["evaluated"], "source_url": source_url}, "feed", today)
    return out


# ---------------- Latin NCAP ----------------
NCAP_LINE = re.compile(r"^(?P<name>.*?)\s*(?P<airbags>\d{1,2})\s+(?P<a>\d{1,3})%\s+(?P<c>\d{1,3})%\s+(?P<v>\d{1,3})%\s+(?P<s>\d{1,3})%?\s*$")


NOTE_LINE = re.compile(r"^(desde|até|e data|\(|v[aá]lido|n[uú]mero|\+|vin\b|\d{1,2} de [a-zç]+ (de )?\d{4})", re.I)


def parse_latin_ncap_text(text: str):
    """Rows from the 'todos os resultados desde 2020' PDF text. A model name can sit on the result line, on the line
    above, or wrap below it ('CABINE DUPLA', 'NOVA AMAROK'); 'desde VIN ...' lines are kept as a note.
    Every row is reviewed by a person."""
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    rows, pending = [], []
    for line in lines:
        if line.startswith(("TODOS OS", "DESDE 20", "MARCA MODELO")):
            continue
        m = NCAP_LINE.match(line)
        if not m:
            clean = line.replace("*", "").strip()
            if rows and NOTE_LINE.match(line):
                rows[-1]["note"] = (rows[-1]["note"] + " " + line).strip()
            elif rows and not rows[-1]["name_done"] and re.fullmatch(r"[A-Z0-9 /\-]+", clean) and not _starts_with_brand(clean):
                rows[-1]["name"] = (rows[-1]["name"] + " " + clean).strip()  # wrapped name
                rows[-1]["name_done"] = not clean.endswith("/")
                rows[-1]["sponsored"] |= "*" in line
            else:
                pending.append(line)
            continue
        own = m["name"].replace("*", "").strip()
        sponsored = "*" in m["name"] or any("*" in p for p in pending[-1:])
        from_above = not own or not _starts_with_brand(own)
        above = [p.replace("*", "").strip() for p in pending]
        start = max((i for i, p in enumerate(above) if _starts_with_brand(p)), default=max(0, len(above) - 2))
        name = ((" ".join(above[start:]) + " " + own) if from_above else own).strip()
        pending = []
        rows.append({"name": re.sub(r"\s+", " ", name), "airbags": int(m["airbags"]), "adult_pct": float(m["a"]), "child_pct": float(m["c"]),
                     "vru_pct": float(m["v"]), "assist_pct": float(m["s"]), "note": "", "sponsored": sponsored,
                     # a name taken from the line above may continue below; one ending in '/' always does
                     "name_done": not from_above and not name.endswith("/") and len(name.split()) > 1})
    for r in rows:
        r.pop("name_done")
        if r.pop("sponsored"):
            r["note"] = ("patrocinado pela montadora " + r["note"]).strip()
    return rows


def import_latin_ncap(rows, source_url="https://www.latinncap.com/data/descargas/LatinNCAP_todos_os_resultados_desde_2020.pdf", today=None):
    init()
    today = today or date.today()
    out = {"needs_review": 0, "unmatched": [], "conflicts": []}
    seen = defaultdict(list)
    for r in rows:
        b = _brand(r["name"])
        if b:
            for cid in _model_ids(b, re.sub(r"^\s*" + re.escape(r["name"].split()[0]) + r"(\s*-\s*\S+)?\s*", "", r["name"])):
                seen[cid].append(r["name"])
    for r in rows:
        brand = _brand(r["name"])
        model = re.sub(r"^\s*" + re.escape(r["name"].split()[0]) + r"(\s*-\s*\S+)?\s*", "", r["name"]) if brand else r["name"]
        ids = _model_ids(brand, model) if brand else []
        if not ids:
            out["unmatched"].append(r["name"])
            continue
        reasons = ["lido do PDF: confira o modelo e os números no PDF"]
        if any(len(seen[c]) > 1 for c in ids):
            reasons.append("o mesmo modelo tem mais de um resultado (geração antiga ou outra data de produção): aprove só o que vale para "
                           "os carros vendidos hoje e rejeite os outros")
            out["conflicts"].append(r["name"])
        if any(not 0 <= r[k] <= 100 for k in ("adult_pct", "child_pct", "vru_pct", "assist_pct")):
            continue
        _upsert("safety_ratings", {"source": "latin_ncap", "brand": brand, "model": model.title(), "model_ids": json.dumps(ids),
                                   "airbags": r["airbags"], "stars": r.get("stars"), "adult_pct": r["adult_pct"], "child_pct": r["child_pct"],
                                   "vru_pct": r["vru_pct"], "assist_pct": r["assist_pct"], "protocol": "2020+", "note": r["note"],
                                   "source_url": source_url, "status": r.get("status", "needs_review"),
                                   "review_reasons": json.dumps(reasons, ensure_ascii=False), "captured_on": today.isoformat(), "reviewed_by": None},
                _hash("latin_ncap", r["name"], r["adult_pct"], r["child_pct"], r["vru_pct"], r["assist_pct"]))
        out["needs_review"] += 1
    res = resolve_latest()
    out["aprovados_automaticamente"], out["needs_review"] = res["seguranca_aprovados"], 0
    return out


def ncap_score(r):
    """0-100. Euro NCAP-style weights (adult 40, child 20, vulnerable users 20, safety assist 20)."""
    return .4 * r["adult_pct"] + .2 * r["child_pct"] + .2 * r["vru_pct"] + .2 * r["assist_pct"]


# ---------------- Inmetro PBEV ----------------
def _num(s):
    s = (s or "").strip()
    return float(s.replace(",", ".")) if re.fullmatch(r"\d+(,\d+)?", s) else None


def parse_pbev_tables(tables):
    """Rows from pdfplumber tables of the PBEV PDF. Each cell holds several rows separated by newlines.
    Columns: 0 categoria, 1 marca, 2 modelo, 3 versão, 4 motor, 5 propulsão, ..., 18-20 etanol cidade/estrada/combinado,
    21-23 gasolina ou diesel cidade/estrada/combinado, 28 MJ/km, 29 autonomia elétrica (km)."""
    for t in tables:
        for row in t:
            if not row or len(row) < 30 or not row[1] or "Marca" in (row[1] or ""):
                continue
            cells = [(c or "").split("\n") for c in row]
            n = len(cells[1])
            for k in range(n):
                g = lambda j: cells[j][k] if j < len(cells) and k < len(cells[j]) else ""  # noqa: E731
                if not g(1).strip() or not g(2).strip():
                    continue
                mj = _num(g(28))
                clean = lambda t: " ".join(_undouble(w) for w in t.split())  # noqa: E731  'TT CCRROOSSSS' -> 'T CROSS'
                yield {"brand": clean(g(1)), "model": clean(g(2)), "version": clean(g(3)), "engine": g(4).strip(), "propulsion": g(5).strip(),
                       "gas_city": _num(g(21)), "gas_hwy": _num(g(22)), "mj_km": mj, "ev_range": _num(g(29))}


def _tokens(s):
    return set(re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", _norm(s)))


def match_pbev(row):
    """Every catalog version of the same brand and model, with how close its version name is to the PBEV row
    (0-1, shared words of version and engine). resolve_latest() then keeps one row per catalog version."""
    from .. import pricing
    brand = _brand(row["brand"])
    if not brand:
        return []
    ids, _ = store.match_catalog(brand, row["model"])
    cat = {c["id"]: c for c in pricing.catalog()}
    pb = _tokens(f"{row['version']} {row['engine'].replace('-', ' ')}")
    out = []
    for i in ids:
        cv = _tokens(cat[i]["version"])
        out.append((i, round(len(cv & pb) / len(cv | pb), 2) if cv and pb else 0.0))
    return out


def import_pbev(rows, table_ref, today=None, auto_min=0.5):
    init()
    today = today or date.today()
    from .. import pricing
    out = {"approved": 0, "needs_review": 0, "unmatched": 0}
    for r in rows:
        cands = match_pbev(r)
        if not cands:
            out["unmatched"] += 1
            continue
        ev = r["propulsion"].lower().startswith("el")
        kwh = round(r["mj_km"] / 3.6 * 100, 1) if (ev and r["mj_km"]) else None
        if not ev and not (r["gas_city"] and r["gas_hwy"]):
            continue
        for cid, score in cands:
            _upsert("pbev_consumption", {"catalog_id": cid, "pbev_brand": r["brand"], "pbev_model": r["model"], "pbev_version": f"{r['version']} {r['engine']}",
                                         "propulsion": r["propulsion"], "kml_city": None if ev else r["gas_city"], "kml_hwy": None if ev else r["gas_hwy"],
                                         "kwh_100km": kwh, "ev_range_km": r["ev_range"] if ev else None, "match_score": score, "table_ref": table_ref,
                                         "status": "needs_review", "review_reasons": "[]", "captured_on": today.isoformat(), "reviewed_by": None},
                    _hash(table_ref, cid, r["brand"], r["model"], r["version"], r["engine"]))
    res = resolve_latest()
    out.update(approved=res["consumo_aprovados"], rejected=res["consumo_rejeitados"], needs_review=0)
    pricing.catalog.cache_clear()
    return out


# ---------------- automatic resolution: keep only the most recent result per car ----------------
AUTO = "auto: mais recente"
PROPULSION_OK = {"ice": {"combustao"}, "diesel": {"combustao"}, "mhev": {"combustao", "hibrido"}, "hev": {"hibrido"},
                 "phev": {"plug in", "hibrido"}, "ev": {"eletrico"}}


def model_year(text):
    """2-digit model year from 'SPORT T270 (MY27)', 'GTS (MY 2026)'; 0 when the table gives none."""
    m = re.search(r"\bMY\s?(\d{2,4})\b", text or "", re.I)
    return int(m.group(1)[-2:]) if m else 0


ENGINE_CODES = [(r"\b(?:170|200)\s?tsi\b", "1.0"), (r"\b250\s?tsi\b", "1.4"), (r"\bt\s?200\b", "1.0"), (r"\bt\s?270\b", "1.3"),
                (r"\bturbo\s?200\b", "1.0"), (r"\btd\s?450\b", "2.2")]


def _displacement(text):
    """Engine size from '1.0', '2.0-16V' or a maker's code ('170 TSI' = 1.0, '250 TSI' = 1.4, 'T270' = 1.3)."""
    t = (text or "").replace(",", ".")
    m = re.search(r"\b(\d\.\d)", t)
    if m:
        return m.group(1)
    return next((d for pat, d in ENGINE_CODES if re.search(pat, t, re.I)), None)


def pbev_compatible(car, row):
    """Same kind of powertrain, and the same engine size when both sides state one."""
    prop = _norm(row["propulsion"]).replace("-", " ")
    if not any(p in prop for p in PROPULSION_OK.get(car["fuel"], {prop})):
        return False
    a, b = _displacement(car["version"]), _displacement(row["pbev_version"])
    return car["fuel"] == "ev" or not (a and b) or a == b


TURBO_CAT = re.compile(r"turbo|\btsi\b|\bt\d{3}\b|tgdi|tce|\d\.\dt\b", re.I)
TURBO_PBEV = re.compile(r"\d\.\dT\b|\dV\s*T\b|turbo|\btsi\b|\bt\d{3}\b|tgdi|tce", re.I)


def turbo_matches(car, row):
    return bool(TURBO_CAT.search(car["version"])) == bool(TURBO_PBEV.search(row["pbev_version"]))


def _ncap_recency(r):
    """Higher = more recent result for the model: 'desde <data/VIN>' is the current production, 'até' an older one,
    'NOVO/NOVA' a newer generation; for pickups the crew cab (as sold in the catalog) wins over the single cab."""
    note, name = _norm(r.get("note")), _norm(r.get("model"))
    return (2 if "desde" in note else 0) - (2 if re.search(r"\bate\b", note) else 0) + (1 if re.search(r"\bnov[oa]\b", name) else 0) \
        + (0.5 if "dupla" in name else 0) - (0.5 if "simples" in name else 0)


def resolve_latest():
    """Decides the review queues by rule so nobody has to approve rows one by one:
    - Latin NCAP: per model, the most recent result is approved and older ones rejected ('desde' over 'até', 'Novo X'
      over 'X'); a model with a single result is approved.
    - Inmetro PBEV: per catalog version, rows with another powertrain or engine size are rejected; among the rest the
      same turbo/non-turbo engine wins, then the highest model year (MY27 > MY26 > none), then the closest version
      name; the winner is applied and the others rejected. Very weak name matches (below 0.1) are rejected.
    Rows a person rejected stay rejected. Returns counts."""
    from .. import pricing
    init()
    cat = {c["id"]: c for c in pricing.catalog()}
    out = {"seguranca_aprovados": 0, "seguranca_rejeitados": 0, "consumo_aprovados": 0, "consumo_rejeitados": 0}
    with db.session() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM safety_ratings WHERE NOT (status='rejected' AND reviewed_by IS NOT NULL AND reviewed_by != ?)", (AUTO,))]
        by_car = defaultdict(list)
        for r in rows:
            for cid in json.loads(r["model_ids"] or "[]"):
                by_car[cid].append(r)
        losers = set()
        for cid, rs in by_car.items():
            if len(rs) > 1:
                best = max(rs, key=lambda r: (_ncap_recency(r), r["id"]))
                losers |= {r["id"] for r in rs if r["id"] != best["id"]}
        for r in rows:
            st = "rejected" if r["id"] in losers else "approved"
            if r["status"] != st:
                con.execute("UPDATE safety_ratings SET status=?, reviewed_by=? WHERE id=?", (st, AUTO, r["id"]))
            out["seguranca_aprovados" if st == "approved" else "seguranca_rejeitados"] += 1

        rows = [dict(r) for r in con.execute("SELECT * FROM pbev_consumption WHERE NOT (status='rejected' AND reviewed_by IS NOT NULL AND reviewed_by != ?)", (AUTO,))]
        groups = defaultdict(list)
        for r in rows:
            groups[r["catalog_id"]].append(r)
        for cid, rs in groups.items():
            car = cat.get(cid)
            # consumption follows the engine, not the trim: a different trim name is fine when powertrain and engine size match
            ok = [r for r in rs if car and pbev_compatible(car, r)
                  and ((r["match_score"] or 0) >= 0.1 or (_displacement(car["version"]) and _displacement(car["version"]) == _displacement(r["pbev_version"])))]
            # A catalog version that says 'Turbo' must get a turbo row; one that doesn't say gets the closest name, with
            # an aspirated engine preferred only to break ties.
            says_turbo = bool(TURBO_CAT.search(car["version"])) if car else False
            best = max(ok, key=lambda r: (turbo_matches(car, r) if says_turbo else True, model_year(r["pbev_version"]), r["match_score"] or 0,
                                          turbo_matches(car, r), r["captured_on"] or "")) if ok else None
            for r in rs:
                st = "approved" if best and r["id"] == best["id"] else "rejected"
                if r["status"] != st:
                    con.execute("UPDATE pbev_consumption SET status=?, reviewed_by=? WHERE id=?", (st, AUTO, r["id"]))
                out["consumo_aprovados" if st == "approved" else "consumo_rejeitados"] += 1
    pricing.catalog.cache_clear()
    return out


def pbev_overrides():
    """Approved official consumption per catalog id (best match wins when several PBEV rows point to one version)."""
    init()
    with db.session() as con:
        rows = con.execute("SELECT * FROM pbev_consumption WHERE status='approved' ORDER BY match_score DESC, captured_on DESC").fetchall()
    out = {}
    for r in rows:
        out.setdefault(r["catalog_id"], dict(r))
    return out


# ---------------- recalls ----------------
RECALL_COLS = {"brand": ("marca", "fornecedor", "nome_fantasia", "fabricante", "brand"), "model": ("modelo", "produto", "model"),
               "started_on": ("data_inicio", "data_de_inicio", "inicio", "data", "data_publicacao", "started_on"),
               "units": ("quantidade", "qtd", "quantidade_afetada", "unidades", "units"), "defect": ("defeito", "descricao_defeito", "descricao", "defect"),
               "risk": ("risco", "riscos", "risk"), "source_url": ("link", "url", "source_url")}


def import_recalls(text: str, today=None):
    """Recall campaigns from the Senacon open dataset or a curated CSV. Column names are matched loosely
    (see RECALL_COLS); a campaign that names a model applies to it, otherwise to the whole brand."""
    init()
    today = today or date.today()
    sample = text[:4000]
    rd = csv.reader(io.StringIO(text), delimiter=";" if sample.count(";") > sample.count(",") else ",")
    header = [_cgov_key(h) for h in next(rd)]
    idx = {k: next((header.index(a) for a in al if a in header), None) for k, al in RECALL_COLS.items()}
    if idx["brand"] is None or idx["started_on"] is None:
        raise ValueError(f"preciso de colunas de marca e data; cabeçalho lido: {header[:30]}")
    out = {"approved": 0, "skipped": 0}
    for r in rd:
        g = lambda k: r[idx[k]].strip() if idx[k] is not None and idx[k] < len(r) else ""  # noqa: E731
        brand, started = _brand(g("brand")), _date_iso(g("started_on"))
        if not brand or not started or started > today.isoformat():
            out["skipped"] += 1
            continue
        ids = _model_ids(brand, g("model")) if g("model") else []
        units = re.sub(r"\D", "", g("units"))
        _upsert("recalls", {"source": "recall", "brand": brand, "model": g("model") or None, "model_ids": json.dumps(ids), "started_on": started,
                            "units": int(units) if units else None, "defect": g("defect")[:500] or None, "risk": g("risk")[:500] or None,
                            "source_url": g("source_url") or None, "status": "approved", "review_reasons": "[]", "captured_on": today.isoformat(),
                            "reviewed_by": None}, _hash(brand, g("model"), started, g("defect")[:80]))
        out["approved"] += 1
    return out


def recalls_index(months=36, today=None):
    """Approved recalls of the last `months` per catalog id, newest first (one query for the whole catalog)."""
    init()
    today = today or date.today()
    since = date(today.year - months // 12, today.month, 1).isoformat()
    with db.session() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM recalls WHERE status='approved' AND started_on>=? ORDER BY started_on DESC", (since,))]
    out = {}
    for r in rows:
        for cid in json.loads(r["model_ids"] or "[]"):
            out.setdefault(cid, []).append(r)
    return out


def recalls_for(car, months=36, today=None):
    return recalls_index(months, today).get(car["id"], [])


def safety_for_all():
    """Approved Latin NCAP result per catalog id. With two approved results for one model, the lower one is used."""
    init()
    with db.session() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM safety_ratings WHERE status='approved'")]
    out = {}
    for r in rows:
        r["score"] = round(ncap_score(r), 1)
        for cid in json.loads(r["model_ids"] or "[]"):
            if cid not in out or r["score"] < out[cid]["score"]:
                out[cid] = r
    return out


def review(kind: str, item_id: int, approve: bool, who="admin"):
    init()
    from .. import pricing
    table = {"safety": "safety_ratings", "recall": "recalls", "pbev": "pbev_consumption"}[kind]
    with db.session() as con:
        ok = con.execute(f"UPDATE {table} SET status=?, reviewed_by=? WHERE id=?", ("approved" if approve else "rejected", who, item_id)).rowcount == 1
    pricing.catalog.cache_clear()
    return ok


def queue(status="needs_review"):
    init()
    with db.session() as con:
        return {k: [dict(r) for r in con.execute(f"SELECT * FROM {t} WHERE status=?", (status,))]
                for k, t in (("safety", "safety_ratings"), ("recall", "recalls"), ("pbev", "pbev_consumption"))}


def read_pdf(path_or_bytes):
    import pdfplumber
    src = io.BytesIO(path_or_bytes) if isinstance(path_or_bytes, (bytes, bytearray)) else path_or_bytes
    with pdfplumber.open(src) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages), [t for p in pdf.pages for t in p.extract_tables()]


def _read_text(path):
    raw = open(path, "rb").read()
    for enc in ("utf-8-sig", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue


def main(argv=None):
    from .. import pricing
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kind", choices=["consumidor_gov", "latin_ncap", "pbev", "recalls"])
    ap.add_argument("file")
    a = ap.parse_args(argv)
    db.init_db()
    pricing.catalog.cache_clear()
    if a.kind == "consumidor_gov":
        res = import_consumidor_gov(_read_text(a.file))
    elif a.kind == "recalls":
        res = import_recalls(_read_text(a.file))
    else:
        text, tables = read_pdf(a.file)
        res = import_latin_ncap(parse_latin_ncap_text(text)) if a.kind == "latin_ncap" else import_pbev(parse_pbev_tables(tables), a.file.rsplit("/", 1)[-1])
    print(json.dumps(res, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
