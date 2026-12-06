"""Collect real subscription (carro por assinatura) prices from public home pages.

Usage:  python -m scripts.collect_subscriptions                          # both programs
        python -m scripts.collect_subscriptions --program unidas_livre  # one program
        python -m scripts.collect_subscriptions --out data/x.csv        # other output
        python -m scripts.collect_subscriptions --debug-dir /tmp/dbg    # also save fetched HTML

Sources (public, no login, no signup):
- Unidas Livre (https://livre.com.br/): the home lists one "a partir de" monthly
  price per model, with no version, term or km allowance stated. One row per model.
- VW Sign&Drive (https://vwsignanddrive.com.br/): the home embeds the price grid
  in its HTML as integer cents (e.g. 254900 = R$ 2.549). One row per version,
  mensalidade = minimum across terms/franchises, maximum recorded in nota.

Only prices actually shown on the pages are written. Nothing is invented: a term
or km allowance the page does not state stays blank, and a model the page does
not show gets no row. Output is the import CSV for POST /api/admin/subscriptions/import
(see docs/subscription-prices.md). Default output is data/subscription_prices_new.csv:
the seed file data/subscription_prices.csv is never overwritten by this script.
"""
from __future__ import annotations

import argparse
import csv
import html as html_lib
import json
import re
import sys
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
FRESH_DAYS = 21  # same window as app.subscribe.FRESH_DAYS

UNIDAS_URL = "https://livre.com.br/"
VW_URL = "https://vwsignanddrive.com.br/"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept-Language": "pt-BR,pt;q=0.9",
    "Accept": "text/html,application/xhtml+xml",
}

CSV_COLUMNS = ["programa", "marca", "modelo", "versao", "mensalidade", "prazo_meses", "km_mes", "km_excedente",
               "uf", "inclui", "fonte_url", "data", "nota", "valido_ate"]

# Trim words stripped from the end of a fallback (non-catalog) model name.
TRIM_WORDS = {"comfort", "limited", "ultimate", "techno", "highline", "comfortline", "high", "robust", "mpi",
              "tsi", "turbo", "auto", "aut", "at", "mt", "cvt", "gl", "dm-i", "dm", "dmi", "i", "rt", "flex", "plus"}
ENGINE_RE = re.compile(r"^\d[.,]\d")          # 1.0, 1.5, 2.0 ...
YEAR_RE = re.compile(r"^20\d\d$")             # 2026, 2027
PRICE_RE = re.compile(r"a partir de:\s*R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2})\s*/mês", re.I)


def load_catalog_models(csv_path: Path | None = None) -> list[tuple[str, str]]:
    """(brand, model) pairs from data/catalog_new.csv, longest model first per brand."""
    p = csv_path or DATA_DIR / "catalog_new.csv"
    models = []
    try:
        with open(p, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("brand") and r.get("model"):
                    models.append((r["brand"].strip(), r["model"].strip()))
    except OSError:
        return []
    seen = sorted(set(models), key=lambda bm: -len(bm[1]))
    return seen


def _norm(s: str) -> str:
    import unicodedata
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()).strip()


class _TextExtractor(HTMLParser):
    """Visible text in document order; img alt text counts as text (card titles live there)."""

    def __init__(self):
        super().__init__()
        self.chunks: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            alt = dict(attrs).get("alt")
            if alt:
                self.chunks.append(alt)

    def handle_data(self, data):
        if data.strip():
            self.chunks.append(data)

    def text(self) -> str:
        return re.sub(r"\s+", " ", html_lib.unescape(" ".join(self.chunks))).strip()


def parse_brl(text: str) -> float:
    return float(text.replace(".", "").replace(",", "."))


