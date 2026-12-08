"""Tests for the dealer-ads offer extraction (price + conditions).

app/dealer_ads/offers.py is a pure function over the ad's free text; the
collector stores its output in the dealer_ads offer columns and the
admin backfill endpoint re-runs it over the stored base. No network, no
token beyond the shared test one.
"""
import json
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient

from app import db
from app.dealer_ads import collect as dealer_collect
from app.dealer_ads.apify import normalize_ad
from app.dealer_ads.offers import extract_offer, infer_local
from app.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _raw(ad_id, text, title=None, page="Concessionária Exemplo"):
    return {
        "ad_archive_id": ad_id,
        "page_name": page,
        "page_id": "999",
        "is_active": True,
        "start_date_iso": "2026-12-05",
        "publisher_platform": ["facebook", "instagram"],
        "display_format": "IMAGE",
        "ad_text": text,
        "title": title,
        "cta_text": "Saiba mais",
        "link_url": "https://example.com/oferta",
        "ad_library_url": f"https://www.facebook.com/ads/library/?id={ad_id}",
        "image_urls": [],
    }


# ---------- extract_offer: cash price ----------

def test_de_por_price_keeps_both_values():
    o = extract_offer("Fiat Toro Volcano de R$ 204.990 por apenas R$ 184.990 à vista. Aproveite!",
                      title="Toro Volcano")
    assert o["preco_anunciado"] == 184990.0
    assert o["preco_de"] == 204990.0
    assert o["preco_confianca"] == "alta"
    assert o["valores_extraidos"] == [184990.0, 204990.0]


def test_a_partir_de_price():
    o = extract_offer("Novo Onix a partir de R$ 89.990. Venha fazer um test drive!",
                      title="Onix 2026")
    assert o["preco_anunciado"] == 89990.0
    assert o["preco_de"] is None
    assert o["preco_confianca"] == "alta"


def test_de_por_with_a_second_unexplained_price_is_low_confidence():
    o = extract_offer("Toro de R$ 204.990 por R$ 184.990. E o Argo por R$ 95.990, só esta semana.")
    assert o["preco_anunciado"] == 184990.0  # the resolved de/por price is kept
    assert o["preco_confianca"] == "baixa"
    assert o["valores_extraidos"] == [95990.0, 184990.0, 204990.0]


def test_two_distinct_prices_no_pattern_commits_to_none():
    # The Zeekr shape: one ad, two models, two prices. Neither is THE
    # price of the attributed model, so none is committed.
    o = extract_offer("Zeekr X por R$ 298.000 e Zeekr 7X por R$ 378.000. Confira na loja!")
    assert o["preco_anunciado"] is None
    assert o["preco_confianca"] == "baixa"
    assert o["valores_extraidos"] == [298000.0, 378000.0]


def test_unconfirmed_attribution_flags_price_low_confidence():
    # Filed under "Zeekr X", text sells the 7X: the price is kept for
    # audit but must not be trusted as the X's price.
    o = extract_offer("Zeekr 7X Premium por R$ 378.000, só esta semana.",
                      attribution_ok=False)
    assert o["preco_anunciado"] == 378000.0
    assert o["preco_confianca"] == "baixa"


def test_entrada_is_not_a_price_nor_an_installment():
    o = extract_offer("HB20 Comfort com entrada de R$ 20.000 e parcelas de R$ 999. Aproveite!")
    assert o["preco_anunciado"] is None
    assert o["parcela_anunciada"] == 999.0


def test_raffle_price_is_not_a_car_price():
    # Raffle/giveaway pages announce "por apenas R$ 4,99" for a car: the
    # pattern resolves, but no car costs that — the floor rejects it.
    o = extract_offer("Concorra a um Kwid 0km por apenas R$ 4,99. Participe já!")
    assert o["preco_anunciado"] is None
    assert o["preco_confianca"] is None
    assert o["valores_extraidos"] == [4.99]


def test_sub_floor_a_partir_is_not_a_car_price():
    o = extract_offer("Kit GNV a partir de R$ 250 para o seu Spin. Instale hoje!")
    assert o["preco_anunciado"] is None
    assert o["valores_extraidos"] == [250.0]


