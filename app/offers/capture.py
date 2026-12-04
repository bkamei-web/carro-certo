"""Page capture for offer extraction: screenshots (offers are often only in banner images) + visible text + fine print.

Rules: obey robots.txt, identify as a normal headless browser, never try to get around bot protection
(a 403/429 or challenge page is recorded as 'blocked' and the source falls back to search).
"""
from __future__ import annotations
import re
import urllib.robotparser
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlparse

OFFER_LINK = re.compile(r"ofert|promo|condi[cç]|taxa|financ|black|feir[aã]o|campanha|assinat|planos?\b", re.I)
EXPAND = re.compile(r"aviso legal|ver condi[cç][oõ]es|condi[cç][oõ]es (da oferta|comerciais)|regulamento|mais informa[cç][oõ]es|ver detalhes|saiba mais sobre a oferta", re.I)
COOKIE_REJECT = re.compile(r"rejeitar todos|recusar todos|recusar|rejeitar|somente (os )?necess|apenas (os )?necess|usar apenas", re.I)
BLOCK_HINTS = re.compile(r"access denied|request blocked|403 error|just a moment|attention required|captcha|forbidden", re.I)
VIEW_W, VIEW_H, MAX_TILES = 1366, 1000, 6

_robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}


@dataclass
class Capture:
    url: str
    status: int | None = None
    blocked: bool = False
    robots_disallowed: bool = False
    error: str | None = None
    title: str = ""
    text: str = ""
    images: list[bytes] = field(default_factory=list)  # JPEG tiles, top to bottom
    links: list[str] = field(default_factory=list)


def robots_allows(url: str) -> bool:
    base = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser(base + "/robots.txt")
        try:
            rp.read()
        except Exception:
            rp = None  # unreachable robots.txt: treat as no restrictions, like most crawlers
        _robots[base] = rp
    rp = _robots[base]
    return True if rp is None else rp.can_fetch("*", url)


def _dismiss_cookies(page):
    for el in page.query_selector_all("button, a[role=button], [role=button]")[:200]:
        try:
            t = (el.inner_text() or "").strip()
            if t and len(t) < 40 and COOKIE_REJECT.search(t) and el.is_visible():
                el.click(timeout=2000)
                page.wait_for_timeout(500)
                return True
        except Exception:
            continue
    return False


JS_CLEAN = """() => {
  // hide what covers the content in a screenshot: cookie banners, location/newsletter pop-ups, chat widgets
  const css = document.createElement('style');
  css.textContent = `#onetrust-banner-sdk,#onetrust-consent-sdk,.onetrust-pc-dark-filter,[id*=cookie i],[class*=cookie i],
    [role=dialog],[aria-modal=true],.modal-backdrop,[class*=modal][class*=open],[class*=overlay][class*=active],
    [class*=whatsapp i],[id*=chat i],[class*=chat-widget i] { display:none !important; } body{overflow:auto !important}`;
  document.head.appendChild(css);
}"""


def _expand_legal(page, limit=12):
    """Open collapsed fine print (validity and conditions live there). Only toggles, never links that navigate away."""
    n = 0
    for el in page.query_selector_all("button, summary, [role=button], a[href='#'], a:not([href]), span, div[tabindex]")[:600]:
        if n >= limit:
            break
        try:
            t = (el.inner_text() or "").strip()
            if t and len(t) < 50 and EXPAND.search(t) and el.is_visible():
                el.click(timeout=1500)
                n += 1
                page.wait_for_timeout(250)
        except Exception:
            continue
    return n


JS_TEXT = """() => {
  const visible = document.body ? document.body.innerText : '';
  const legal = [...document.querySelectorAll('[class*=legal],[class*=disclaimer],[class*=condic],[class*=footnote],[class*=regulament],[id*=legal],[id*=condic],small,details')]
     .map(e => e.textContent.replace(/\\s+/g,' ').trim()).filter(t => t.length > 40);
  return visible + '\\n\\n[TEXTOS LEGAIS / RODAPÉ]\\n' + [...new Set(legal)].join('\\n');
}"""


def capture_page(browser, url: str, same_site: list[str]) -> Capture:
    cap = Capture(url=url)
    if not robots_allows(url):
        cap.robots_disallowed = True
        return cap
    ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H}, locale="pt-BR")
    page = ctx.new_page()
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=45000)
        cap.status = resp.status if resp else None
        try:
            page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        cap.title = page.title()
        body = page.evaluate("() => document.body ? document.body.innerText.slice(0, 3000) : ''")
        if (cap.status or 0) in (401, 403, 429) or BLOCK_HINTS.search(cap.title + " " + body[:600]):
            cap.blocked = True
            return cap
        _dismiss_cookies(page)
        page.keyboard.press("Escape")
        _expand_legal(page)
        if page.url.split("#")[0] != url.split("#")[0]:  # a toggle navigated away: come back
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
        page.evaluate(JS_CLEAN)
        height = page.evaluate("() => document.documentElement.scrollHeight")
        for i in range(min(MAX_TILES, max(1, -(-height // (VIEW_H - 100))))):
            page.evaluate(f"window.scrollTo(0, {i * (VIEW_H - 100)})")
            page.wait_for_timeout(700)  # lazy-loaded banners
            cap.images.append(page.screenshot(type="jpeg", quality=70))
        cap.text = page.evaluate(JS_TEXT)[:40000]
        hrefs = page.evaluate("() => [...document.querySelectorAll('a[href]')].map(a => [a.href, (a.innerText||'').trim()])")
        seen = set()
        for href, label in hrefs:
            h = urljoin(url, href).split("#")[0]
            host = urlparse(h).netloc
            if h not in seen and any(host.endswith(d) for d in same_site) and OFFER_LINK.search(h + " " + label):
                seen.add(h)
                cap.links.append(h)
    except Exception as e:
        cap.error = f"{type(e).__name__}: {str(e)[:200]}"
    finally:
        ctx.close()
    return cap


def capture_source(src: dict, max_pages: int = 4) -> list[Capture]:
    """Start pages plus, when 'discover' is set, offer-looking links found on them (same site only)."""
    from playwright.sync_api import sync_playwright
    out, queue, done = [], list(src.get("start_urls", [])), set()
    with sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception:
            browser = p.chromium.launch(executable_path="/opt/pw-browsers/chromium")
        try:
            while queue and len(out) < max_pages:
                url = queue.pop(0)
                if url in done:
                    continue
                done.add(url)
                cap = capture_page(browser, url, src.get("domains") or [urlparse(url).netloc])
                out.append(cap)
                if cap.blocked:
                    break  # don't keep knocking on a site that refuses automated access
                if src.get("discover") or url in src.get("start_urls", []):
                    queue += [l for l in cap.links if l not in done][:max_pages]
        finally:
            browser.close()
    return out
