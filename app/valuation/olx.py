"""OLX listings (phase 2: regional contrast for the Webmotors median).

Not connected yet: the official OLX API only publishes ads, it does not read the
market, so reading needs a licensed aggregator or a partner feed — same contract as
app/valuation/webmotors.py (search_listings -> normalized ingest rows, source="olx").
This stub keeps the phase-2 work from silently doing nothing: calling it fails loudly.
"""
from __future__ import annotations


class OLXNotConnected(RuntimeError):
    """OLX is phase 2: no aggregator/partner feed is configured yet."""


def search_listings(make: str, model: str | None = None, year_min: int | None = None,
                    year_max: int | None = None, state: str | None = None,
                    page: int = 1, page_size: int = 50) -> tuple[list[dict], dict]:
    raise OLXNotConnected(
        "OLX ainda não está conectado (fase 2): a API oficial só publica anúncios; "
        "a leitura precisa de um agregador licenciado ou feed de parceiro.")
