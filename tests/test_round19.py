"""Round-19 unit tests: the "Cabe no bolso" trigger/filters (item 3) and the
tier rule calibration (item 6), on fabricated recs.

Why fabricated recs: the golden fixture's offline rates are higher than
live, so Rafael's local ranking has NO other-body car fitting his limit —
the section legitimately stays hidden there (pinned in the golden suite),
while live it fires (tests/test_live_anchor.py). The LOGIC — trigger,
hard-requirement filters, band choice, anchor guard — is pinned here,
deterministically. Rec ids are real catalog ids because the fleet-version
filter reads the catalog version through pricing.car_by_id.
"""
import os
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import _cabe_no_bolso, _tier_promote, app


@pytest.fixture(scope="module", autouse=True)
def _boot():
    """Bootstraps the synthetic test DB: the fleet-version filter reads the
    catalog through pricing.car_by_id, which lives in the DB."""
    with TestClient(app):
        yield


def rec(cid, brand, model, body, prazo, parc=1500.0, seats=5, trans="auto",
        fuel="ice", fuel_label="Flex", pcd=None, score=80, price=100000.0,
        own=2500.0, dentro=True):
    return {"id": cid, "brand": brand, "model": model, "version": "",
            "body": body, "prazo_cabe": prazo, "parc_prazo_cabe": parc,
            "seats": seats, "trans": trans, "fuel": fuel, "fuel_label": fuel_label,
            "pcd": pcd, "score": score, "price": price, "preco_efetivo": price,
            "own_month": own, "vd": {}, "dentro_do_perfil": dentro, "selos": []}


def st(**pkw):
    p = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "São Paulo",
         "uf": "SP", "uso": "cidade", "pessoas": 1, "sete_lugares": False,
         "pcd": False, "corp": ["hatch", "suv"], "cambio": "auto", "comb": "indif",
         "orc": 120000, "parcMax": 2200, "preferencia": None}
    p.update(pkw)
    return {"p": p, "u": {"tem": False}}


# ---------- item 3: Cabe no bolso ----------

def _rafael_recs():
    return [
        rec("gm-onix-turbo-at", "Chevrolet", "Onix", "hatch", 72),          # podium 1: fits
        rec("gm-tracker-base", "Chevrolet", "Tracker", "suv", None),        # podium 2: fits nothing
        rec("hy-hb20-limited-tgdi", "Hyundai", "HB20", "hatch", 72),        # podium 3: fits
        rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72, parc=2100.0),  # suggestion
        rec("nis-versa-sense", "Nissan", "Versa", "sedan", 72),             # fleet version: excluded (PF)
        rec("fiat-cronos-drive", "Fiat", "Cronos", "sedan", 60, trans="manual"),  # manual: excluded (cambio auto)
        rec("fiat-strada-endurance", "Fiat", "Strada", "picape", 72),       # other body, fits: suggestion
    ]


def test_cabe_dispara_para_rafael_com_sugestoes_que_cabem():
    cb = _cabe_no_bolso(_rafael_recs(), st())
    assert cb, "Rafael-shaped shortlist (2 of 3 fit) must fire"
    ids = [s["id"] for s in cb["sugestoes"]]
    assert ids == ["gm-onixplus-lt", "fiat-strada-endurance"], ids  # ranking order, filters applied
    for s in cb["sugestoes"]:
        assert s["prazo_cabe"] is not None
        assert "Cabe no seu limite" in s["cabe_texto"]


def test_cabe_sugestao_exibe_a_nota_da_admissao():
    """Round 21, item B — Rafael's live Onix Plus LT scored 35 WITH the
    body-type cut and was admitted at 58 WITHOUT it (the round-20 floor),
    yet its card showed 35 / "Pouco indicado para você" — the label the
    floor exists to keep out of this section. The suggestion now carries
    display-only fields on the admission basis; the rec's own score and
    fit_label do not move."""
    recs = _rafael_recs()
    sug = recs[3]  # gm-onixplus-lt, the sedan suggestion
    sug["score"] = 35
    sug["fit_label"] = "Pouco indicado para você"
    sug["explain"] = {"adjustments": [
        {"pontos": -23, "motivo": "É sedã, fora dos tipos que você pediu (hatch, SUV compacto)"},
        {"pontos": -5, "motivo": "outro corte qualquer"}]}
    cb = _cabe_no_bolso(recs, st())
    assert cb
    s = next(x for x in cb["sugestoes"] if x["id"] == "gm-onixplus-lt")
    assert s["nota_exibida"] == 58 and s["fit_exibido"] == "Combina em parte"
    assert s["score"] == 35 and s["fit_label"] == "Pouco indicado para você"  # untouched
    assert "já desconsidera" in cb["texto"]  # the section text matches the card


def test_cabe_nao_dispara_quando_o_podio_cabe():
    recs = _rafael_recs()
    recs[1] = rec("gm-tracker-base", "Chevrolet", "Tracker", "suv", 60)  # now 3 of 3 fit
    assert _cabe_no_bolso(recs, st()) is None


def test_cabe_respeita_sete_lugares():
    recs = _rafael_recs() + [rec("gm-spin-premier", "Chevrolet", "Spin", "minivan", 72, seats=7)]
    cb = _cabe_no_bolso(recs, st(sete_lugares=True, pessoas=7))
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["gm-spin-premier"]  # 5-seat suggestions excluded


