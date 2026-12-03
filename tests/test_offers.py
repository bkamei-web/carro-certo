"""Offer crawl pipeline with fake page captures and a fake Claude (real SDK over a mock HTTP transport)."""
import copy
import json
import os
import tempfile
from datetime import date, timedelta

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "offers.db"))

import anthropic  # noqa: E402
import httpx2  # noqa: E402
import pytest  # noqa: E402
from app import db, pricing, rates  # noqa: E402
from app.offers import run, store  # noqa: E402
from app.offers.capture import Capture  # noqa: E402

CHEVY = {"id": "chevrolet-test", "kind": "automaker", "brands": ["Chevrolet"], "start_urls": ["https://example.test/ofertas"], "domains": ["example.test"]}
PAGE_TEXT = "TRACKER LT: TAXA 0,99% a.m. com 50% de entrada em até 36x. Oferta válida até 31/12/2026. Bônus de R$ 10.000 no usado."


def offer(**kw):
    base = {"brand": "Chevrolet", "model": "Tracker", "version": None, "offer_type": "taxa_financiamento", "rate_month_pct": 0.99,
            "down_min_pct": 50, "term_max": 36, "list_price": None, "offer_price": None, "bonus_value": None, "valid_from": None,
            "valid_until": "2026-12-31", "audience": "CPF", "conditions": "50% de entrada, 36x", "evidence": "TAXA 0,99% a.m. com 50% de entrada",
            "evidence_in": "ambos", "confidence": "alta", "source_url": "https://example.test/ofertas"}
    base.update(kw)
    return base