def test_entradas_a_partir_de_is_a_down_payment():
    # Real shape from the base: "Entradas a partir de R$ 10.000".
    o = extract_offer("HONDA CIVIC EXS 2012. Entradas a partir de R$ 10.000,00 "
                      "(mediante aprovação bancária). Nome limpo, sem CNH.")
    assert o["preco_anunciado"] is None
    assert o["provavel_usado"] is True  # 2012 in the text


def test_supervalorizacao_is_a_tradein_bonus_not_a_price():
    o = extract_offer("Na Disbrava, você conta com Taxa 0% ou supervalorização "
                      "de até R$ 20.000 no seu usado! Carregador portátil grátis.",
                      title="BYD Atto 8")
    assert o["bonus_rs"] == 20000.0
    assert o["preco_anunciado"] is None
    assert o["taxa_zero"] is True
    assert o["provavel_usado"] is False  # "seu usado" alone is not a used-car signal


def test_usado_vale_na_troca_is_a_bonus():
    o = extract_offer("Seu usado vale R$ 10.000 a mais na troca pelo Nissan Versa, "
                      "ainda com taxa 0%.", title="Versa")
    assert o["bonus_rs"] == 10000.0
    assert o["preco_anunciado"] is None


def test_discount_in_body_vetoes_same_value_in_title():
    o = extract_offer("Aproveite: até R$ 13.000 de desconto no Taos Highline. "
                      "Entrada facilitada e supervalorização do seu usado.",
                      title="Taos Highline com Até R$ 13.000 OFF")
    assert o["preco_anunciado"] is None
    assert o["valores_extraidos"] == [13000.0]


def test_used_car_price_extracted_but_flagged():
    o = extract_offer("Fiat Strada Adventure ano 2009 por apenas R$ 12.500,00! "
                      "Pagamento à vista.")
    assert o["preco_anunciado"] == 12500.0
    assert o["provavel_usado"] is True


def test_auction_ad_is_flagged_used():
    o = extract_offer("Veículo em leilão: lance mínimo de R$ 27.500,00. Consulte o edital.")
    assert o["provavel_usado"] is True


def test_new_car_ad_is_not_flagged_used():
    o = extract_offer("Novo Onix 2026 a partir de R$ 89.990. Venha fazer um test drive!",
                      title="Onix 2026")
    assert o["provavel_usado"] is False
    o = extract_offer("Peugeot 2008 Allure 2026 por R$ 149.990. Confira na loja!",
                      title="Peugeot 2008")
    assert o["provavel_usado"] is False  # 2008 is the model, not a year
    assert o["preco_anunciado"] == 149990.0


def test_value_followed_by_off_is_a_discount_amount():
    # Lead-gen teaser shape from the base: "com R$ 33.000,00 OFF".
    o = extract_offer("Você quer ter acesso a essa oferta INCRÍVEL de Renault Boreal "
                      "Evolution com R$ 33.000,00 OFF? Clique e cadastre-se!")
    assert o["preco_anunciado"] is None
    assert o["valores_extraidos"] == [33000.0]


def test_engine_price_in_parts_ad_is_not_a_car_price():
    o = extract_offer("Seu C3 precisa de um motor novo? Garanta uma peça original! "
                      "Motor Firefly 3 Cilindros por R$ 11.990,00, com garantia de fábrica.")
    assert o["preco_anunciado"] is None


def test_engine_mention_in_car_ad_keeps_the_price():
    o = extract_offer("Motor 1.0 Turbo e câmbio automático: seu Onix por apenas "
                      "R$ 89.990. Venha conferir!")
    assert o["preco_anunciado"] == 89990.0


# ---------- extract_offer: installments ----------

def test_parcela_only_ad_has_no_cash_price():
    o = extract_offer("Onix Plus com parcelas de R$ 1.299 em até 36x. Consulte condições.")
    assert o["preco_anunciado"] is None
    assert o["preco_confianca"] is None
    assert o["parcela_anunciada"] == 1299.0
    assert o["prazo_parcelas"] == 36


def test_nx_de_installment():
    o = extract_offer("Financie seu Kicks em 36x de R$ 2.499. Sujeito a análise de crédito.")
    assert o["parcela_anunciada"] == 2499.0
    assert o["prazo_parcelas"] == 36
    assert o["preco_anunciado"] is None


def test_monthly_value_is_an_installment():
    o = extract_offer("T-Cross por R$ 2.199/mês no plano de assinatura. Confira!")
    assert o["parcela_anunciada"] == 2199.0
    assert o["preco_anunciado"] is None


