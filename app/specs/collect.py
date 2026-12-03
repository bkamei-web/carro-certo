"""Collects official spec sheets for every catalog model.

For each model: find the sheet on the automaker's own site (web search limited to its domains) or, failing that, the
automaker's own sheet published elsewhere on the web (never classifieds or spec aggregators), download it when
robots.txt allows and the site does not refuse automated access, read it with Claude, keep only values that check out
against the document text. A site that refuses (403/429/challenge) is recorded as 'bloqueado' and never worked around:
the admin page lists those models so a person can download the PDF in a browser and upload it.

    python -m app.specs.collect                 # all catalog models
    python -m app.specs.collect --brand BYD
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from urllib.parse import urlparse
import httpx
from ..config import DATA_DIR
from ..offers.capture import robots_allows
from . import extract, store

UA = "Mozilla/5.0 (compatible; CarroCertoBot/1.0; fichas tecnicas oficiais)"


def brand_domains() -> dict[str, list[str]]:
    """Official domains per brand: data/spec_sources.json, falling back to the offer crawler's sources."""
    out = {}
    try:
        for s in json.loads((DATA_DIR / "offer_sources.json").read_text(encoding="utf-8")):
            if s.get("kind") == "automaker":
                for b in s["brands"]:
                    out.setdefault(b, []).extend(s.get("domains") or [])
    except FileNotFoundError:
        pass
    p = DATA_DIR / "spec_sources.json"
    if p.exists():
        for b, doms in json.loads(p.read_text(encoding="utf-8")).get("domains", {}).items():
            out[b] = sorted(set(out.get(b, []) + doms))
    return out


def _official(url, brand, domains):
    host = (urlparse(url).hostname or "").lower()
    if domains:
        return any(host == d or host.endswith("." + d) for d in domains)
    return brand.lower().split()[-1] in host  # no curated domain yet: the brand must be in the host name


def fetch(url: str, http: httpx.Client | None = None):
    """(kind, bytes_or_capture, status). Never retries a refusal with other headers or tools."""
    if not robots_allows(url):
        return None, None, "robots"
    http = http or httpx.Client(timeout=40, follow_redirects=True, headers={"User-Agent": UA})
    if url.lower().split("?")[0].endswith(".pdf"):
        r = http.get(url)
        if r.status_code in (401, 403, 429):
            return None, None, "bloqueado"
        if r.status_code >= 400 or not r.content.startswith(b"%PDF"):
            return None, None, f"erro {r.status_code}"
        return "pdf", r.content, "ok"
    from playwright.sync_api import sync_playwright
    from ..offers.capture import capture_page
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            cap = capture_page(browser, url, [urlparse(url).hostname or ""])
        finally:
            browser.close()
    if cap.blocked:
        return None, None, "bloqueado"
    if cap.error or not cap.text:
        return None, None, cap.error or "página vazia"
    return "pagina", cap, "ok"


def process(brand: str, model: str, url: str, kind: str, payload, client=None) -> dict:
    if kind == "pdf":
        text, images = extract.pdf_to_inputs(payload)
    else:
        text, images = payload.text, payload.images
    data = extract.extract(brand, model, url, text, images, client=client)
    if not data.get("is_spec_sheet") or not data.get("versions"):
        store.record_failure({"url": url, "brand": brand, "model": model, "kind": kind}, "sem_ficha", data.get("notes", "")[:300])
        return {"status": "sem_ficha"}
    return {"status": "ok", **store.save_document({"url": url, "brand": brand, "model": model, "kind": kind}, data, text)}


def _allowed_anywhere(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return not any(host == d or host.endswith("." + d) for d in extract.NOT_SOURCES)


def collect_model(brand: str, model: str, domains: list[str], client=None, http=None) -> dict:
    res = _try(brand, model, domains, client, http, anywhere=False)
    if res["status"] in ("nao_encontrado", "sem_ficha"):
        # Not on the automaker's site: the same official sheet is often on its press site, a dealer or a file server.
        res = _try(brand, model, domains, client, http, anywhere=True)
    return res


def _try(brand, model, domains, client, http, anywhere: bool) -> dict:
    try:
        srcs = extract.find_sources(brand, model, domains, client=client, anywhere=anywhere)
    except Exception as e:
        store.record_failure({"brand": brand, "model": model}, "erro", f"busca: {e}"[:300])
        return {"status": "erro"}
    if anywhere:
        found = [s for s in srcs if s.get("publisher") == "montadora" and _allowed_anywhere(s["url"])]
    else:
        found = [s for s in srcs if _official(s["url"], brand, domains)]
    if not found:
        store.record_failure({"brand": brand, "model": model}, "nao_encontrado",
                             "nenhuma ficha da montadora na web" if anywhere else "nenhuma ficha no site oficial")
        return {"status": "nao_encontrado"}
    found.sort(key=lambda s: (-(s.get("model_year") or 0), s["kind"] != "pdf"))
    last = None
    for s in found[:3]:
        kind, payload, status = fetch(s["url"], http)
        if status != "ok":
            last = status
            store.record_failure({"url": s["url"], "brand": brand, "model": model, "kind": s["kind"]}, status,
                                 "baixe no navegador e envie na tela de administração" if status == "bloqueado" else status)
            if status == "bloqueado":
                break  # don't keep knocking on a site that refuses automated access
            continue
        return process(brand, model, s["url"], kind, payload, client=client)
    return {"status": last or "erro"}


def collect_all(brand: str | None = None, client=None) -> dict:
    from .. import pricing
    doms = brand_domains()
    out = {}
    for b, m in sorted({(c["brand"], c["model"]) for c in pricing.catalog() if not brand or c["brand"].lower() == brand.lower()}):
        out[f"{b} {m}"] = collect_model(b, m, doms.get(b, []), client=client)
    return out


def main(argv=None):
    from .. import db
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--brand")
    a = ap.parse_args(argv)
    db.init_db()
    print(json.dumps(collect_all(a.brand), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
