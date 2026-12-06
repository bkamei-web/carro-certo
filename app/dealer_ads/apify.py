"""Instagram monitoring for Carro Certo — dealer ads via the Meta Ad Library.

Why this module exists: Breno wants to watch what Brazilian car dealerships
advertise on Instagram across the whole Carro Certo catalog. The official
Meta Ad Library API (`ads_archive`) cannot do that job: it only returns
political/social-issue ads worldwide plus ads delivered in the EU/UK, so a
Brazilian commercial ad is invisible to it. The public Ad Library web UI has
the ads but no bulk access and rate-limits datacenter IPs.

Route chosen (see docs/instagram-monitoring.md): the Meta Ad Library Scraper
actor on Apify (`lagenuina_agency/meta-ad-library-scraper`), which reads the
same public Ad Library through residential proxies and returns structured
rows. It needs only a free Apify account and its API token (APIFY_TOKEN) —
no Facebook account, no Meta developer app, no identity verification.
Cost is $0.20 per 1,000 ads; the free Apify plan includes $5/month in
credits, which covers a single full-catalog sweep (98 queries, at most
$1.96) with room to spare — a weekly full-catalog sweep may exceed it
(see docs/instagram-monitoring.md).

Only public ad data is kept (ad text, page, dates, platforms, link). No
login, no cookies, no private data. Nothing is invented: a row is stored
only if the actor returned it.
"""
from __future__ import annotations

import json
import logging
import os
import time
import urllib.parse

import httpx

from app import config

log = logging.getLogger("carrocerto.dealer_ads")

APIFY_API = "https://api.apify.com/v2"
# The actor as addressed by the Apify REST API (username~actor-name form).
DEFAULT_ACTOR = "lagenuina_agency~meta-ad-library-scraper"


class ApifyError(RuntimeError):
    """The Apify run failed, the token was rejected, or the run timed out."""


def _token() -> str:
    token = (config.APIFY_TOKEN or "").strip()
    if not token:
        raise ApifyError(
            "APIFY_TOKEN is not set. Create a free Apify account, copy the API token "
            "from Settings → Integrations, and set APIFY_TOKEN in the environment "
            "(Railway variable on the carro-certo service). No run was started, "
            "so nothing was charged."
        )
    return token


def _get(raw: dict, *names: str, default=None):
    """Read a field that may be snake_case or camelCase in the actor output."""
    for name in names:
        if name in raw and raw[name] is not None:
            return raw[name]
    return default


def normalize_ad(raw: dict, query: str, brand: str, model: str) -> dict | None:
    """One Apify actor row -> a dealer_ads row, or None if the row is unusable.

    The actor's output fields (Oct 2026 run): ad_archive_id, page_name,
    is_active, start_date_iso, end_date_iso, publisher_platform,
    display_format, ad_text, title, cta_text, link_url, image_urls,
    video_urls, spend, ad_library_url. Older rows may use camelCase.
    """
    ad_id = _get(raw, "ad_archive_id", "adArchiveId", "ad_id", "adId")
    if not ad_id:
        return None
    platforms = _get(raw, "publisher_platform", "publisherPlatform", "platforms", default=[])
    if isinstance(platforms, str):
        platforms = [platforms]
    platforms = sorted({str(p).strip().lower() for p in (platforms or []) if str(p).strip()})
    media = _get(raw, "image_urls", "imageUrls", default=[]) or []
    media += _get(raw, "video_urls", "videoUrls", default=[]) or []
    return {
        "ad_archive_id": str(ad_id),
        "source": "apify-meta-ad-library",
        "query": query,
        "brand": brand,
        "model": model,
        "platform": ",".join(platforms) if platforms else "unknown",
        "platforms": platforms,
        "page_name": _get(raw, "page_name", "pageName"),
        "page_id": _get(raw, "page_id", "pageId"),
        "ad_text": _get(raw, "ad_text", "adText", "creative_body", "creativeBody"),
        "title": _get(raw, "title", "creative_title", "creativeTitle"),
        "cta_text": _get(raw, "cta_text", "ctaText", "creative_cta", "creativeCta"),
        "link_url": _get(raw, "link_url", "linkUrl", "creative_link_url", "creativeLinkUrl"),
        "ad_library_url": _get(raw, "ad_library_url", "adLibraryUrl"),
        "creative_type": _get(raw, "display_format", "displayFormat",
                              "creative_media_type", "creativeMediaType"),
        "media_urls": json.dumps([str(u) for u in media if u], ensure_ascii=False),
        "started_on": _get(raw, "start_date_iso", "startDateIso", "start_date_formatted", "startDateFormatted"),
        "ended_on": _get(raw, "end_date_iso", "endDateIso", "end_date_formatted", "endDateFormatted"),
        "is_active": 1 if _get(raw, "is_active", "isActive", default=True) else 0,
        "raw_json": json.dumps(raw, ensure_ascii=False),
    }