# ---------- extract_offer: conditions ----------

def test_taxa_zero_without_price():
    o = extract_offer("Corolla Cross com taxa zero durante todo o mês de dezembro!")
    assert o["taxa_zero"] is True
    assert o["preco_anunciado"] is None


def test_taxa_zero_percent_form():
    o = extract_offer("Hilux SRX com taxa 0% em até 24x. Consulte a rede Toyota.")
    assert o["taxa_zero"] is True


def test_bonus_with_value_is_not_a_price():
    o = extract_offer("Strada Endurance com bônus de R$ 8.000 na troca do seu usado.")
    assert o["bonus_rs"] == 8000.0
    assert o["preco_anunciado"] is None


def test_ipva_and_emplacamento_gratis():
    o = extract_offer("Kicks Sense com IPVA 2026 grátis e emplacamento grátis. Só até sábado!")
    assert o["ipva_gratis"] is True
    assert o["emplac_gratis"] is True


def test_ad_with_no_offer_at_all():
    o = extract_offer("Venha conhecer o novo Pulse na nossa loja. Agende seu test drive!")
    assert o["preco_anunciado"] is None
    assert o["parcela_anunciada"] is None
    assert o["bonus_rs"] is None
    assert o["taxa_zero"] is False
    assert o["ipva_gratis"] is False
    assert o["emplac_gratis"] is False
    assert o["preco_confianca"] is None
    assert o["valores_extraidos"] == []


def test_empty_text():
    o = extract_offer(None, None, None)
    assert o["preco_anunciado"] is None
    assert o["valores_extraidos"] == []


# ---------- infer_local: inferred, never verified ----------

def test_local_from_city_in_page_name():
    assert infer_local("Zeekr Center Goiânia") == "Goiânia/GO"
    assert infer_local("Toyota Tsusho São Paulo") == "São Paulo/SP"


def test_local_from_dealer_alias():
    assert infer_local("Fiat Sinal BH") == "Belo Horizonte/MG"


def test_local_ambiguous_city_keeps_city_without_uf():
    # "Santa Cruz" is a municipality in several UFs: without UF evidence
    # the inference keeps the city and does not guess the state.
    assert infer_local("Concessionária Santa Cruz") == "Santa Cruz"


def test_local_ambiguous_city_resolved_by_state_in_text():
    assert infer_local("Auto Santa Cruz",
                       "Nossa loja em Santa Cruz, no Rio Grande do Norte, te espera!") \
        == "Santa Cruz/RN"


def test_local_state_only_and_uf_code():
    assert infer_local("Veículos Minas Gerais") == "MG"
    assert infer_local("Honda Dahruj - SP") == "SP"


def test_local_unreadable_is_none():
    assert infer_local("AutoCenter Premium") is None
    assert infer_local(None) is None


def test_store_ads_writes_local_inferido():
    _seed_clean()
    row = normalize_ad(_raw("l1", "Zeekr X Privilege com taxa zero!", title="Zeekr X",
                            page="Zeekr Center Goiânia"),
                       "Zeekr X", "Zeekr", "X")
    with db.session() as con:
        dealer_collect.store_ads(con, [row], "Zeekr X", "Zeekr", "X")
    with db.session() as con:
        r = dict(con.execute("SELECT * FROM dealer_ads WHERE ad_archive_id='l1'").fetchone())
    assert r["local_inferido"] == "Goiânia/GO"


# ---------- storage + backfill ----------

def _seed_clean():
    db.init_db()
    with db.session() as con:
        con.execute("DELETE FROM dealer_ads")
        con.execute("DELETE FROM dealer_ad_runs")


def test_store_ads_writes_offer_columns():
    _seed_clean()
    row = normalize_ad(_raw("p1", "Fiat Toro Volcano de R$ 204.990 por R$ 184.990. "
                                  "E ainda: taxa zero em até 24x!", title="Toro Volcano"),
                       "Fiat Toro", "Fiat", "Toro")
    with db.session() as con:
        dealer_collect.store_ads(con, [row], "Fiat Toro", "Fiat", "Toro")
    with db.session() as con:
        r = dict(con.execute("SELECT * FROM dealer_ads WHERE ad_archive_id='p1'").fetchone())
    assert r["preco_anunciado"] == 184990.0
    assert r["preco_de"] == 204990.0
    assert r["preco_confianca"] == "alta"
    assert r["taxa_zero"] == 1
    assert json.loads(r["valores_extraidos"]) == [184990.0, 204990.0]


