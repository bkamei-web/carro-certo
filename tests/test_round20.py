"""Round-20 unit tests.

Item 1 — the "Cabe no bolso" hard-requirement leak: the round-19 filter
compared the rec's gearbox against "MT", a value the catalog (and hence
every rec) never carries — the vocabulary is "manual"/"auto". The manual
Onix Plus was excluded only by the model dedupe (the automatic LT of the
same model came first); the manual HB20S Comfort, first of its model,
reached Rafael live. These tests use the REAL catalog ids with the REAL
vocabulary, manuals placed so the dedupe cannot mask the filter, plus
the adequacy floor (score without the waived body-type cut >= 50).

Item 2 — promotion-aware texts: the demoted #1's explain must not keep
saying "Fica em 1º" in 2nd place, and a tie the promotion itself creates
gets the promotion as its tie-break line.

Item 3 — Google Places fallback (Places always mocked; no live calls):
extras.nearest_dealer_google near/far/failure/complete-brand, and
pricing.recommend end-to-end — a Chevrolet buyer gets the SAME distance
cut from Google (labelled), a complete-base brand never takes the path.

Item 4 — per-UF display reconciled with the store base: Fiat in MG comes
from dealer_stores (55 lojas, origem "lojas"), BYD keeps its verified
legacy locator count (its base is partial), and a false legacy zero with
stores present is suppressed for partial brands.

Item 6 — an exact tie at the top carries its tie-break line (local
fixture ties: Camila, Valdir, Sônia — and Paulo's promotion tie).
"""
import copy
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app import extras, pricing
from app.integrations import google_places as gp
from app.main import DEFAULT_STATE, _cabe_no_bolso, _fit_sem_tipo, _tier_promote, app


@pytest.fixture(scope="module", autouse=True)
def _boot():
    """Bootstraps the synthetic test DB: the fleet-version filter and
    car_by_id read the catalog through the DB."""
    with TestClient(app):
        yield


def rec(cid, brand, model, body, prazo, parc=1500.0, seats=5, trans="auto",
        fuel="ice", fuel_label="Flex", pcd=None, score=80, price=100000.0,
        own=2500.0, dentro=True, explain=None):
    r = {"id": cid, "brand": brand, "model": model, "version": "",
         "body": body, "prazo_cabe": prazo, "parc_prazo_cabe": parc,
         "seats": seats, "trans": trans, "fuel": fuel, "fuel_label": fuel_label,
         "pcd": pcd, "score": score, "price": price, "preco_efetivo": price,
         "own_month": own, "vd": {}, "dentro_do_perfil": dentro, "selos": []}
    if explain is not None:
        r["explain"] = explain
    return r


def st(**pkw):
    p = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "São Paulo",
         "uf": "SP", "uso": "cidade", "pessoas": 1, "sete_lugares": False,
         "pcd": False, "corp": ["hatch", "suv"], "cambio": "auto", "comb": "indif",
         "orc": 120000, "parcMax": 2200, "preferencia": None}
    p.update(pkw)
    return {"p": p, "u": {"tem": False}}


def _podium():
    return [
        rec("gm-onix-turbo-at", "Chevrolet", "Onix", "hatch", 72),
        rec("gm-tracker-base", "Chevrolet", "Tracker", "suv", None),
        rec("hy-hb20-limited-tgdi", "Hyundai", "HB20", "hatch", 72),
    ]


# ---------- item 1: the gearbox leak, both real manual cases ----------

def test_cabe_exclui_os_dois_manuais_reais():
    """Regression for the live leak: the manual Onix Plus (gm-onixplus-10mt)
    placed BEFORE its automatic sibling — so the model dedupe cannot mask
    the filter — and the manual HB20S Comfort (hy-hb20s-comfort), the car
    Rafael was actually suggested. Both carry the catalog's real trans
    value, "manual". Only the automatic Onix Plus LT may be suggested."""
    recs = _podium() + [
        rec("gm-onixplus-10mt", "Chevrolet", "Onix Plus", "sedan", 72, trans="manual"),
        rec("hy-hb20s-comfort", "Hyundai", "HB20S", "sedan", 60, trans="manual"),
        rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72, parc=2100.0),
    ]
    cb = _cabe_no_bolso(recs, st())
    assert cb, "the section must still fire for a Rafael-shaped shortlist"
    assert [s["id"] for s in cb["sugestoes"]] == ["gm-onixplus-lt"]


def test_cabe_cambio_manual_exclui_automatico():
    """Symmetric: a buyer who declared MANUAL is not suggested an automatic."""
    recs = _podium() + [
        rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72),
        rec("gm-onixplus-10mt", "Chevrolet", "Onix Plus", "sedan", 72, trans="manual"),
    ]
    cb = _cabe_no_bolso(recs, st(cambio="manual"))
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["gm-onixplus-10mt"]