def parse_unidas(html: str, models: list[tuple[str, str]] | None = None) -> list[dict]:
    """One row per model from the Unidas Livre home: 'a partir de' price, no version.

    The page shows one card per version (e.g. 'Onix 1.0' and 'Onix Turbo'), so the
    same model can appear several times: keep the lowest price, which is the
    model's 'a partir de'. A model with no catalog entry (e.g. Hyundai i20) is
    still emitted with the model name read off the card; the import endpoint
    reports it as 'não está no catálogo' instead of silently dropping the price.
    """
    if models is None:
        models = load_catalog_models()
    text = _TextExtractor()
    text.feed(html)
    flat = text.text()
    brands = sorted({b for b, _ in models}, key=len, reverse=True)
    by_brand = {}
    for b, m in models:
        by_brand.setdefault(_norm(b), []).append(m)
    norm_brands = {_norm(b): b for b in brands}
    rows: dict[tuple[str, str], dict] = {}
    skipped: list[str] = []
    parse_unidas.skipped = skipped  # type: ignore[attr-defined]
    for m in PRICE_RE.finditer(flat):
        price = parse_brl(m.group(1))
        window = flat[max(0, m.start() - 600):m.start()]
        wnorm = _norm(window)
        # last brand mentioned before the price, as a whole word ('Ram' must
        # not match inside 'Rampage')
        brand_at = -1
        brand = None
        for nb, canon in norm_brands.items():
            for bm in re.finditer(r"(?<!\w)" + re.escape(nb) + r"(?!\w)", wnorm):
                if bm.start() > brand_at:
                    brand_at, brand = bm.start(), canon
        if brand is None:
            skipped.append(f"R$ {price:.2f} sem marca antes do preço")
            continue
        after = wnorm[brand_at + len(_norm(brand)):]
        # longest catalog model of this brand present after the brand name
        model = None
        for cand in sorted(by_brand[_norm(brand)], key=len, reverse=True):
            if _norm(cand) in after:
                model = cand
                break
        if model is None:
            # model not in the catalog: words after the brand up to the first
            # engine size / year, trailing trim words stripped
            tokens = re.split(r"[\s/()\-]+", after.strip())
            keep = []
            for t in tokens:
                if ENGINE_RE.match(t) or YEAR_RE.match(t) or t in ("completo", "cores"):
                    break
                keep.append(t)
            while keep and keep[-1] in TRIM_WORDS:
                keep.pop()
            model = " ".join(keep).title() if keep else None
            if model is None:
                skipped.append(f"{brand} R$ {price:.2f} sem modelo legível")
                continue
        key = (brand, model)
        if key not in rows or price < rows[key]["_price"]:
            rows[key] = {"programa": "unidas_livre", "marca": brand, "modelo": model, "versao": "",
                         "mensalidade": price, "_price": price, "prazo_meses": "", "km_mes": "",
                         "km_excedente": "", "uf": "BR",
                         "inclui": "IPVA, licenciamento, emplacamento, manutenção preventiva, proteção, assistência 24h, carro provisório (texto do site)",
                         "fonte_url": UNIDAS_URL,
                         "nota": "preço 'a partir de' do modelo, sem versão; site avisa que os valores são estimados e podem mudar com tributos"}
    out = []
    for (brand, model), r in sorted(rows.items()):
        r = dict(r)
        r["mensalidade"] = f"{r.pop('_price'):.2f}"
        out.append(r)
    return out


def _decode_flight(html: str) -> list[str]:
    """Decoded Next.js RSC flight payloads (self.__next_f.push([1, "..."]))."""
    chunks = []
    for m in re.finditer(r'self\.__next_f\.push\(\[1,"((?:\\.|[^"\\])*)"\]\)', html):
        try:
            chunks.append(json.loads('"' + m.group(1) + '"'))
        except ValueError:
            continue
    return chunks


def _balanced_json(text: str, start: int):
    """JSON value starting at index start (a '{' or '['), string-aware; None if broken."""
    depth = 0
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(text[start:i + 1])
                except ValueError:
                    return None
    return None


def _vw_version_dicts(html: str) -> list[dict]:
    """Version objects (name, min/max cents, optional bestOffer) from the flight data.

    The home ships two copies: the models list (min/max only) and the highlights
    (min/max plus bestOffer with term, km and colour, plus the available
    terms/franchises). Both start with {"vehicleId": ...}.
    """
    out = []
    for text in _decode_flight(html):
        for m in re.finditer(r'\{"vehicleId":', text):
            obj = _balanced_json(text, m.start())
            if isinstance(obj, dict) and obj.get("name") and isinstance(obj.get("minMonthlyInstallment"), int):
                out.append(obj)
    return out


