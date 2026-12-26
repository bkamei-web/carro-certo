"""Round-17 phase E (items 8 and 11): Yuan Plus investigated; 20% income alert;
MT dealer network; PcD R$ 120 mil ceiling stated once.

States are the round-14 persona payloads (rodada14_run.py). The local test DB is
the synthetic bootstrap, so absolute live numbers differ — the tests assert the
mechanism and the relations, not live prices. Local-vs-live divergences that
matter here:
* Yuan Plus: local depreciation is the catalog estimate (19%/a, no measured
  rate in the synthetic DB) against 15,6%/a measured in 54 ads live, so the
  local position (36th) is deeper than live (28th); the PBEV figures and the
  "still out of the top 8" relation are what is pinned.
* Josefa: the local synthetic Gol 2016 values less than live, so her HB20
  Comfort 72x runs higher locally (R$ 1.647–1.818 across bootstrap draws,
  25–28% of income) than live (48x R$ 1.360, 21%); the warning text is
  asserted against the card's own numbers, not pinned reais.
* Sônia: local #1 is the T-Cross Sense (live #1 Onix Turbo AT); only the
  ceiling count and the warned card are asserted, not the ranking.
"""
import os
import tempfile

# Like tests/test_round15_push_b.py: safe to run on its own — never write into the repo's dev DB.
os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ["CARROCERTO_ADMIN_TOKEN"] = "test-token"

import pytest
from fastapi.testclient import TestClient

from app.main import app, simulate
from app import pricing
from app import extras

PR = {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3, "avaliacoes": 3}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _p(**kw):
    d = {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital",
         "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": [],
         "cambio": "auto", "comb": "indif", "recarga": False, "pr": dict(PR),
         "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38, "garagem": True,
         "app": False, "bonus": None}
    d.update(kw)
    return d


def _u(fam, ano, km, saldo=0):
    return {"tem": True, "family_id": fam, "ano": ano, "km": km, "estado": "bom", "dono": False, "rev": False,
            "hist": "nenhum", "saldo": saldo, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}