def test_cabe_vocabulario_do_catalogo():
    """The pin under the regression: every catalog row's trans is one of the
    two words the filter now compares against — no third vocabulary ("MT")
    can sneak back in."""
    vals = {c["trans"] for c in pricing.catalog()}
    assert vals <= {"auto", "manual"}, vals


# ---------- item 1: the adequacy floor ----------

_BODY_CUT = {"motivo": "É sedã, fora dos tipos que você pediu (hatch, SUV compacto)", "pontos": -23}


def test_fit_sem_tipo_devolve_o_corte_de_tipo():
    r = rec("x", "Marca", "Modelo", "sedan", 72, score=35,
            explain={"adjustments": [dict(_BODY_CUT), {"motivo": "aperta", "pontos": -13}]})
    assert _fit_sem_tipo(r) == 58
    assert _fit_sem_tipo(rec("x", "Marca", "Modelo", "sedan", 72, score=80)) == 80  # no explain: as-is


def test_cabe_piso_de_adequacao():
    """58 without the body cut is suggested; 44 is not — the section never
    recommends a car that, apart from the waived type, is still
    "Pouco indicado" (fit_label's boundary is 50)."""
    ok = rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72, score=35,
             explain={"adjustments": [dict(_BODY_CUT)]})
    # Round 42 note: the fabricated weak rec deliberately keeps the
    # hy-hb20s-comfortplus id, which left the active catalog in round 42 —
    # _cabe_no_bolso looks ids up in the catalog, and a stale id must flow
    # through as a plain non-fleet car (pricing._is_fleet_version(None) is
    # False), never crash. The floor below is still what excludes it.
    fraco = rec("hy-hb20s-comfortplus", "Hyundai", "HB20S", "sedan", 60, score=21,
                explain={"adjustments": [dict(_BODY_CUT)]})  # 21 + 23 = 44 < 50
    cb = _cabe_no_bolso(_podium() + [ok, fraco], st())
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["gm-onixplus-lt"]
    assert "outros tipos" in cb["texto"] and "tipo diferente" in cb["texto"]  # the honest framing


# ---------- item 2: promotion-aware texts ----------

def _paulo_recs_com_texto():
    top = rec("chery-tiggo7-sport", "Caoa Chery", "Tiggo 7", "suv", 0, score=86,
              price=139990.0, own=3400.0,
              explain={"summary": "Nota 86: combina muito com você. Fica em 1º por 1 ponto sobre "
                                  "Caoa Chery Tiggo 5X porque Revenda (ótimo contra médio) — mesmo "
                                  "custando R$ 500/mês a mais para ter."})
    top["orc_contexto"] = "É o carro de maior nota que cabe no seu bolso."
    win = rec("tyt-ccross-xrx-hev", "Toyota", "Corolla Cross", "suvm", 0, score=85,
              price=223790.0, own=4492.0, fuel="hev", fuel_label="Híbrido",
              explain={"summary": "Nota 85: combina muito com você."})
    outro = rec("chery-tiggo5x-pro", "Caoa Chery", "Tiggo 5X", "suv", 0, score=84,
                price=134990.0, own=3900.0)
    return [top, win, outro]


def test_tier_reescreve_texto_do_rebaixado():
    recs = _paulo_recs_com_texto()
    out = _tier_promote(recs, st(comprador="cnpj", orc=240000), {"p": {"orc": 240000}})
    assert out and recs[0]["id"] == "tyt-ccross-xrx-hev"
    tiggo = next(r for r in recs if r["id"] == "chery-tiggo7-sport")
    assert "Fica em 1º" not in tiggo["explain"]["summary"]
    assert "maior nota da lista (86)" in tiggo["explain"]["summary"]
    assert "Super oferta" in tiggo["explain"]["summary"]
    assert "orc_contexto" not in tiggo  # the #1-only context does not survive the demotion


def test_tier_empate_criado_pela_promocao_ganha_explicacao():
    recs = _paulo_recs_com_texto()
    recs[2] = rec("rn-kardian-techno", "Renault", "Kardian", "suv", 0, score=85,
                  price=120000.0, own=3000.0,
                  explain={"summary": "Nota 85."})
    # the winner (85) now ties the car the promotion leaves in 2nd... make the
    # demoted top tie too: simplest is winner == runner-up score after reorder
    recs[0] = rec("chery-tiggo7-sport", "Caoa Chery", "Tiggo 7", "suv", 0, score=85,
                  price=139990.0, own=3400.0, explain={"summary": "Nota 85: combina."})
    out = _tier_promote(recs, st(comprador="cnpj", orc=240000), {"p": {"orc": 240000}})
    assert out and recs[0]["id"] == "tyt-ccross-xrx-hev"
    assert recs[1]["score"] == recs[0]["score"] == 85
    assert "Empata em 85" in recs[0]["explain"]["summary"]
    assert "faixa do seu orçamento" in recs[0]["explain"]["summary"]