def _vw_version_dicts_fallback(html: str) -> list[dict]:
    """Same, from the raw escaped RSC payload, when flight decoding finds nothing."""
    out = []
    pat = re.compile(r'\\"name\\":\\"([^"\\]+)\\",\\"slug\\":\\"[^"\\]*\\",\\"version\\":\\"[^"\\]*\\".{0,2000}?'
                     r'\\"minMonthlyInstallment\\":(\d+),\\"maxMonthlyInstallment\\":(\d+)', re.S)
    bo_pat = re.compile(r'\\"bestOffer\\":\{\\"offerId\\":\\"[^"\\]*\\",\\"deadline\\":(\d+),\\"deadlineInfo\\":\\"[^"\\]*\\",'
                        r'\\"fastDelivery\\":(?:true|false),\\"monthlyKm\\":(\d+),\\"colorCode\\":\\"[^"\\]*\\",'
                        r'\\"colorName\\":\\"([^"\\]*)\\",\\"monthlyInstallment\\":(\d+)')
    for m in pat.finditer(html):
        d: dict = {"name": m.group(1), "minMonthlyInstallment": int(m.group(2)),
                   "maxMonthlyInstallment": int(m.group(3))}
        span = html[m.start():m.start() + 8000]
        bo = bo_pat.search(span)
        if bo:
            d["bestOffer"] = {"deadline": int(bo.group(1)), "monthlyKm": int(bo.group(2)),
                              "colorName": bo.group(3), "monthlyInstallment": int(bo.group(4))}
        dl = re.search(r'\\"availableDeadlines\\":\[([\d,]+)\]', span)
        km = re.search(r'\\"availableMonthlyKms\\":\[([\d,]+)\]', span)
        if dl:
            d["availableDeadlines"] = [int(x) for x in dl.group(1).split(",")]
        if km:
            d["availableMonthlyKms"] = [int(x) for x in km.group(1).split(",")]
        out.append(d)
    return out


def parse_vw(html: str, models: list[tuple[str, str]] | None = None) -> list[dict]:
    """One row per version from the VW Sign&Drive home.

    The page embeds its offer grid in the HTML as integer cents (min/max monthly
    installment per version). A price is kept only when it sits in a version
    object that names the version, so stray numbers (list prices, banners)
    never become a monthly fee. mensalidade is the minimum; the maximum is
    recorded in nota, as in the 2026-12-04 rows. Term/km of the cheapest offer
    come from the version's bestOffer when the page shows one; otherwise they
    stay blank. A version the home no longer lists (e.g. Tera on 2026-12-06)
    gets no row.
    """
    if models is None:
        models = [bm for bm in load_catalog_models() if _norm(bm[0]) == "volkswagen"]
    vw_models = sorted((m for _, m in models), key=len, reverse=True)
    dicts = _vw_version_dicts(html) or _vw_version_dicts_fallback(html)
    by_name: dict[str, dict] = {}
    for d in dicts:
        cur = by_name.get(d["name"])
        if cur is None:
            by_name[d["name"]] = d
            continue
        # same version twice (models list + highlights): keep the first min/max,
        # fill in the best-offer details from whichever copy carries them
        for k in ("bestOffer", "availableDeadlines", "availableMonthlyKms"):
            if d.get(k) and not cur.get(k):
                cur[k] = d[k]
    rows = []
    for name, d in sorted(by_name.items()):
        model = next((m for m in vw_models if _norm(name).startswith(_norm(m))), None)
        if model is None:
            continue
        ver = name[len(model):].strip()
        if not ver or not re.search(r"\d", ver):
            continue
        lo = d["minMonthlyInstallment"] // 100
        hi = d["maxMonthlyInstallment"] // 100
        bo = d.get("bestOffer") or {}
        nota = f"mensalidade = mínimo do site (máx {hi})"
        if d.get("availableDeadlines") and d.get("availableMonthlyKms"):
            nota += (f" entre prazos {'/'.join(map(str, d['availableDeadlines']))} meses e franquias "
                     f"{'/'.join(map(str, d['availableMonthlyKms']))} km/mês")
        nota += "; valores lidos do HTML público da home (centavos/100)."
        if bo.get("deadline") and bo.get("monthlyKm"):
            nota += f" melhor oferta da home: {bo['deadline']} meses/{bo['monthlyKm']} km/{bo.get('colorName')}"
        rows.append({"programa": "vw_signdrive", "marca": "Volkswagen", "modelo": model, "versao": ver,
                     "mensalidade": str(lo), "prazo_meses": str(bo["deadline"]) if bo.get("deadline") else "",
                     "km_mes": str(bo["monthlyKm"]) if bo.get("monthlyKm") else "",
                     "km_excedente": "", "uf": "BR",
                     "inclui": "seguro, IPVA e manutenção (texto do site)",
                     "fonte_url": VW_URL, "nota": nota})
    return rows