_U_NONE = {"tem": False, "family_id": None, "ano": None, "km": None, "estado": "bom", "dono": False, "rev": False,
           "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None, "debitos": 0, "verificado": False, "roubo": False}

_F = {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None, "promoPrazo": None,
      "promoEnt": None, "cdi": None, "tarifas": 1200, "escolha": None}
_C = {"gas": None, "eta": None, "die": None, "kwh": 0.95, "kwh_pub": 2.0, "emplac": 950, "anos": 4,
      "ipva": None, "seg": 0, "assinatura": 0}


def _sim(prof, trade, car=None):
    return simulate({"p": prof, "car": car, "u": trade, "f": dict(_F), "c": dict(_C), "q": None, "comparar": []})


def _marcos():
    return _p(cidade="Brasília", uf="DF", corp=["suv", "suvm", "sedan", "hatch"], comb="eletrificado",
              recarga=True, orc=260000, parcMax=5000, renda=38000, cash=80000, idade=45)


def _josefa():
    return _p(cidade="Caruaru", uf="PE", reg="interior", pessoas=5, corp=["hatch"], cambio="manual",
              orc=90000, parcMax=1400, renda=6500, cash=8000, idade=45)


def _sonia():
    return _p(cidade="Belo Horizonte", uf="MG", uso="cidade", pessoas=2, corp=["hatch", "suv"],
              pcd=True, orc=120000, parcMax=2500, renda=9000, cash=20000, idade=44)


def _valdir():
    return _p(comprador="rural", vd=23, cidade="Sorriso", uf="MT", reg="interior", uso="terra", kmMes=4000,
              corp=["picapem"], comb="diesel", orc=330000, parcMax=6000, renda=45000, cash=100000, idade=51)


def _rec(resp, rid):
    return next(r for r in resp["recs"] if r["id"] == rid)


# ---------------- item 8: Yuan Plus investigated ----------------
# The 2027 line is AWD-only at R$ 269.990 (BYD Brasil, ficha oficial,
# revisada 09/07/2026; Mobiauto, preços de nov/2026) — the catalog price is
# right and there is no cheaper entry version to add. The drags are real:
# 15,6%/a measured in 54 ads live (FIPE cross-check: AWD R$ 269.990 ->
# R$ 237.541 in 7 meses ~= 14,8%/a) and R$ 6.279/mês live. What WAS wrong in
# the catalog: range 250 km and 14,5 kWh/100 km — the official Inmetro PBEV
# figures are 378 km and 0,58 MJ/km = 16,1 kWh/100 km (BYD ficha oficial;
# tabela PBEV 2026, atualizada 14/08/2026). The fix corrects the data; it
# does not push the car up (energy +~R$ 28/mês, range does not score for a
# buyer with home charging).

def test_yuan_plus_pbev_figures(client):
    c = pricing.car_by_id("byd-yuanplus-awd")
    assert c["price"] == 269990  # the price was right; the fix touches only range/consumption
    assert c["kwh_100km"] == 16.1
    assert c["ev_range_km"] == 378


def test_yuan_plus_still_out_of_top_8(client):
    resp = _sim(_marcos(), _u("hy-tucson", 2020, 60000))
    pos = next(i + 1 for i, r in enumerate(resp["recs"]) if r["id"] == "byd-yuanplus-awd")
    yp = _rec(resp, "byd-yuanplus-awd")
    assert yp["ev_range_km"] == 378 and yp["kwh_100km"] == 16.1
    assert pos > 8  # the PBEV fix is data hygiene, not a ranking push
    assert yp["own_month"] > 6000  # the monthly-cost drag is still real


# ---------------- item 11a: 20% income alert ----------------
# Josefa asked for an alert when the installment passes 20% of income; the
# app only cut at 35% of (installment + insurance + IPVA). The alert is a
# WARNING: it never enters the explain adjustments (no score change) and it
# uses the installment she would actually pay (shortest fitting term, else
# 72x, else the 48x estimate).

def test_josefa_20pct_warning(client):
    resp = _sim(_josefa(), _u("vw-gol", 2016, 145000))
    hb20 = _rec(resp, "hy-hb20-comfort")
    # The payable installment is the 72x here (no term fits her R$ 1.400 limit
    # on the synthetic trade-in; live the 48x fits at R$ 1.360 = 21%): the
    # warning must name that installment and its share of her R$ 6.500 income.
    # The absolute reais move with the synthetic bootstrap, so the test reads
    # them off the card itself instead of pinning them.
    warn20 = next(w for w in hb20["warn"] if "acima de 20%" in w)
    assert warn20 == (f"A parcela de R$ {hb20['parc_72x']:,.0f}".replace(",", ".")
                      + f" é {hb20['parc_72x'] / 6500:.0%} da sua renda — acima de 20%")


def test_20pct_warning_is_warn_only(client):
    resp = _sim(_josefa(), _u("vw-gol", 2016, 145000))
    hb20 = _rec(resp, "hy-hb20-comfort")
    assert not any("20%" in a["motivo"] for a in hb20["explain"]["adjustments"])
    assert resp["recs"][0]["id"] == "rn-kwid-zen"  # her local #1 is unchanged


def test_no_warning_when_parcel_is_small(client):
    resp = _sim(_p(cidade="Belo Horizonte", uf="MG", uso="cidade", kmMes=1200, pessoas=3,
                   corp=["suv"], orc=165000, parcMax=2800, renda=16000, cash=30000, idade=38),
                _u("hy-hb20", 2020, 70000))
    top = resp["recs"][0]
    assert not any("20%" in w for w in top["warn"])


# ---------------- item 11c: PcD ceiling stated once ----------------
# Round 16: "R$ 120 mil" appeared 101 times in Sônia's response — the same
# warning on 99 cards, plus once in the pcd_guia and once in costs.ipva_regra.
# (Round 37: the count of cards above the ceiling went to 106; round 42
# removed 8 of those versions from the catalog, so it is 98 — see below.)
# Now the reason is stated once, on the highest-ranked car above the ceiling;
# every affected card still flags the loss with its selo and pcd.icms field.

def test_sonia_teto_stated_once(client):
    resp = _sim(_sonia(), _U_NONE)
    warned = [(i + 1, r) for i, r in enumerate(resp["recs"]) if any("120 mil" in w for w in r["warn"])]
    assert len(warned) == 1
    pos, rec = warned[0]
    assert rec["pcd"]["elegivel"] and rec["pcd"]["icms"] == "nao"
    assert "Passa do teto de R$ 120 mil do ICMS para PcD" in rec["warn"][-1]
    first_above = next(i + 1 for i, r in enumerate(resp["recs"])
                       if (r.get("pcd") or {}).get("elegivel") and (r.get("pcd") or {}).get("icms") == "nao")
    assert pos == first_above  # the highest-ranked car above the ceiling carries it
    import json as _json
    assert _json.dumps(resp["recs"], ensure_ascii=False).count("120 mil") == 1
    assert _json.dumps(resp.get("pcd_guia"), ensure_ascii=False).count("120 mil") == 1


def test_sonia_cards_still_flag_the_loss(client):
    resp = _sim(_sonia(), _U_NONE)
    above = [r for r in resp["recs"] if (r.get("pcd") or {}).get("elegivel")
             and (r.get("pcd") or {}).get("icms") == "nao"]
    # Round 42: 98 (was 106 in round 37) — exactly 8 of the 12 versions the
    # round removed were in this counted set (hb20s-comfortplus, ora03-skin,
    # ora03-gt, sentra-advance, jac-ejs1, tucson-gls, oroch-pro,
    # oroch-intense), verified id by id against the pre-round response.
    assert len(above) == 98
    assert all("Isenção PcD só de IPI (estimativa)" in r["selos"] for r in above)


# ---------------- item 11b: MT dealer network ----------------
# Ford MT 5: Disbrava Cuiabá (Av. Fernando Corrêa da Costa 3010), Sinop,
# Tangará da Serra + Fancar Rondonópolis, Primavera do Leste
# (disbravaford.com.br, ford.fancar.com.br, dez/2026). Toyota MT 15 in 14
# cities: Canopus ×7, Kampai ×1 (Cuiabá), Rodobens ×7
# (toyotacanopus.com.br, mt.kampaitoyota.com.br,
# automoveistoyota.rodobens.com.br, dez/2026).

def test_mt_network_ford(client):
    uf = extras.network("Ford", "MT", "Sorriso")["uf"]
    # Round 20, item 4 — documented exception: for complete-base brands the
    # per-UF count is derived from data/dealer_stores.csv. Ford MT is 6 in
    # the base (the locator data), not 5 — and the base HAS a Ford point in
    # Sorriso (Disbrava, the same store the nearest-dealership rule shows
    # Valdir at 3 km), so na_cidade flips to True: the legacy release list
    # was missing it.
    assert uf["pontos"] == 6
    assert uf["cidades"] == ["Cuiabá", "Primavera do Leste", "Rondonópolis", "Sinop", "Sorriso", "Tangará da Serra"]
    assert uf["na_cidade"] is True  # round 20: Sorriso has a Ford point in the store base


def test_mt_network_toyota(client):
    uf = extras.network("Toyota", "MT", "Sorriso")["uf"]
    assert uf["pontos"] == 15
    assert len(uf["cidades"]) == 14  # Cuiabá has 2 points (Kampai + Canopus)
    assert "Sorriso" in uf["cidades"]
    assert uf["na_cidade"] is True  # Rodobens Toyota in Sorriso


def test_valdir_comprar_sp_mt(client):
    resp = _sim(_valdir(), _u("tyt-hilux", 2019, 165000))
    local = {m["marca"]: m for m in resp["comprar_sp"]["local"]}
    assert local["Ford"]["pontos_uf"] == 6  # round 20, item 4: store base, was 5 in the legacy list
    assert local["Toyota"]["pontos_uf"] == 15
    assert local["Toyota"]["na_cidade"] is True
    assert resp["rede"]["Ford"]["uf"]["pontos"] == 6  # round 20, item 4: store base
    assert resp["rede"]["Toyota"]["uf"]["pontos"] == 15
