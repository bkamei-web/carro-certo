"""Webmotors listings through the ReefAPI aggregator.

Webmotors has no public read API: listings come from ReefAPI (`POST /webmotors/v1/search`),
1-2 credits per call. The key comes only from the REEF_API_KEY environment variable
(Railway variable on the carro-certo service) and is never written to a file.

Only public ad data is kept (price, model, year, km, state, seller type). Seller contact
data the aggregator returns (street, zip, phones, plate) is discarded on purpose (LGPD):
the listings table has no column for it.
"""
from __future__ import annotations
import logging
import os
from datetime import date
import httpx

log = logging.getLogger("carrocerto.webmotors")

BASE_URL = "https://api.reefapi.com"
SEARCH_PATH = "/webmotors/v1/search"
LISTING_PATH = "/webmotors/v1/listing"
TIMEOUT = 20.0


class ReefAPIError(RuntimeError):
    """The aggregator is down, the key is missing/invalid, or the call was rejected."""


# Catalog spellings Webmotors does not accept, mapped to the exact model the
# ReefAPI makes_models action lists (probed 2026-12-06, 1 credit per call).
# Keys are the catalog spelling upper-cased; values are the exact Webmotors
# spelling, already upper-cased. The search sends make and model separately,
# so a bare number ("5") is unambiguous there.
_MODEL_MAP = {
    # No separate Onix Plus model on Webmotors: the ONIX search returns hatch
    # and sedan ads mixed as model ONIX. collect.py splits them back apart by
    # trim text ("PLUS" -> sedan); without that split the sedan family would
    # get nothing, because the ingest resolver matches "ONIX" to the hatch.
    "ONIX PLUS": "ONIX",
    "SW4": "HILUX SW4",
    # A single CITY model on Webmotors: hatch and sedan come back mixed as
    # model CITY. collect.py splits them by trim ("HATCH" -> hatchback).
    "CITY HATCHBACK": "CITY",
    "CITY SEDAN": "CITY",
    # Omoda/Jaecoo are listed under bare numbers on Webmotors.
    "OMODA 5": "5",
    "OMODA 7": "7",
    "JAECOO 5": "5",
    "JAECOO 7": "7",
}


def normalize_model(model: str | None) -> str | None:
    """Model name as the ReefAPI Webmotors engine expects it.

    Webmotors rejects some catalog spellings with INVALID_PARAM — e.g. the
    Volkswagen 'UP!' must be sent as 'UP' (the '!' is a marketing spelling,
    not part of the model name on Webmotors). Strip whitespace and drop a
    trailing '!', then apply the _MODEL_MAP above for catalog names that
    differ from the Webmotors spelling. Returns None when nothing usable
    is left.
    """
    if model is None:
        return None
    cleaned = model.strip().rstrip("!").strip()
    if not cleaned:
        return None
    return _MODEL_MAP.get(cleaned.upper(), cleaned)


def _key() -> str:
    key = os.environ.get("REEF_API_KEY", "")
    if not key:
        raise ReefAPIError("REEF_API_KEY não configurada: crie a conta no ReefAPI e defina a variável no Railway.")
    return key


def normalize(raw: dict) -> dict | None:
    """One ReefAPI listing -> the ingest_listings() row format. None when a required field is
    missing: the ad is discarded, never completed with a guess."""
    try:
        seller = raw.get("seller") or {}
        uf = (seller.get("state_code") or "").upper()
        seller_type = "dealer" if seller.get("is_dealer") else "private"
        # The search row carries the condition twice (docs): `condition` ("new"/"used")
        # and the boolean `condition_new`. A 0 km ad is labelled "new" so the
        # used-car medians can exclude it; anything else is a used ad.
        is_new = bool(raw.get("condition_new")) or str(raw.get("condition") or "").lower() == "new"
        row = {"source": "webmotors", "external_id": str(raw["listing_id"]),
               "brand": raw["make"], "model": raw["model"], "version": raw.get("trim") or "",
               "model_year": int(raw["year_model"]), "km": int(raw["mileage_km"]), "uf": uf,
               "seller_type": seller_type, "asking_price": float(raw["price"]),
               "listed_on": (raw.get("created_at") or "")[:10],
               "delisted_on": None, "condition": "new" if is_new else "used"}
    except (KeyError, TypeError, ValueError):
        return None
    # created_at is copied verbatim above, so a non-ISO date ("2026/11/01")
    # would slip through and break every valuation in fromisoformat.
    # The listing is real; only its date is unusable, so fall back to today.
    try:
        date.fromisoformat(row["listed_on"])
    except ValueError:
        row["listed_on"] = date.today().isoformat()
    if not row["uf"] or row["asking_price"] <= 0 or row["km"] < 0:
        return None
    return row