# ---------- item 3: Google Places fallback (mocked) ----------

SP = {"latitude": -23.5505, "longitude": -46.6333}
PERTO = {"latitude": -23.5505, "longitude": -46.5350}   # ~10 km east of the seat
LONGE = {"latitude": -23.5505, "longitude": -43.6333}  # ~306 km east of the seat


def _dealer(loc, nome="Lider BH Chevrolet", endereco="Av. dos Andradas, 737 - Centro, Belo Horizonte - MG, 30120-010, Brasil"):
    return {"nome": nome, "endereco": endereco, "nota": 4.5, "avaliacoes": 100,
            "distancia_km": None, "mapa": None, "place_id": "x", "location": loc}


def _patch_places(monkeypatch, res):
    monkeypatch.setattr(extras, "_municipios_coord", lambda: {("SP", "sao paulo"): SP})
    monkeypatch.setattr(gp, "dealers_near", lambda brand, cidade, uf, n=3: res)


def test_google_fallback_perto(monkeypatch):
    _patch_places(monkeypatch, {"concessionarias": [_dealer(PERTO)]})
    nd = extras.nearest_dealer_google("Chevrolet", "SP", "São Paulo")
    assert nd["sem_dados"] is False and nd["fonte"] == "Google" and nd["via_google"] is True
    assert nd["loja"] == "Lider BH Chevrolet" and nd["cidade"] == "Belo Horizonte" and nd["uf"] == "MG"
    assert nd["distancia_km"] <= 50  # measured from the municipality seat, like the stored path


def test_google_fallback_longe(monkeypatch):
    _patch_places(monkeypatch, {"concessionarias": [_dealer(LONGE)]})
    nd = extras.nearest_dealer_google("Chevrolet", "SP", "São Paulo")
    assert nd["sem_dados"] is False and nd["distancia_km"] > 200
    assert extras.dealer_distance_factor(nd["distancia_km"]) == .85  # the same bands


def test_google_fallback_sem_resposta(monkeypatch):
    """Places fails or finds nothing: sem_dados — the caller keeps today's
    behaviour (no demerit), never an invented dealer."""
    _patch_places(monkeypatch, None)
    nd = extras.nearest_dealer_google("Chevrolet", "SP", "São Paulo")
    assert nd["sem_dados"] is True and nd["distancia_km"] is None
    _patch_places(monkeypatch, {"concessionarias": []})
    assert extras.nearest_dealer_google("Chevrolet", "SP", "São Paulo")["sem_dados"] is True


def test_google_fallback_marca_completa_nao_consulta(monkeypatch):
    """A complete-base brand never takes the Places path."""
    monkeypatch.setattr(extras, "_dealer_coverage",
                        lambda: {extras._plain("Ford"): {"brand": "Ford", "completa": "sim"}})
    monkeypatch.setattr(gp, "dealers_near",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("não pode consultar")))
    nd = extras.nearest_dealer_google("Ford", "SP", "São Paulo")
    assert nd["sem_dados"] is True and nd["motivo"] == "base completa"


def _rafael_state():
    stt = copy.deepcopy(DEFAULT_STATE)
    stt["p"].update({"cidade": "São Paulo", "uf": "SP", "corp": ["hatch", "suv"],
                    "cambio": "auto", "parcMax": 2200, "orc": 120000, "renda": 9000,
                    "cash": 20000, "kmMes": 1000, "pessoas": 1})
    stt["u"] = {"tem": False}
    return stt


def _google_cuts(recs, brand):
    return [a for r in recs if r["brand"] == brand
            for a in r["explain"]["adjustments"] if "distância via Google" in a["motivo"]]


def test_recommend_corte_via_google_para_chevrolet(monkeypatch):
    """End to end: Chevrolet (0 stores in the base) with Places answering a
    dealer ~306 km away — every Chevrolet rec in the result set takes the
    distance cut, labelled as Google's, in the same SOFT_CUTS pocket.
    A complete-base brand (Hyundai, in his top 3) is never queried."""
    chamadas = []

    def fake(brand, cidade, uf, n=3):
        chamadas.append(brand)
        return {"concessionarias": [_dealer(LONGE)]}

    monkeypatch.setattr(gp, "dealers_near", fake)
    recs = pricing.recommend(_rafael_state())
    cuts = _google_cuts(recs, "Chevrolet")
    # the cut fires on every Chevrolet rec; at the bottom of the score
    # curve its rounded cost can be 0 (the golden suite documents the
    # same for the stored path), but it never ADDS points and it costs
    # real points on the cars that matter
    assert cuts and any(a["pontos"] < 0 for a in cuts) and all(a["pontos"] <= 0 for a in cuts), \
        "o demérito via Google não disparou"
    assert any("306" in a["motivo"] or "km" in a["motivo"] for a in cuts)
    assert "Hyundai" not in chamadas and "Ford" not in chamadas  # complete bases never queried
    assert "Chevrolet" in chamadas