PROGRAMS = {
    "unidas_livre": {"url": UNIDAS_URL, "parse": parse_unidas},
    "vw_signdrive": {"url": VW_URL, "parse": parse_vw},
}


def _client() -> httpx.Client:
    # httpx reads NO_PROXY from the environment by default, and bracketed IPv6
    # entries there (e.g. [::1]) break its URL parsing on some versions, so the
    # proxy is passed explicitly instead of via trust_env. TLS stays verified:
    # SSL_CERT_FILE points at the egress CA bundle when this sandbox's proxy
    # terminates TLS; elsewhere it is unset and the default bundle is used.
    import os
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    verify = os.environ.get("SSL_CERT_FILE") or True
    return httpx.Client(headers=HEADERS, follow_redirects=True, timeout=30.0,
                        proxy=proxy, trust_env=False, verify=verify)


def fetch(url: str, client: httpx.Client | None = None) -> str:
    own = client is None
    client = client or _client()
    try:
        r = client.get(url)
        r.raise_for_status()
        return r.text
    finally:
        if own:
            client.close()


def rows_to_csv(rows: list[dict], path: Path, today: date | None = None) -> int:
    today = today or date.today()
    valido_ate = (today + timedelta(days=FRESH_DAYS)).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CSV_COLUMNS, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            row = {c: r.get(c, "") for c in CSV_COLUMNS}
            row["data"] = today.isoformat()
            row["valido_ate"] = valido_ate
            w.writerow(row)
    return len(rows)


def collect(program: str, client: httpx.Client | None = None, today: date | None = None,
            debug_dir: Path | None = None) -> dict:
    spec = PROGRAMS[program]
    html_text = fetch(spec["url"], client=client)
    if debug_dir:
        debug_dir.mkdir(parents=True, exist_ok=True)
        (debug_dir / f"{program}.html").write_text(html_text, encoding="utf-8")
    rows = spec["parse"](html_text)
    for r in rows:
        r["data"] = (today or date.today()).isoformat()
    return {"program": program, "rows": len(rows),
            "models": sorted({r["modelo"] for r in rows}),
            "rows_data": rows}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--program", choices=list(PROGRAMS), action="append", default=None,
                   help="collect one program (repeatable; default: both)")
    p.add_argument("--out", type=Path, default=DATA_DIR / "subscription_prices_new.csv",
                   help="output CSV (default: data/subscription_prices_new.csv)")
    p.add_argument("--debug-dir", type=Path, default=None, help="also save fetched HTML here")
    args = p.parse_args(argv)
    today = date.today()
    programs = args.program or list(PROGRAMS)
    all_rows, summary = [], {}
    for program in programs:
        try:
            res = collect(program, today=today, debug_dir=args.debug_dir)
        except Exception as e:  # one failed program must not hide the other's rows
            summary[program] = {"rows": 0, "models": [], "error": str(e)}
            continue
        all_rows.extend(res["rows_data"])
        summary[program] = {"rows": res["rows"], "models": res["models"]}
        skipped = getattr(PROGRAMS[program]["parse"], "skipped", None)
        if skipped:
            summary[program]["skipped"] = skipped
    all_rows.sort(key=lambda r: (r["programa"], r["marca"], r["modelo"], r["versao"]))
    n = rows_to_csv(all_rows, args.out, today=today) if all_rows else 0
    print(json.dumps({"programs": summary, "rows_total": n, "out": str(args.out)}, ensure_ascii=False))
    return 0 if all_rows else 1


if __name__ == "__main__":
    sys.exit(main())