class WebmotorsClient:
    """Thin wrapper over the ReefAPI Webmotors engine. Pass a client for tests."""

    def __init__(self, api_key: str | None = None, client: httpx.Client | None = None):
        self.api_key = api_key or _key()
        self.client = client or httpx.Client(timeout=TIMEOUT)

    def _post(self, path: str, payload: dict) -> dict:
        last_exc: Exception | None = None
        for _ in range(2):  # one retry on transport errors; a rejected call is not retried
            try:
                r = self.client.post(BASE_URL + path, headers={"x-api-key": self.api_key,
                                                               "content-type": "application/json"},
                                     json=payload)
            except httpx.HTTPError as e:
                last_exc = e
                continue
            if r.status_code in (401, 403):
                raise ReefAPIError("ReefAPI recusou a chave (401/403): confira a REEF_API_KEY no Railway.")
            if r.status_code == 429:
                raise ReefAPIError("ReefAPI com limite de requisições atingido (429): a coleta tenta de novo amanhã.")
            r.raise_for_status()
            body = r.json()
            if not body.get("ok"):
                raise ReefAPIError(f"ReefAPI devolveu erro: {body.get('error')}")
            meta = body.get("meta") or {}
            if meta.get("charged_credits"):
                log.info("webmotors %s: %s créditos, %s anúncios",
                         path.rsplit("/", 1)[-1], meta["charged_credits"], meta.get("record_count"))
            return body
        raise ReefAPIError(f"Falha ao falar com a ReefAPI: {last_exc}")

    def search_listings(self, make: str, model: str | None = None, year_min: int | None = None,
                        year_max: int | None = None, state: str | None = None,
                        page: int = 1, page_size: int = 50, condition: str | None = None) -> tuple[list[dict], dict]:
        """One page of live Webmotors ads. Returns (normalized rows, meta with total_results/pagination).

        `condition` is the ReefAPI enum "new" (0 km) / "used" (seminovos/usados); omitted it
        returns both. The 0 km collector passes "new"; the used collector omits it, so its
        behaviour is unchanged, and any 0 km ad it happens to return is still labelled
        condition="new" by normalize() and excluded from the used medians.
        """
        if condition is not None and condition not in ("new", "used"):
            raise ReefAPIError(f"condition inválido: {condition!r} (use 'new' ou 'used')")
        payload: dict = {"page": page, "page_size": page_size, "make": make.upper()}
        model = normalize_model(model)
        if model:
            payload["model"] = model.upper()
        if year_min:
            payload["year_min"] = year_min
        if year_max:
            payload["year_max"] = year_max
        if state:
            payload["state"] = state.upper()
        if condition:
            payload["condition"] = condition
        body = self._post(SEARCH_PATH, payload)
        rows = [r for raw in (body.get("data") or {}).get("listings", []) if (r := normalize(raw))]
        return rows, body.get("meta") or {}

    def search_all(self, make: str, model: str | None = None, year_min: int | None = None,
                   year_max: int | None = None, max_pages: int = 3, page_size: int = 50,
                   condition: str | None = None) -> list[dict]:
        """All pages up to max_pages for one make/model (bounded: each page costs 1-2 credits)."""
        out: list[dict] = []
        for page in range(1, max_pages + 1):
            rows, meta = self.search_listings(make, model, year_min, year_max, page=page, page_size=page_size,
                                              condition=condition)
            out.extend(rows)
            pagination = (meta or {}).get("pagination") or {}
            if not pagination.get("has_more"):
                break
        return out

    def listing_detail(self, listing_id: int) -> dict | None:
        """Full row for one ad (used when the search row lacks km or state)."""
        body = self._post(LISTING_PATH, {"listing_id": listing_id})
        raw = (body.get("data") or {}).get("listing") or (body.get("data") or {})
        return normalize(raw) if raw else None