def test_store_ads_flags_sibling_model_price_low_confidence():
    # The Zeekr trap end to end: filed under X, text sells the 7X.
    _seed_clean()
    row = normalize_ad(_raw("z1", "Zeekr 7X Premium por R$ 378.000. Venha conhecer!"),
                       "Zeekr X", "Zeekr", "X")
    with db.session() as con:
        dealer_collect.store_ads(con, [row], "Zeekr X", "Zeekr", "X")
    with db.session() as con:
        r = dict(con.execute("SELECT * FROM dealer_ads WHERE ad_archive_id='z1'").fetchone())
    assert r["preco_anunciado"] == 378000.0
    assert r["preco_confianca"] == "baixa"


def test_reextract_all_backfills_and_is_idempotent():
    _seed_clean()
    rows = [
        normalize_ad(_raw("b1", "Onix a partir de R$ 89.990.", title="Onix"),
                     "Chevrolet Onix", "Chevrolet", "Onix"),
        normalize_ad(_raw("b2", "Corolla com taxa zero só este mês.", title="Corolla"),
                     "Toyota Corolla", "Toyota", "Corolla"),
        normalize_ad(_raw("b3", "Venha conhecer o novo Pulse na loja.", title="Pulse"),
                     "Fiat Pulse", "Fiat", "Pulse"),
    ]
    with db.session() as con:
        for r in rows:
            dealer_collect.store_ads(con, [r], r["query"], r["brand"], r["model"])
        # Simulate the pre-extraction base: wipe the offer fields.
        con.execute("UPDATE dealer_ads SET preco_anunciado=NULL, preco_de=NULL, "
                    "parcela_anunciada=NULL, prazo_parcelas=NULL, taxa_zero=NULL, "
                    "bonus_rs=NULL, ipva_gratis=NULL, emplac_gratis=NULL, "
                    "preco_confianca=NULL, valores_extraidos=NULL")
    with db.session() as con:
        counts = dealer_collect.reextract_all(con)
    # Round 24 (C1): the backfill also recomputes the qualified-offers
    # registry, reported under "qualificacao"; the extraction counts
    # themselves are unchanged.
    assert {k: counts[k] for k in ("processed", "com_preco", "com_parcela", "com_condicoes")} == \
        {"processed": 3, "com_preco": 1, "com_parcela": 0, "com_condicoes": 1}
    assert "qualificacao" in counts
    with db.session() as con:
        counts2 = dealer_collect.reextract_all(con)
        r = dict(con.execute(
            "SELECT * FROM dealer_ads WHERE ad_archive_id='b1'").fetchone())
    assert counts2 == counts  # idempotent
    assert r["preco_anunciado"] == 89990.0
    assert r["preco_confianca"] == "alta"


def test_extract_endpoint_backfills_and_requires_auth(client, monkeypatch):
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-token")
    _seed_clean()
    row = normalize_ad(_raw("e1", "Argo Drive a partir de R$ 95.990.", title="Argo"),
                       "Fiat Argo", "Fiat", "Argo")
    with db.session() as con:
        dealer_collect.store_ads(con, [row], "Fiat Argo", "Fiat", "Argo")
        con.execute("UPDATE dealer_ads SET preco_anunciado=NULL, preco_confianca=NULL")
    r = client.post("/api/admin/dealer-ads/extract", headers={"X-Admin-Token": "test-token"})
    assert r.status_code == 200
    # Round 24 (C1): the response also carries the qualification summary.
    assert {k: r.json()[k] for k in ("processed", "com_preco", "com_parcela", "com_condicoes")} == \
        {"processed": 1, "com_preco": 1, "com_parcela": 0, "com_condicoes": 0}
    assert "qualificacao" in r.json()
    with db.session() as con:
        got = con.execute("SELECT preco_anunciado FROM dealer_ads "
                          "WHERE ad_archive_id='e1'").fetchone()[0]
    assert got == 95990.0
    r = client.post("/api/admin/dealer-ads/extract", headers={"X-Admin-Token": "wrong"})
    assert r.status_code == 403