def is_instagram(row: dict) -> bool:
    """True when the ad is known to run on Instagram, or its platforms are unknown.

    Rows whose platforms are known and exclude Instagram are dropped; rows
    with no platform info are kept as 'unknown' rather than guessed.
    """
    platforms = row.get("platforms") or []
    if not platforms:
        return True
    return "instagram" in platforms


class ApifyClient:
    """Thin client for the Apify REST API: start a run, poll it, fetch items.

    No apify-client dependency: plain httpx, same as app/valuation/webmotors.py.
    """

    def __init__(self, api_key: str | None = None, actor: str | None = None,
                 client: httpx.Client | None = None):
        self.api_key = api_key if api_key is not None else _token()
        self.actor = actor or config.APIFY_ADS_ACTOR or DEFAULT_ACTOR
        self.client = client or httpx.Client(timeout=30.0)

    def _request(self, method: str, path: str, **kwargs) -> dict:
        headers = kwargs.pop("headers", {})
        headers["Authorization"] = f"Bearer {self.api_key}"
        url = APIFY_API + path
        try:
            r = self.client.request(method, url, headers=headers, **kwargs)
        except httpx.HTTPError as e:
            raise ApifyError(f"Falha ao falar com a Apify: {e}") from e
        if r.status_code in (401, 403):
            raise ApifyError("Apify recusou o token (401/403): confira a APIFY_TOKEN.")
        if r.status_code == 429:
            raise ApifyError("Apify com limite de requisições atingido (429): tente de novo mais tarde.")
        try:
            r.raise_for_status()
        except httpx.HTTPStatusError as e:
            raise ApifyError(f"Apify devolveu HTTP {r.status_code}: {r.text[:200]}") from e
        if not r.content:
            return {}
        try:
            return r.json()
        except ValueError as e:
            raise ApifyError(f"Apify devolveu uma resposta que não é JSON: {r.text[:200]}") from e

    def run_search(self, terms: list[str], country: str = "BR",
                   max_ads: int = 100, timeout_s: float = 600,
                   poll_s: float = 5) -> list[dict]:
        """Run the Ad Library actor for one keyword search; return raw rows.

        One run per call: `terms` is the keyword list for that search
        (the actor runs one search per term). Active ads only, `country`
        as shown in the Ad Library. A run costs $0.20 per 1,000 ads
        returned, charged to the Apify account that owns the token.
        """
        run_input = {
            "country": country,
            "activeStatus": "active",
            "maxAds": max_ads,
            "keywords": terms,
        }
        started = self._request(
            "POST",
            f"/acts/{urllib.parse.quote(self.actor, safe='~')}/runs",
            json=run_input,
        )
        data = started.get("data") or {}
        run_id, dataset_id = data.get("id"), data.get("defaultDatasetId")
        if not run_id or not dataset_id:
            raise ApifyError(f"Apify não devolveu um run válido: {str(started)[:200]}")
        log.info("apify actor run %s started for %s", run_id, terms)
        deadline = time.monotonic() + timeout_s
        while True:
            status = (self._request("GET", f"/actor-runs/{run_id}").get("data") or {}).get("status")
            if status == "SUCCEEDED":
                break
            if status in ("FAILED", "TIMED-OUT", "ABORTED"):
                raise ApifyError(f"Apify run {run_id} terminou com status {status}.")
            if time.monotonic() > deadline:
                raise ApifyError(f"Apify run {run_id} não terminou em {timeout_s:.0f}s.")
            time.sleep(poll_s)
        items: list[dict] = []
        offset = 0
        while True:
            page = self._request(
                "GET",
                f"/datasets/{dataset_id}/items?limit=1000&offset={offset}",
            )
            rows = page if isinstance(page, list) else (page.get("data") or [])
            items.extend(rows)
            if len(rows) < 1000:
                break
            offset += len(rows)
        log.info("apify actor run %s returned %d rows", run_id, len(items))
        return items