def fake_client(responses):
    sent = []
    queue = list(responses)

    def handler(request):
        body = json.loads(request.content)
        sent.append(body)
        payload = queue.pop(0)
        content = [{"type": "text", "text": payload if isinstance(payload, str) else json.dumps(payload)}]
        return httpx2.Response(200, json={"id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": content,
                                          "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
    c = anthropic.Anthropic(api_key="t", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    return c, sent


@pytest.fixture(scope="module", autouse=True)
def setup():
    db.init_db()
    store.init()
    yield
    with db.session() as con:  # the test DB is shared across files: leave no crawl data behind
        con.execute("DELETE FROM offers WHERE source_id LIKE 'chevrolet-%'")
        con.execute("DELETE FROM bank_rates")


def test_validation_rules():
    today = date(2026, 11, 21)
    ok, st, why = store.validate_offer(offer(), CHEVY, PAGE_TEXT, today)
    assert st == "auto_approved" and not why and "gm-tracker-lt" in ok["model_ids"]
    assert store.validate_offer(offer(brand="Toyota"), CHEVY, PAGE_TEXT, today)[0] is None          # other brand
    assert store.validate_offer(offer(valid_until="2026-10-01"), CHEVY, PAGE_TEXT, today)[0] is None  # expired
    assert store.validate_offer(offer(rate_month_pct=9), CHEVY, PAGE_TEXT, today)[0] is None         # implausible
    _, st, why = store.validate_offer(offer(rate_month_pct=0.79), CHEVY, PAGE_TEXT, today)          # not in page text (image only)
    assert st == "needs_review" and any("imagem" in w for w in why)
    _, st, why = store.validate_offer(offer(down_min_pct=None, valid_until=None), CHEVY, PAGE_TEXT, today)
    assert st == "needs_review" and len(why) == 2
    _, st, _ = store.validate_offer(offer(), CHEVY, None, today)                                     # from web search
    assert st == "needs_review"


def test_site_crawl_reaches_simulation_then_ends():
    cap = Capture(url="https://example.test/ofertas", status=200, title="Ofertas", text=PAGE_TEXT, images=[b"\xff\xd8jpeg"])
    extracted = {"page_has_offers": True, "notes": "", "bank_rates": [],
                 "offers": [offer(), offer(offer_type="bonus_usado", rate_month_pct=None, down_min_pct=None, term_max=None, bonus_value=10000)]}
    client, sent = fake_client([extracted])
    s = run.crawl_source(CHEVY, client=client, capture_fn=lambda src: [cap])
    assert s["method"] == "site" and s["offers"] == 2 and s["auto_approved"] == 2 and not s["error"]
    req = sent[0]
    assert req["output_config"]["format"]["type"] == "json_schema" and "tools" not in req          # schema-bound, no tools
    assert any(b["type"] == "image" for b in req["messages"][0]["content"])                       # screenshots sent
    # the campaign now drives the automaker option for the Tracker, with the Banco GM offered alongside when known
    from app.main import DEFAULT_STATE
    st = copy.deepcopy(DEFAULT_STATE)
    rates.apply_effective(st, pricing.car_by_id("gm-tracker-lt"))
    assert st["f"]["promo"] == 0.99 and st["f"]["promoEnt"] == 50 and st["f"]["promoPrazo"] == 36
    assert "Chevrolet Tracker" in st["f"]["_promo"]["name"]
    # next week the page no longer shows it -> ended, and it stops reaching buyers
    client, _ = fake_client([{"page_has_offers": False, "notes": "", "bank_rates": [], "offers": []}])
    run.crawl_source(CHEVY, client=client, capture_fn=lambda src: [cap])
    assert not [o for o in store.live_offers(brand="Chevrolet") if o["source_id"] == "chevrolet-test"]


def test_blocked_site_falls_back_to_search_and_waits_for_review():
    src = {**CHEVY, "id": "chevrolet-blocked"}
    blocked = Capture(url="https://example.test/ofertas", status=403, blocked=True)
    until = date.today() + timedelta(days=30)  # relative: a fixed date made this test fail once it passed
    research = f"A Chevrolet anuncia Tracker com taxa 0,49% a.m., 60% de entrada, até 24x, válida até {until:%d/%m/%Y} (fonte: notícia)."
    extracted = {"page_has_offers": True, "notes": "", "bank_rates": [], "offers": [offer(rate_month_pct=0.49, down_min_pct=60, term_max=24, valid_until=until.isoformat())]}
    client, sent = fake_client([research, extracted])
    s = run.crawl_source(src, client=client, capture_fn=lambda _: [blocked])
    assert s["method"] == "search" and s["blocked"] == 1 and s["needs_review"] == 1 and s["auto_approved"] == 0
    assert sent[0]["tools"][0]["type"] == "web_search_20260209"
    assert not any(o["rate_month_pct"] == 0.49 for o in store.live_offers(brand="Chevrolet"))  # not shown until reviewed


def test_new_car_bank_rates_replace_market_average():
    from app.main import DEFAULT_STATE
    for i, (bank, r) in enumerate([("Caixa", 1.39), ("Itaú", 1.69), ("Santander", 1.59)]):
        store.save_bank_rates({"id": f"b{i}", "brands": [bank]}, [{"product": "0km", "rate_from_month_pct": r - .3, "rate_example_month_pct": r,
                              "cet_example_year_pct": None, "term_example": 48, "evidence": "exemplo", "source_url": "https://x"}], via="site")
    store.save_bank_rates({"id": "b9", "brands": ["BV"]}, [{"product": "usado", "rate_from_month_pct": 1.9, "rate_example_month_pct": 2.4,
                          "cet_example_year_pct": None, "term_example": 48, "evidence": "usado", "source_url": "https://x"}], via="site")
    ref = store.retail_0km_reference()
    assert ref["month_pct"] == 1.59 and len(ref["banks"]) == 3                                      # used-car rate ignored
    st = copy.deepcopy(DEFAULT_STATE)
    info = rates.apply_effective(st, pricing.car_by_id("byd-dolphin-gs"))
    assert st["f"]["taxa"] == 1.59 and "0 km" in info["used"]["taxa"]