def test_cabe_respeita_pcd():
    recs = _rafael_recs()
    recs[3] = rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72, parc=2100.0,
                  pcd={"elegivel": True})
    cb = _cabe_no_bolso(recs, st(pcd=True))
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["gm-onixplus-lt"]  # only the PcD-eligible one


def test_cabe_respeita_combustivel_declarado():
    recs = _rafael_recs() + [rec("byd-dolphin-mini", "BYD", "Dolphin Mini", "hatch", 72)]
    # the Dolphin Mini is a hatch (in corp) — use a sedan EV instead:
    recs[-1] = rec("byd-seal", "BYD", "Seal", "sedan", 72, fuel="ev", fuel_label="Elétrico")
    cb = _cabe_no_bolso(recs, st(comb="eletrificado"))
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["byd-seal"]  # flex suggestions excluded


def test_cabe_trabalho_so_sugere_picape():
    recs = [
        rec("tyt-hilux-sr", "Toyota", "Hilux", "picapem", 72),
        rec("ford-ranger-xls", "Ford", "Ranger", "picapem", None),
        rec("gm-onixplus-lt", "Chevrolet", "Onix Plus", "sedan", 72),   # podium, other body: doesn't count
        rec("fiat-strada-endurance", "Fiat", "Strada", "picape", 72),   # work suggestion
        rec("honda-city-ex", "Honda", "City", "sedan", 72),             # excluded: not a pickup
    ]
    cb = _cabe_no_bolso(recs, st(comprador="rural", uso="terra", corp=["picapem"]))
    assert cb
    assert [s["id"] for s in cb["sugestoes"]] == ["fiat-strada-endurance"]


def test_cabe_sem_limite_ou_sem_categoria_nao_dispara():
    assert _cabe_no_bolso(_rafael_recs(), st(parcMax=0)) is None
    assert _cabe_no_bolso(_rafael_recs(), st(corp=[])) is None


# ---------- item 6: tier rule ----------

def _paulo_recs():
    return [
        rec("chery-tiggo7-sport", "Caoa Chery", "Tiggo 7", "suv", 0, score=86,
            price=139990.0, own=3400.0),
        rec("tyt-ccross-xre", "Toyota", "Corolla Cross", "suvm", 0, score=80,
            price=194790.0, own=4183.0),
        rec("tyt-ccross-xrx-hev", "Toyota", "Corolla Cross", "suvm", 0, score=85,
            price=223790.0, own=4492.0, fuel="hev", fuel_label="Híbrido"),
        rec("jeep-compass-sport", "Jeep", "Compass", "suvm", 0, score=75,
            price=199990.0, own=4600.0, dentro=False),  # in the band but fora do perfil: never promoted
    ]


def test_tier_promove_melhor_da_faixa_e_marca_super_oferta():
    recs = _paulo_recs()
    out = _tier_promote(recs, st(comprador="cnpj", orc=240000), {"p": {"orc": 240000}})
    assert out and out["promovido"] == "tyt-ccross-xrx-hev"  # best score in the band, not the closest price
    assert recs[0]["id"] == "tyt-ccross-xrx-hev"
    assert "Na faixa do seu orçamento" in recs[0]["selos"]
    tiggo = next(r for r in recs if r["id"] == "chery-tiggo7-sport")
    assert tiggo["super_oferta"]["economia_mes"] == 4492 - 3400
    assert "Super oferta" in tiggo["super_oferta"]["texto"]


def test_tier_nao_dispara_aos_75_por_cento():
    recs = _paulo_recs()
    recs[0] = rec("tyt-ccross-xrx-hev", "Toyota", "Corolla Cross", "suvm", 0,
                  score=90, price=223790.0, own=4492.0, fuel="hev", fuel_label="Híbrido")
    out = _tier_promote(recs, st(comprador="cnpj", orc=300000), {"p": {"orc": 300000}})
    assert out is None  # Ricardo: 223790/300000 = 75% > 65% trigger
    assert recs[0]["id"] == "tyt-ccross-xrx-hev"
    assert not any(r.get("super_oferta") for r in recs)


def test_tier_nao_desbanca_a_ancora_do_comprador():
    recs = _paulo_recs()
    recs[0] = rec("byd-king-gl", "BYD", "King", "sedan", 0, score=83,
                  price=147990.0, own=3900.0, fuel="phev", fuel_label="Híbrido plug-in")
    s = st(orc=260000, preferencia="byd-king-gl", comb="eletrificado")
    out = _tier_promote(recs, s, {"p": {"orc": 260000}})
    assert out is None  # Marcos: #1 at 57% of the tier, but it IS his anchor
    assert recs[0]["id"] == "byd-king-gl"


def test_tier_exige_orcamento_declarado():
    recs = _paulo_recs()
    out = _tier_promote(recs, st(comprador="cnpj", orc=240000), {"p": {}})
    assert out is None  # no declared budget in the raw request: the neutral default never fires


def test_tier_sem_candidato_na_faixa_nao_dispara():
    recs = _paulo_recs()[:1] + [rec("gm-onix-turbo-at", "Chevrolet", "Onix", "hatch", 0,
                                    score=70, price=111990.0, own=2900.0)]
    out = _tier_promote(recs, st(comprador="cnpj", orc=240000), {"p": {"orc": 240000}})
    assert out is None
    assert recs[0]["id"] == "chery-tiggo7-sport"