def test_recommend_google_perto_sem_corte(monkeypatch):
    monkeypatch.setattr(gp, "dealers_near",
                        lambda brand, cidade, uf, n=3: {"concessionarias": [_dealer(PERTO)]})
    recs = pricing.recommend(_rafael_state())
    assert _google_cuts(recs, "Chevrolet") == []  # ~10 km: factor 1.0, no cut


def test_recommend_google_falha_mantem_comportamento(monkeypatch):
    monkeypatch.setattr(gp, "dealers_near", lambda brand, cidade, uf, n=3: None)
    recs = pricing.recommend(_rafael_state())
    assert _google_cuts(recs, "Chevrolet") == []
    assert not any("concessionária" in a["motivo"] for r in recs if r["brand"] == "Chevrolet"
                   for a in r["explain"]["adjustments"])


# ---------- item 4: per-UF display reconciled with the store base ----------

def test_rede_fiat_mg_vem_da_base_de_lojas():
    """Camila's defect: the legacy list had no Fiat row for MG and read
    "0 pontos"; the store base has 55 Fiat stores in MG."""
    n = extras.network("Fiat", "MG", "Belo Horizonte")
    assert n["uf"]["pontos"] == 55 and n["uf"]["origem"] == "lojas"
    assert n["uf"]["na_cidade"] is True and "Belo Horizonte" in n["uf"]["cidades"]


def test_rede_byd_mantem_contagem_legada_verificada():
    """Rodada 40 flipped this round-20 pin: BYD's base was partial
    (201 of 252) and the per-UF display kept the legacy verified count
    (MG 27). With the full locator traversal of 2026-12-22 the base is
    complete (258), so the per-UF display now derives from the store
    base itself — MG has 27 stores in the new base, origem "lojas"."""
    n = extras.network("BYD", "MG", "Belo Horizonte")
    assert n["uf"]["pontos"] == 27 and n["uf"].get("origem") == "lojas"


def test_rede_zero_falso_suprimido_para_base_parcial(monkeypatch):
    """A partial brand with a legacy ZERO but stores present in the base:
    the uf block is suppressed instead of reading "no store in the state".
    A legacy count that exists stands."""
    real_rows = extras._rows
    legacy = [{"brand": "Marca", "uf": "SP", "points": "0", "cities": "",
               "date": "2026-06", "source_url": "https://example.com"}]
    monkeypatch.setattr(extras, "_rows",
                        lambda name: legacy if name == "dealer_network_uf.csv" else real_rows(name))
    store = {"brand": "Marca", "loja": "Loja", "endereco": "Rua, 1", "cidade": "São Paulo",
             "uf": "SP", "lat": "-23.5505", "lng": "-46.5350", "tipo": "vendas",
             "fonte": "https://example.com", "data": "2026-12"}
    monkeypatch.setattr(extras, "_dealer_stores", lambda: [store])
    monkeypatch.setattr(extras, "_dealer_coverage",
                        lambda: {extras._plain("Marca"): {"brand": "Marca", "completa": "nao"}})
    monkeypatch.setattr(extras, "_municipios_coord", lambda: {("SP", "sao paulo"): SP})
    assert extras.network("Marca", "SP", "São Paulo")["uf"] is None  # the false zero is gone
    legacy[0] = {**legacy[0], "points": "3", "cities": "São Paulo"}
    n = extras.network("Marca", "SP", "São Paulo")
    assert n["uf"]["pontos"] == 3  # a real legacy count stands for partial brands


# ---------- item 6: tie-break line ----------

def test_empate_no_topo_ganha_explicacao():
    """Every local persona whose #1/#2 tie at the top (and whose lead the
    round-17 line did not already explain) carries the tie-break line —
    including the tie Paulo's promotion creates. Local ties today:
    Camila, Valdir, Sônia, Paulo."""
    from test_golden_personas import CHOSEN, C, F, PROF, TRADE
    from app.main import simulate
    empataram = []
    with TestClient(app):
        for slug in ("camila", "valdir", "sonia", "paulo", "anderson"):
            r = simulate({"p": PROF[slug], "car": CHOSEN.get(slug), "u": TRADE[slug],
                          "f": F, "c": C, "q": None, "comparar": []})
            t, s = r["recs"][0], r["recs"][1]
            if t["score"] != s["score"]:
                continue
            empataram.append(slug)
            summ = t["explain"]["summary"]
            assert "Empata em" in summ or "Fica em 1º" in summ, (slug, summ)
    assert empataram, "nenhuma persona empatou no fixture — o teste ficou vazio"
