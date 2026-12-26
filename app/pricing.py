"""New-car side: recommendation, fuel, insurance, credit, total cost of ownership, dealer quotes."""
from __future__ import annotations
import re
import csv
import json
import math
from functools import lru_cache
from statistics import median
from datetime import date
from . import db
from .config import IPVA, IPVA_TIERS, INS_UF, IOF_FIXED, IOF_DAILY, REF_YEAR, DEFAULT_FINANCE, DATA_DIR, DEFAULT_PRICES

NEWCOMERS = {"Leapmotor", "GAC", "Zeekr", "Geely", "Omoda", "Jaecoo", "JAC"}
BODY = {"hatch": "Hatch", "sedan": "Sedã", "suv": "SUV compacto", "suvm": "SUV médio", "suvg": "SUV grande / 7 lugares",
        "picape": "Picape compacta", "picapem": "Picape média", "minivan": "Minivan / 7 lugares"}
FUEL = {"ice": "Combustão", "mhev": "Híbrido leve", "hev": "Híbrido", "phev": "Híbrido plug-in", "ev": "Elétrico", "diesel": "Diesel"}


@lru_cache(maxsize=1)
def _measured_resale():
    """Annual value loss from press studies: the newest model year studied against the price paid new, averaged with the
    12-month FIPE change of the same model year when the same source reports it (data/resale_measured.csv)."""
    out, rows = {}, []
    p = DATA_DIR / "resale_measured.csv"
    if not p.exists():
        return out
    for r in csv.DictReader(open(p, encoding="utf-8")):
        try:
            ret, months, newp = float(r["retention_pct"]) / 100, float(r["months"] or 0), float(r["new_price"] or 0)
        except ValueError:
            continue
        if months < 12:
            continue
        rows.append({"brand": r["brand"].lower(), "model": r["model"].split(" (")[0].lower(), "year": r["model_year"] or "",
                     "rate": 1 - ret ** (12 / months), "months": months, "ret": ret, "newp": newp, "fonte": r["source_url"],
                     "nome": r["model"], "date": r["source_date"]})
    keys = {}
    for r in rows:
        for key in {r["model"], " ".join(r["model"].split()[:2])}:  # "haval h6 hev2" also counts for "haval h6"
            keys.setdefault((r["brand"], key), []).append(r)
    for k, rs in keys.items():
        exact = [r for r in rs if r["model"] == k[1]]
        rs = exact or rs
        base = [r for r in rs if r["newp"]]
        if not base:
            continue
        year = max(r["year"] for r in base)  # the newest model year studied (blank = older study)
        sel = [r for r in base if r["year"] == year] + [r for r in rs if not r["newp"] and r["year"] == year and year]
        b = max((r for r in base if r["year"] == year), key=lambda r: r["months"])
        out[k] = {"rate": sum(r["rate"] for r in sel) / len(sel), "months": b["months"], "ret": b["ret"], "fonte": b["fonte"],
                  "exact": bool(exact), "nome": b["nome"], "n": len(sel)}
    return out


@lru_cache(maxsize=1)
def _seven_seats():
    """Trunk with all seats up and who fits in the third row, from press tests (data/seven_seats.csv)."""
    import csv
    out = {}
    try:
        with open(DATA_DIR / "seven_seats.csv", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                out[r["id"]] = {"trunk7": int(r["trunk_l_with_7_seats"]) if (r.get("trunk_l_with_7_seats") or "").isdigit() else None,
                                "third_row": r.get("third_row") or None}
    except FileNotFoundError:
        pass
    return out


@lru_cache(maxsize=1)
def catalog() -> tuple:
    """Catalog versions. Where an approved Inmetro PBEV row exists, its official consumption replaces the estimate
    (consumption_source = 'inmetro_pbev'); where an official spec sheet was read, its power, trunk/bed and seats replace
    the estimates and the full sheet is in c['spec']. Clear this cache after importing PBEV rows or spec sheets."""
    with db.session() as con:
        rows = [dict(r) for r in con.execute("SELECT * FROM catalog_versions ORDER BY brand, model, price")]
    # Round 42 (catalog hygiene): versions marked 'discontinued' (model out
    # of production/import — audit 2026-12-23) or 'suspended' (JAC E-JS1:
    # formally on sale but the SHC network collapsed; Breno's call, returns
    # when stock/network is back) stay in the table — used-car families and
    # valuations keep working — but are never offered as a buyable new car.
    # Every new-car surface (simulate, /api/catalog, /api/catalogo, specs,
    # the agent) funnels through here.
    rows = [r for r in rows if (r.get("status") or "") not in ("discontinued", "suspended")]
    try:
        from .reviews.importers import pbev_overrides
        ov = pbev_overrides()
    except Exception:  # never let a review table problem take the catalog down
        ov = {}
    try:
        from .specs.store import specs_for_all
        specs = specs_for_all()
    except Exception:
        specs = {}
    try:  # resale measured in real used-car listings replaces the catalog estimate
        from .valuation import depreciation
        from .valuation.ingest import FamilyResolver
        dep = depreciation.measured()
        with db.session() as con:
            res = FamilyResolver(con)
    except Exception:
        dep, res = {}, None
    seven = _seven_seats()
    fam_fuels = {}  # a listings family mixes engines (Tiggo 7 flex and Tiggo 7 PHEV): its resale only fits the majority engine
    if res and dep:
        for c in rows:
            f_ = res.resolve(c["brand"], c["model"])
            if f_:
                fam_fuels.setdefault(f_, set()).add("elet" if c["fuel"] in ("hev", "phev", "ev") else "comb")
    for c in rows:
        c["dep_source"], c["dep_n"] = "estimativa", 0
        fid = res.resolve(c["brand"], c["model"]) if (res and dep) else None
        if fid in dep and c["fuel"] in ("hev", "phev", "ev") and len(fam_fuels.get(fid, ())) > 1:
            fid = None  # ads of the combustion versions say little about the electrified one
        if fid in dep:
            c["dep_rate"], c["dep_source"], c["dep_n"] = dep[fid]["dep_rate"], "anuncios", dep[fid]["n"]
        else:
            ms = _measured_resale()
            vw = c["version"].lower().split()
            m_ = next((ms[(c["brand"].lower(), f"{c['model'].lower()} {' '.join(vw[:i])}")] for i in (2, 1)
                       if (c["brand"].lower(), f"{c['model'].lower()} {' '.join(vw[:i])}") in ms), None) or ms.get((c["brand"].lower(), c["model"].lower()))
            if m_ and not m_["exact"]:  # a sibling's study only counts for the same kind of engine
                nm = m_["nome"].lower()
                kind = "phev" if "phev" in nm or "dm-i" in nm else "hev" if "hev" in nm or "hybrid" in nm else "ev" if " ev" in nm else None
                if kind and kind != c["fuel"]:
                    m_ = None
            if m_:  # press studies of FIPE value against the price paid new: blended with the estimate (one study is one study)
                c["dep_rate"], c["dep_source"], c["dep_n"] = round((c["dep_rate"] + m_["rate"]) / 2, 3), "estudo", 0
                c["dep_study"] = m_
        sp = specs.get(c["id"], {})
        c["spec"] = sp
        c["spec_fields_official"] = sorted(sp)
        # official sheet values replace the catalog's estimates for the attributes the score uses
        if sp.get("hp"):
            c["hp"] = int(round(sp["hp"]["value"]))
        cargo_key = "cargo_l" if c["body"] in ("picape", "picapem") else "trunk_l"
        if sp.get(cargo_key):
            v_ = sp[cargo_key]["value"]
            if c["trunk_l"] and not (0.6 <= v_ / c["trunk_l"] <= 1.5):  # e.g. 889 L for a 475 L trunk: seats folded or another body
                c["spec"] = {k: v for k, v in sp.items() if k != cargo_key}
            else:
                c["trunk_l"] = int(round(v_))
        if sp.get("seats"):
            c["seats"] = int(sp["seats"]["value"])
        s7 = seven.get(c["id"])
        c["trunk7_l"], c["third_row"] = (s7["trunk7"], s7["third_row"]) if s7 else (None, None)
        o = ov.get(c["id"])
        c["consumption_source"] = "estimate"
        if not o:
            continue
        if c["fuel"] == "ev" and o["kwh_100km"]:
            c["kwh_100km"], c["ev_range_km"] = o["kwh_100km"], o["ev_range_km"] or c["ev_range_km"]
        elif c["fuel"] != "ev" and o["kml_city"] and o["kml_hwy"]:
            c["kml_city"], c["kml_hwy"] = o["kml_city"], o["kml_hwy"]
        else:
            continue
        c["consumption_source"] = "inmetro_pbev"
        c["consumption_ref"] = o["table_ref"]
    return tuple(rows)


def car_by_id(cid):
    return next((c for c in catalog() if c["id"] == cid), None)


# crash tests that may not describe the car sold here (press reports on the tested unit)
SAFETY_CAVEAT = {("Toyota", "Yaris Cross"): "a unidade testada foi feita na Tailândia; a versão brasileira tem o pacote Toyota Safety Sense "
                                          "de série, e o Latin NCAP não disse se o resultado vale para ela"}


def _pct1(x):
    """11,5% instead of 12%: a level comparison needs the decimal that separates the car from the typical rival."""
    return f"{x * 100:.1f}%".replace(".", ",").replace(",0%", "%")


def fuel_label(c):
    if "só etanol" in c.get("version", "").lower():
        return "Só etanol"
    if c["fuel"] in ("ice", "mhev", "hev"):
        return FUEL[c["fuel"]] + (" flex" if c["flex"] else "")
    return FUEL[c["fuel"]]


# ---------------- running costs ----------------
def fuel_cost(c, p, prices):
    # Round 23 (F2): the flex branch divides eta by gas; a gasoline price of
    # zero (or less, or missing) from any caller means "not informed" and
    # falls back to the reference price instead of dividing by zero.
    # /api/simulate already resolves this against the state's ANP average;
    # this guard keeps the function total for every other caller.
    if not (isinstance(prices.get("gas"), (int, float)) and prices["gas"] > 0):
        prices = {**prices, "gas": DEFAULT_PRICES["gas"]}
    w = {"cidade": .8, "misto": .5, "estrada": .2, "terra": .5}[p["uso"]]
    kml = 1 / (w / c["kml_city"] + (1 - w) / c["kml_hwy"]) if c["kml_city"] else 0
    if c["fuel"] == "ev":
        pr = prices["kwh"] if p["recarga"] else prices["kwh_pub"]  # no home charging: every kWh at public chargers
        return {"rs_km": c["kwh_100km"] / 100 * pr * 1.1, "label": f"{c['kwh_100km']:.1f} kWh/100 km".replace(".", ","),
                "source": "recarga em casa" if p["recarga"] else "recarga majoritariamente pública"}
    if c["fuel"] == "phev":
        trips = {"cidade": 1.0, "misto": .85, "estrada": .55, "terra": .8}[p["uso"]]  # long trips run past the battery
        share = min(.85, c["ev_range_km"] * 22 * .8 * trips / max(1, p["kmMes"])) if p["recarga"] else .1
        rs = share * c["kwh_100km"] / 100 * 1.1 * (prices["kwh"] if p["recarga"] else prices["kwh_pub"]) + (1 - share) * prices["gas"] / kml
        return {"rs_km": rs, "label": f"{kml:.1f} km/l + {int(c['ev_range_km'])} km elétricos".replace(".", ","),
                "source": f"{round(share * 100)}% dos km na tomada"}
    if c["fuel"] == "diesel":
        return {"rs_km": prices["die"] / kml, "label": f"{kml:.1f} km/l diesel".replace(".", ","), "source": "diesel"}
    g = prices["gas"] / kml
    if "só etanol" in c.get("version", "").lower():  # ethanol-only engine (Onix ECO): no choice at the pump
        return {"rs_km": prices["eta"] / (kml * .7), "label": f"{kml * .7:.1f} km/l etanol".replace(".", ","), "source": "motor só a etanol"}
    if c["flex"]:
        e = prices["eta"] / (kml * .7)
        ratio = prices["eta"] / prices["gas"]
        if e < g:
            return {"rs_km": e, "label": f"{kml * .7:.1f} km/l etanol".replace(".", ","), "source": f"etanol compensa ({ratio:.0%} da gasolina)"}
    return {"rs_km": g, "label": f"{kml:.1f} km/l gasolina".replace(".", ","), "source": "gasolina"}


def insurance(c, value, p):
    ag = 1.55 if p["idade"] <= 25 else 1.2 if p["idade"] <= 30 else .95 if p["idade"] <= 60 else 1.08
    uf = INS_UF[p["uf"]] * (1.1 if p["reg"] == "capital" else .88)
    g = .9 if p["garagem"] else 1.15
    a = 1.45 if p["app"] else 1
    b = 1.12 if (p.get("bonus") or 0) == 0 else 1 - min(10, p.get("bonus") or 0) * .03  # first policy, no history: insurers charge more
    ev = 1.08 if c["fuel"] in ("ev", "phev") else 1.0  # battery/parts repair cost
    border = p["uf"] in ("MT", "MS", "RO", "AC", "PR") and c["fuel"] == "diesel"
    fr = (1.3 if c["body"] == "picapem" else 1.15 if c["body"] == "picape" else 1.0) if border else 1.0  # border theft
    v = max(1500, value * .031 * ag * uf * g * a * b * c["ins_factor"] * ev * fr)
    return {"annual": v, "low": v * .8, "high": v * 1.25, "deductible": value * .055,
            "factors": [["Idade do condutor", ag], [f"Região ({p['uf']}, {'capital/RM' if p['reg'] == 'capital' else 'interior'})", uf],
                        ["Garagem em casa" if p["garagem"] else "Sem garagem (carro na rua)", g], ["Uso para aplicativo", a], [f"Classe de bônus {p['bonus']}" + ((" (no CNPJ o seguro começa sem bônus; o do sócio pode não passar)" if p.get("comprador") in ("cnpj", "rural")
                                                                       else " (primeiro seguro, sem histórico)") if not p.get("bonus") else ""), b],
                        ["Risco do modelo (roubo/peças)", c["ins_factor"]], ["Bateria e reparo de eletrificado", ev],
                        ["Picape diesel visada em estado de fronteira", fr]]}


_IPVA_ELET = None


def _ipva_elet():
    global _IPVA_ELET
    if _IPVA_ELET is None:
        try:
            _IPVA_ELET = json.loads((DATA_DIR / "ipva_eletrificados.json").read_text())
        except Exception:
            _IPVA_ELET = {}
    return _IPVA_ELET


def _ipva_rs_desconto(st):
    """Bom Motorista + Bom Cidadão discount on the RS IPVA (SEFAZ-RS, Nota Fiscal Gaúcha):
    Bom Motorista 15% (3 years without fines), 10% (2), 5% (1); Bom Cidadão 5% (150+ notes
    in the counting period), 3% (100-149), 1% (51-99); combined capped at 20%. Only when
    the buyer declares the eligibility — without it the full rate applies. Returns
    (discount, explanation) or (0.0, None). "3 ou mais anos" counts as 3; values may
    arrive as strings from the wizard, so both fields are coerced to int."""
    if (st.get("p") or {}).get("uf") != "RS":
        return 0.0, None
    p = st["p"]
    try:
        anos = int(p.get("bom_motorista_anos")) if p.get("bom_motorista_anos") is not None else None
    except (TypeError, ValueError):
        anos = None
    bm = .15 if anos is not None and anos >= 3 else .10 if anos == 2 else .05 if anos == 1 else 0
    try:
        notas = int(p.get("nfg_notas")) if p.get("nfg_notas") is not None else None
    except (TypeError, ValueError):
        notas = None
    bc = .05 if notas is not None and notas >= 150 else .03 if notas is not None and notas >= 100 else \
         .01 if notas is not None and notas >= 51 else 0
    total = min(.20, bm + bc)
    if total <= 0:
        return 0.0, None
    parts = []
    if bm:
        parts.append(f"Bom Motorista {bm:.0%}")
    if bc:
        parts.append(f"Bom Cidadão {bc:.0%}")
    return total, " + ".join(parts) + f": desconto de {total:.0%} no IPVA"


def ipva_rs_info(st, c=None):
    """The RS IPVA discount as its own block in the /api/simulate response (round 15, item 2):
    the applied discount when the buyer declared Bom Motorista / Bom Cidadão, and — when
    nothing was declared — the explanation that they may qualify for up to 20% off and
    what to declare (the wizard fields exist in web/index.html, shown only when UF=RS).
    Returns None outside RS. The full rate and the applied rate are both shown so the
    buyer sees what the discount is worth."""
    if (st.get("p") or {}).get("uf") != "RS":
        return None
    base = _ipva_info_base(st, c)
    desc, expl = _ipva_rs_desconto(st)
    out = {"uf": "RS", "aliquota_cheia": base["aliquota"],
           "aliquota_aplicada": round(base["aliquota"] * (1 - desc), 3),
           "desconto_pct": round(desc * 100, 1), "detalhe": expl, "pode_ter_direito": None}
    if base["regra"] == "informada por você":
        out["detalhe"] = ("Alíquota informada por você: ela já é o que você paga, "
                          "então o desconto não é aplicado de novo.")
        return out
    if not desc:
        out["pode_ter_direito"] = ("Você pode ter direito a até 20% de desconto no IPVA do RS: até 15% pelo Bom Motorista "
                                   "(3 anos sem multa; 10% com 2 anos, 5% com 1 ano) e até 5% pelo Bom Cidadão "
                                   "(150 ou mais notas fiscais gaúchas com CPF no ano; 3% com 100 a 149, 1% com 51 a 99). "
                                   "Informe os anos sem multa e o número de notas no passo Seguro e custos para o plano "
                                   "aplicar o desconto (estimativa, SEFAZ-RS).")
    return out


def ipva_info(st, c=None) -> dict:
    """IPVA rate for this car in the buyer's state: electric and hybrid rules differ by state (data/ipva_eletrificados.json)."""
    info = _ipva_info_base(st, c)
    if info["regra"] == "informada por você":
        return info  # the buyer typed the rate they pay: it already includes any discount
    desc, expl = _ipva_rs_desconto(st)
    if not desc:
        return info
    return {"aliquota": round(info["aliquota"] * (1 - desc), 3),
            "regra": info["regra"] + f". {expl} (estimativa, SEFAZ-RS)"}


def _ipva_info_base(st, c=None) -> dict:
    uf = st["p"]["uf"]
    if st["c"].get("ipva") is not None and (c is None or c["id"] == st.get("car")):
        return {"aliquota": st["c"]["ipva"], "regra": "informada por você"}
    if c and (st.get("p") or {}).get("pcd") and uf == "MG" and c["price"] <= PCD_ICMS_TETO:
        return {"aliquota": 0.0, "regra": "isento para PcD em MG (Lei 14.937/2003, teto R$ 120 mil; peça pelo SIARE em até 90 dias)"}
    base = {"aliquota": IPVA[uf], "regra": "alíquota normal do estado"}
    if c and uf in IPVA_TIERS:
        val = {"hp": c["hp"], "price": c["price"]}
        for what, upto, rate in IPVA_TIERS[uf]:
            if what is None or val[what] <= upto:
                base = {"aliquota": rate, "regra": f"{uf}: {rate:g}% para carros ".replace(".", ",")
                        + ("acima da última faixa" if what is None else f"até {upto} cv" if what == "hp" else f"até R$ {upto:,.0f}".replace(",", "."))}
                break
    if not c or c["fuel"] not in ("ev", "hev", "phev"):
        return base
    kind = "ev" if c["fuel"] == "ev" else "hibrido"
    r = (_ipva_elet().get(uf) or {}).get(kind)
    if not r or r.get("aliquota") is None:
        return base
    rate = float(r["aliquota"])
    # exemptions that only some cars get: fall back to the normal rate when this car does not qualify
    if uf == "SP" and kind == "hibrido" and not (c.get("flex") and neg_price(c, st) <= 261154.45):
        return {**base, "regra": "híbrido sem isenção em SP (só híbrido flex até R$ 261 mil)"}
    if uf == "SP" and kind == "hibrido":  # 2026 exemption is phased out: 1% in 2027, 2% in 2028, 3% in 2029
        return {"aliquota": 1.0, "regra": "híbrido flex em SP: 1% em 2027, subindo até 3% em 2029"}
    if uf == "RN" and kind == "ev":
        return {"aliquota": 1.5, "regra": "elétrico no RN: 1,5% em 2027 e sobe 0,5 ponto por ano (Lei 12.026/2024)"}
    if uf == "MG":
        return {**base, "regra": "sem isenção: em MG vale só para 0 km fabricado no estado"}
    if uf == "SP" and kind == "ev" and st["p"].get("reg") == "capital":
        refund = min(rate / 2, 3500 / max(1.0, c["price"]) * 100)  # the city refunds its half of the IPVA, capped at 103 UFESP (~R$ 3.500)
        return {"aliquota": rate - refund, "regra": f"4% do estado, com reembolso de {refund:.1f}%".replace(".", ",")
                + " pela Prefeitura de São Paulo para carro registrado na capital (metade do IPVA, até ~R$ 3.500 por ano; peça no SP156 depois de pagar)"}
    return {"aliquota": rate, "regra": r.get("condicoes") or ("elétrico" if kind == "ev" else "híbrido")}


def ipva_rate(st, c=None):
    return ipva_info(st, c)["aliquota"]


def ipva_year(st, c, t):
    """IPVA rate in year t of ownership (t=1 is 2027). Temporary exemptions end and phase-ins rise year by year."""
    info = ipva_info(st, c)
    if info["regra"].startswith("isento para PcD"):  # MG PcD exemption lasts while the car belongs to the PcD buyer
        return 0.0
    rate = info["aliquota"]
    if info["regra"] == "informada por você" or not c or c["fuel"] not in ("ev", "hev", "phev"):
        return rate
    uf, kind = st["p"]["uf"], "ev" if c["fuel"] == "ev" else "hibrido"
    normal = IPVA[uf]
    if uf == "DF":  # exempt only until 31/12/2027
        return rate if t == 1 else normal
    if uf == "SP" and kind == "hibrido" and rate == 1.0:
        return min(3.0, float(t))
    if uf == "RN" and kind == "ev":
        return min(normal, 1.5 + .5 * (t - 1))
    if uf == "AL":
        return {1: 0.0, 2: .5 if kind == "ev" else .75}.get(t, 1.0 if kind == "ev" else 1.5)
    return rate


# ---------------- buying through a company (CNPJ) ----------------
PJ_TAX = .34          # IRPJ 15% + 10% surcharge + CSLL 9%: the marginal rate of a profitable company in Lucro Real
PJ_TAX_DEP_YEARS = 5  # vehicles are depreciated for tax at 20% a year
# Lucro Presumido: the car changes no tax while in use, but the gain on its sale is taxed outside the presumed base. The gain is
# the sale price minus cost less depreciation (Decreto 9.580/2018 art. 595 §1º; IN RFB 1.700/2017 art. 215 §§14-20; SC Cosit 285/2018).
# IRPJ 15% + CSLL 9%; the 10% IRPJ surcharge applies only to profit above R$ 20 mil a month, so it is left out of the estimate.
PRESUMIDO_GAIN_TAX = .24


def presumido(st) -> bool:
    return is_pj(st) and norm_regime(st) == "presumido"


REGIME_ALIASES = {"lucro_real": "real", "lucro real": "real", "lucro_presumido": "presumido",
                  "lucro presumido": "presumido", "simples_nacional": "simples", "simples nacional": "simples",
                  "mei": "mei", "real": "real", "presumido": "presumido", "simples": "simples", "rural": "rural"}


def norm_regime(st) -> str:
    """Regime as the code knows it. The API also accepts 'lucro_real' (and friends):
    without this, a Lucro Real buyer silently lost the whole IR/CSLL treatment —
    impostos came back null and the vs-CPF comparison showed the CNPJ as more expensive."""
    r = str((st.get("p") or {}).get("regime") or "").strip().lower()
    return REGIME_ALIASES.get(r, r)


PJ_REGIMES = {"mei": "MEI", "simples": "Simples Nacional", "presumido": "Lucro Presumido", "real": "Lucro Real"}


def is_pj(st) -> bool:
    return (st.get("p") or {}).get("comprador") == "cnpj"


def venda_direta(st) -> bool:
    """Companies (CNPJ) and rural producers (CPF with state registration) buy through the automaker's direct sale."""
    return (st.get("p") or {}).get("comprador") in ("cnpj", "rural")


def lucro_real(st) -> bool:
    """Only Lucro Real deducts the car's depreciation, running costs, interest and a subscription fee from taxable profit.
    MEI, Simples and Lucro Presumido are taxed on revenue or presumed margins, so the car changes no tax."""
    return is_pj(st) and norm_regime(st) == "real"


def _vd_cache():
    return _VD_CACHE


_VD_CACHE = {}
_VD_REF_CACHE = {}


def _vd_buyer(st):
    p = st.get("p") or {}
    return "produtor" if p.get("comprador") == "rural" else ("mei" if p.get("regime") == "mei" else p.get("comprador"))


def vd_documented(c, st):
    """The documented discount range for this version and buyer type, or None.
    Returns the vd_range row (most specific first): min/max may be equal (exact value).
    Cached per (version id, buyer): the CSV does not change at runtime."""
    if not venda_direta(st):
        return None
    buyer = _vd_buyer(st)
    key = (c["id"], buyer)
    if key not in _VD_CACHE:
        from . import extras as _ex
        rows = _ex.vd_range(c, buyer)
        row = rows[0] if rows else None
        # Only a row that names THIS model (and this version, not another one)
        # counts as a price: the generic brand-wide band stays a display range
        # in the references, never a price.
        _VD_CACHE[key] = row if row and row.get("modelo") and not row.get("outra_versao") else None
    return _VD_CACHE[key]


def vd_detail(c, st):
    """The discount actually applied to this version, and why. The buyer's quoted % is
    capped at the documented max (never raised above what they were quoted); a blank %
    uses the documented midpoint (or exact value) instead of 0, so a documented discount
    is never lost because the buyer left the field empty. A model with NO documented
    range gets 0% even when the buyer typed a % — the typed % is kept as 'digitado'
    and shown only as information (round 16, item 1: the round-15 change that applied
    the typed % to every undocumented model made Irene's #1 a flex Toro at a price
    no dealer offers). Returns pct, the typed %, the documented range, its source and
    a warning when the applied % differs from what was typed."""
    if not venda_direta(st):
        return {"pct": 0.0, "digitado": 0.0, "documentado_min": None, "documentado_max": None,
                "fonte": None, "aviso": None}
    fmt = lambda x: f"{x:g}".replace(".", ",")  # the screen writes decimals with a comma
    quoted = (st.get("p") or {}).get("vd") or 0
    row = vd_documented(c, st)
    lo = row["min"] if row else None
    hi = row["max"] if row else None
    fonte = row["fonte"] if row else None
    if quoted > 0:
        if row and hi is not None:
            pct = min(quoted, hi)  # cap above the max; never raise a quote the buyer actually got
            aviso = None
            if quoted > hi:
                aviso = (f"Você informou {fmt(quoted)}%, mas a imprensa reporta no máximo {fmt(hi)}% para este modelo: "
                         f"o plano usa {fmt(pct)}%.")
            elif lo is not None and quoted < lo:
                aviso = (f"Você informou {fmt(quoted)}%; a imprensa reporta de {fmt(lo)}% a {fmt(hi)}% para este modelo: "
                         "vale pedir uma segunda proposta.")
            return {"pct": pct, "digitado": quoted, "documentado_min": lo, "documentado_max": hi,
                    "fonte": fonte, "aviso": aviso}
        # No documented range: the typed % is information only, never an applied
        # discount — a quote for one model is not evidence for another (round 14 rule,
        # restored in round 16, item 1).
        return {"pct": 0.0, "digitado": quoted, "documentado_min": None, "documentado_max": None,
                "fonte": None,
                "aviso": (f"Você informou {fmt(quoted)}%: não há faixa de desconto publicada para este modelo, "
                          "então o plano não aplica desconto — confirme o valor com a concessionária.")}
    if row and hi is not None:
        vals = [v for v in (lo, hi) if v is not None]
        pct = sum(vals) / len(vals)
        aviso = (f"Você não informou desconto: o plano usa {fmt(pct)}% "
                 f"({'valor publicado' if lo == hi else 'meio da faixa publicada'} para este modelo).")
        return {"pct": pct, "digitado": 0.0, "documentado_min": lo, "documentado_max": hi,
                "fonte": fonte, "aviso": aviso}
    return {"pct": 0.0, "digitado": 0.0, "documentado_min": None, "documentado_max": None, "fonte": None, "aviso": None}


def vd_card(c, st):
    """The discount block for a ranking card: the % actually applied to this car
    (the one % of round 15, item 1 — vd_detail's pct, see vd_pct), the documented
    range, and a warning. A model with no documented range shows 0% (round 16,
    item 1: the typed % is never applied there). The warning shows ONLY on the
    chosen car's card — for documented and undocumented models alike — and the
    rule is explained once above the list (the web vdNote, which carries the
    chosen car's aviso from the CNPJ block). Round 18, item 10: the round-17
    behaviour (aviso on every documented card) let Irene's typed "21,5" creep
    from 8 mentions in round 16 to 11 in round 17 — 5 non-chosen documented
    cards carried the warning (Toro Ultra, Ranger XLS/XLT, Hilux SR, Amarok)
    and the round-17 referencia rótulos added 3 more (see below). Each card
    still shows its own applied % / documented range as numbers; only the
    typed-% sentence is scoped to the chosen car. The blank-% note ("you
    didn't type a discount, the plan uses the midpoint") only shows on the
    chosen car's card too."""
    if not venda_direta(st):
        return None
    d = vd_detail(c, st)
    d["pct"] = vd_pct(c, st)
    if d["documentado_min"] is None and d["documentado_max"] is None:
        # Round 17, item 6 — no documented range for this version + buyer: the card still shows the nearest
        # PUBLISHED range as a labelled reference (same version for another buyer type first, then a neighbor
        # version). Display only: it never enters vd_detail/vd_pct, so the applied discount stays 0%.
        key = (c["id"], _vd_buyer(st))
        if key not in _VD_REF_CACHE:
            from . import extras as _ex
            _VD_REF_CACHE[key] = _ex.vd_reference(c, key[1])
        d["referencia"] = _VD_REF_CACHE[key]
    else:
        d["referencia"] = None
    quoted = (st.get("p") or {}).get("vd") or 0
    if d["referencia"] is not None and quoted and d["referencia"].get("min") == quoted == d["referencia"].get("max"):
        # Round 18, item 10 — the 3 NEW "21,5" mentions in round 17 were the
        # round-17 referencia rótulos on three Strada cards (Ultra, Volcano
        # CVT, Freedom): the nearest published range for them is the Strada
        # Endurance's 21,5% for produtor rural — exactly the % Irene typed.
        # On a card where NO discount is applied, a reference that repeats the
        # buyer's own typed % reads as her discount spreading to that version,
        # not as a reference, so it is not shown for that buyer. (Valdir's
        # SRV reference, 9,6% against his typed 23%, is unaffected.)
        d["referencia"] = None
    if st.get("car") != c["id"]:
        # Round 18, item 10 — the typed-% warning lives on the chosen car's
        # card only (rec_car, recomputed with car set in main.simulate) plus
        # the one explanation above the list; every other card keeps its
        # numbers (pct / digitado / documented range) without the sentence.
        d["aviso"] = None
    return d


def vd_pct(c, st):
    """Direct-sale discount for this version — ONE % across the whole response (round 15,
    item 1): when the buyer leaves % blank, the midpoint of the documented range; when
    the buyer types a %, min(typed, documented max) — and 0 when there is no documented
    range at all (round 16, item 1 restores the round-14 rule: the typed % is never
    applied to an undocumented model). That single value (vd_detail's
    pct) is used everywhere: the ranking card (vd_card / preco_efetivo), the financing
    (neg_price) and the CNPJ block (desconto_pct). The old split — midpoint in the
    ranking, capped typed % on the chosen car — showed two prices for the same
    discount (Valdir's Ranger: 10,6% on the card, 16,1% in the CNPJ block).
    With no _vd_car/_vd_all flag the discount is 0: market_price() relies on that
    (resale, insurance and later IPVA follow the market value, not the invoice)."""
    if not venda_direta(st):
        return 0.0
    if st.get("_vd_car") == c["id"] or st.get("_vd_all"):
        return vd_detail(c, st)["pct"]
    return 0.0


def neg_price(c, st):
    d = st["f"].get("desc")
    if d is None:  # no haggling: the automaker's national price (official offer when live, else list price)
        from .buy import national_price
        p = national_price(c)["preco"]
    else:
        p = c["price"] * (1 - d / 100)
    vd = vd_pct(c, st)
    if vd > 0:
        p *= 1 - vd / 100
    if (st.get("p") or {}).get("pcd") and not st.get("_pcd_off"):  # PcD exemption on the purchase price, never on resale
        ex = pcd_exemption(c, st, p)
        if ex and ex["elegivel"]:
            p = ex["preco_isento"]
    return p


def market_price(c, st):
    """What the car is worth on the street the day it is bought: the national price without the direct-sale discount.
    Resale, insurance and the IPVA of later years follow this value (FIPE), not the invoice a company got."""
    return neg_price(c, {**{k: v for k, v in st.items() if k not in ("_vd_car", "_vd_all")}, "_pcd_off": True})


# ---------------- PcD buyer (pessoa com deficiência): IPI/ICMS exemption ----------------
# Rules researched from official sources, see docs/pcd-isencao.md (access 2026-12-06).
# The catalog has no IPI/ICMS split, so the exemption is an estimate on the list price; the
# ceilings are hard rules and are tested on the manufacturer-suggested price (list price), never
# on a discounted price.
PCD_IPI_TETO = 200000.0    # Lei 8.989/1995: IPI exempt for a new car up to R$ 200 mil (effects until 31/12/2026)
PCD_ICMS_TETO = 120000.0  # Convênio ICMS 38/2012: no ICMS exemption above R$ 120 mil
PCD_ICMS_INTEGRAL = 70000.0  # up to R$ 70 mil the ICMS exemption is full; above, only the R$ 70 mil portion
PCD_IPI_RATE = .07         # TIPI NC (87-4): 7% is the lowest documented flex rate (1.0); conservative for bigger engines
PCD_ICMS_RATE = .12        # MG vehicle rate (SEF-MG); the usual effective vehicle rate in other states too

# Single source of truth for the PcD process guide (round 15, item 2): the API returns
# it as pcd_guia (main._pcd_guia) and web/index.html renders it (oPcdGuia) — the texts
# must stay identical in both places; edit here, not in the HTML. Same steps as
# docs/pcd-isencao.md. "lead" is the bold lead-in, "texto" the rest of the sentence.
PCD_GUIA_PASSOS = [
    {"lead": "Laudo médico", "texto": "com o CID da deficiência (médico do SUS ou particular)."},
    {"lead": "Pedido no Sisen", "texto": "(site da Receita Federal) antes de comprar: sem a autorização, não há isenção — comprar primeiro e pedir depois não funciona."},
    {"lead": "", "texto": "Com a autorização, a concessionária fatura com o desconto na nota."},
    {"lead": "3 anos sem vender:", "texto": "o carro não pode ser vendido nem transferido por 3 anos; se vender antes, os impostos voltam a ser cobrados."},
    {"lead": "Acima de R$ 120 mil de tabela,", "texto": "perde-se o ICMS (fica só o IPI) e o IPVA de MG; acima de R$ 200 mil, perde-se tudo."},
    {"lead": "IPI só até 31/12/2026:", "texto": "a partir de 2027 valem as regras de IBS/CBS."},
    {"lead": "IPVA em MG:", "texto": "peça a isenção pelo SIARE em até 90 dias depois da compra.", "so_uf": "MG"},
]
PCD_GUIA_NOTA = ("Valores estimados (IPI 7%, ICMS 12% em MG). Isto é orientação, não consultoria jurídica: "
                 "confirme os valores com a concessionária.")


def pcd_exemption(c, st, base=None):
    """IPI/ICMS exemption for a PcD buyer, or None when the buyer is not PcD. `base` is the price
    before the exemption (the negotiated/national price); when omitted it is computed without PcD.
    The ceilings use the list price: a campaign discount never brings a car inside a ceiling."""
    if not (st.get("p") or {}).get("pcd"):
        return None
    price = c["price"]
    if price > PCD_IPI_TETO:
        return {"elegivel": False, "preco_tabela": price, "preco_isento": None, "ipi_pct": None,
                "ipi_economia": 0.0, "icms": "nao", "icms_pct": None, "icms_economia": 0.0,
                "ipva_isento": False,
                "motivo": f"Acima do teto de isenção PcD: R$ 200 mil no IPI (tabela {_brl(price)})"}
    if base is None:
        base = neg_price(c, {**st, "_pcd_off": True})
    ipi_saved = base * PCD_IPI_RATE
    no_ipi = base - ipi_saved
    if price <= PCD_ICMS_INTEGRAL:
        icms, icms_saved = "integral", no_ipi * PCD_ICMS_RATE
    elif price <= PCD_ICMS_TETO:
        icms, icms_saved = "parcial", PCD_ICMS_RATE * PCD_ICMS_INTEGRAL  # exemption only on the R$ 70 mil portion
    else:
        icms, icms_saved = "nao", 0.0
    return {"elegivel": True, "preco_tabela": price, "preco_isento": no_ipi - icms_saved,
            "ipi_pct": PCD_IPI_RATE * 100, "ipi_economia": ipi_saved,
            "icms": icms, "icms_pct": PCD_ICMS_RATE * 100 if icms != "nao" else None,
            "icms_economia": icms_saved,
            "ipva_isento": (st.get("p") or {}).get("uf") == "MG" and price <= PCD_ICMS_TETO,
            "motivo": None}


def service_cost(c, st, year=1):
    """Scheduled service grows with mileage: a car driven 6,000 km a month needs several services a year, plus tyres and brakes.
    The catalog's yearly figure assumes about 12,000 km a year."""
    km_year = (st["p"].get("kmMes") or 1000) * 12
    return c["service_year"] * 1.08 ** (year - 1) * max(1.0, km_year / 12000)


def annual_costs(c, st, value=None, use_quote=True):
    v = value if value is not None else neg_price(c, st)
    m = market_price(c, st) if value is None else max(v, market_price(c, st))
    seg = st["c"]["seg"] if (use_quote and st["c"].get("seg", 0) > 0 and c["id"] == st["car"]) else insurance(c, m, st["p"])["annual"]
    return {"fuel": fuel_cost(c, st["p"], st["c"])["rs_km"] * st["p"]["kmMes"] * 12, "ins": seg,
            "ipva": ipva_rate(st, c) / 100 * v, "service": service_cost(c, st)}


KM_NORMAL_YEAR = 13000   # the mileage the depreciation curves assume (the valuation engine's default too)
KM_LOG_PER_10K = -0.025  # resale lost per 10,000 km above (or kept below) normal, in log terms (about -2.5% per 10,000 km)


def km_resale_factor(st, years):
    """Resale after `years` adjusted for the buyer's own mileage: a car driven 6,000 km a month resells for much less
    than the curve's 13,000 km a year assume. Kept within 65%-110% of the curve: past ~150,000 km extra the market
    prices condition more than mileage."""
    km = (st["p"].get("kmMes") or KM_NORMAL_YEAR / 12) * 12 * years
    f = math.exp(KM_LOG_PER_10K * (km - KM_NORMAL_YEAR * years) / 10000)
    return max(.65, min(1.10, f))


def own_cost_month(c, st):
    """What having the car costs per month, whatever the payment: value lost by resale time, the return the money
    would earn in fixed income, insurance, IPVA, energy, service and registration, over the ownership horizon.
    The same yardstick for every car, so a cheaper car with similar qualities shows its real advantage."""
    N = int(st["c"].get("anos") or 4)
    P, M = neg_price(c, st), market_price(c, st)
    cdi = st["f"].get("cdi") if st["f"].get("cdi") is not None else DEFAULT_FINANCE["cdi"]
    r = cdi / 100 * (1 - cdi_tax(st))
    a0 = annual_costs(c, st, P, use_quote=False)
    rate = ipva_rate(st, c) / 100
    v, run, cap = M, 0.0, 0.0
    for t in range(1, N + 1):
        run += ipva_year(st, c, t) / 100 * (P if t == 1 else v) + insurance(c, v, st["p"])["annual"] + a0["fuel"] + service_cost(c, st, t)
        cap += (P if t == 1 else v) * r
        v = M * (1 - c["dep_rate"] * (1.15 if c.get("dep_source") == "estudo" else 1.4)) if t == 1 else v * (1 - c["dep_rate"])
    v *= km_resale_factor(st, N)
    shield = 0.0
    if lucro_real(st):  # depreciation for tax (20% a year) and running costs come off taxable profit; a gain on the sale is taxed
        book = P * max(0.0, 1 - N / PJ_TAX_DEP_YEARS)
        shield = PJ_TAX * (P * min(N, PJ_TAX_DEP_YEARS) / PJ_TAX_DEP_YEARS + run) - PJ_TAX * max(0.0, v * .95 - book)
    if presumido(st):
        shield = -PRESUMIDO_GAIN_TAX * max(0.0, v * .95 - P * max(0.0, 1 - N / PJ_TAX_DEP_YEARS))
    lost = 0.0
    if c["fuel"] == "ev" and not st["p"].get("recarga") and st["p"].get("app"):  # hours at chargers are rides not given
        lost = charge_hours(c, st["p"]) * 30 * 12 * N
    return (P - v * .95 + cap + run + st["c"].get("emplac", 0) - shield + lost) / (12 * N)


# ---------------- credit ----------------
def pmt(i, n, pv):
    return pv / n if i == 0 else pv * i / (1 - (1 + i) ** -n)


def iof_ratio(i, n):
    bal, p, iof = 1.0, pmt(i, n, 1.0), IOF_FIXED
    for k in range(1, n + 1):
        am = p - bal * i
        iof += am * IOF_DAILY * min(30 * k, 365)
        bal -= am
    return iof


def irr(pv, p, n):
    lo, hi = 0.0, 0.2
    for _ in range(90):
        m = (lo + hi) / 2
        v = p * n if m == 0 else p * (1 - (1 + m) ** -n) / m
        lo, hi = (m, hi) if v > pv else (lo, m)
    return (lo + hi) / 2


def ann_pv(r, n):
    return n if r == 0 else (1 - (1 + r) ** -n) / r


def entrada_sugerida(preco, parcela, n, taxa_pct):
    """Round 22, item 4 — the down payment that makes `parcela` the monthly
    installment for a car at `preco` over `n` months at `taxa_pct` %/month:
    the price minus the present value of the installment stream, with the
    same ann_pv factor fin_options uses to price a plan. It is the input-time
    counterpart of destravar's extra-entrada math (same rate conventions:
    rates.base_rate's reference rate, the buyer's term or the standard 48).
    An estimate ("em torno de"), not a quote: the plan itself re-prices with
    IOF, tarifas and the car's own captive/campaign rate. Returns None when
    any input is missing or not positive; a negative result means the
    installment alone more than covers the price (no down payment needed);
    the result never exceeds the price itself."""
    if not preco or not parcela or not n or taxa_pct is None:
        return None
    try:
        preco, parcela, n, i = float(preco), float(parcela), int(n), float(taxa_pct) / 100
    except (TypeError, ValueError, OverflowError):
        return None
    # Round 23 (F8): inf/nan convert fine and used to flow into the result,
    # which then broke JSON serialization at the endpoint (a 500). A
    # non-finite input is no input: no suggestion.
    if not all(map(math.isfinite, (preco, parcela, i))):
        return None
    if preco <= 0 or parcela <= 0 or n <= 0 or i < 0:
        return None
    return min(preco, preco - parcela * ann_pv(i, n))


def cdi_tax(st):
    """Tax on the return of money kept invested. A company in Lucro Real or Presumido pays IRPJ/CSLL (34%) on it, after
    PIS/Cofins on financial income (4.65%); an individual, MEI or Simples company pays the 15% income tax of long investments."""
    if st.get("_cdi_tax") is not None:  # a side-by-side comparison keeps one yield on both sides
        return st["_cdi_tax"]
    # norm_regime, not the raw string: "lucro_real" is the same regime as "real" (round 14
    # fixed the alias in lucro_real() but this comparison still read the raw value, so a
    # Lucro Real buyer typed as "lucro_real" got the individual's 15% instead of 34%+PIS/Cofins
    # and the vs-CPF comparison disagreed with the same buyer typed as "real").
    if is_pj(st) and norm_regime(st) == "real":
        return 1 - (1 - .0465) * (1 - PJ_TAX)  # PIS/Cofins on financial income (non-cumulative regime), then IRPJ/CSLL
    if is_pj(st) and norm_regime(st) == "presumido":
        return PJ_TAX
    return DEFAULT_FINANCE["ir_on_cdi"]


def opp_rate(st):
    cdi = st["f"]["cdi"] if st["f"].get("cdi") is not None else DEFAULT_FINANCE["cdi"]
    return (1 + cdi / 100 * (1 - cdi_tax(st))) ** (1 / 12) - 1


def loan(base, i, n, fees, iof=True):
    if base <= 0 or n <= 0:
        return None
    b2 = base + fees
    F = b2 / (1 - iof_ratio(i, n)) if iof else b2
    parc = pmt(i, n, F)
    return {"F": F, "i": i, "n": n, "parc": parc, "iof": F - b2, "cet": (1 + irr(base, parc, n)) ** 12 - 1, "total": parc * n, "base": base}


def balance_after(l, m):
    if not l or m >= l["n"]:
        return 0.0
    g = (1 + l["i"]) ** m
    return l["F"] - l["parc"] * m if l["i"] == 0 else l["F"] * g - l["parc"] * (g - 1) / l["i"]


def fin_options(c, st, trade_net):
    f = st["f"]
    emp = st["c"].get("emplac", 0) or 0  # registration and plates are paid at the dealer with the car
    P, L, r = neg_price(c, st), c["price"], opp_rate(st)
    E = max(0.0, st["p"]["cash"] + trade_net)
    out = []
    pv = P * (1 - f["descVista"] / 100) + emp
    tiny = max(2000.0, .02 * P)  # a gap this small is completed from the pocket, never financed
    if 0 < pv - E <= tiny:
        out.append({"id": "vista", "name": "À vista", "ok": True, "down": pv, "parc": 0, "n": 0, "total": pv, "pv": pv, "cet": 0,
                    "short": 0, "completar": pv - E,
                    "note": f"Complete com {_brl(pv - E)} do seu bolso: financiar um valor tão pequeno custaria caro em tarifas e IOF."})
    out.append({"id": "vista", "name": "À vista", "ok": E >= pv, "down": pv, "parc": 0, "n": 0, "total": pv, "pv": pv,
                "cet": 0, "short": max(0, pv - E),
                "note": (f"Sobram {_brl(E - pv)} entre usado e dinheiro, já com emplacamento." if E - pv > 500 else "Usa o usado e o dinheiro disponíveis, já com emplacamento.")
                if E >= pv else f"Faltam {_brl(pv - E)} para pagar à vista, já com emplacamento."})
    if out[0].get("completar"):
        out.pop(1)
    i = f["taxa"] / 100
    d1 = min(E, max(trade_net, 0)) if i < r else E
    if is_pj(st) and E >= pv:  # a company that has the cash still sees financing, keeping the cash invested
        d1 = min(E, max(trade_net, 0))
    l = loan(P + emp - d1, i, int(f["prazo"]), f["tarifas"])
    if l:
        out.append({"id": "cdc", "name": "Financiamento bancário (CDC)", "ok": True, "down": d1, "parc": l["parc"], "n": l["n"],
                    "total": d1 + l["total"], "pv": d1 + l["parc"] * ann_pv(r, l["n"]), "cet": l["cet"], "iof": l["iof"], "loan": l,
                    "note": f"Taxa {f['taxa']:.2f}".replace(".", ",") + f"% a.m. sobre {_brl(P + emp - d1)}; IOF de {_brl(l['iof'])} e tarifas embutidos."})
    if is_pj(st) and l:  # leasing (arrendamento mercantil) for a company: no IOF; in Lucro Real the installments are deductible
        ll = loan(P + emp - d1, i, int(f["prazo"]), f["tarifas"], iof=False)
        out.append({"id": "leasing", "name": "Leasing no CNPJ (arrendamento)", "ok": True, "down": d1, "parc": ll["parc"], "n": ll["n"],
                    "total": d1 + ll["total"], "pv": d1 + ll["parc"] * ann_pv(r, ll["n"]), "cet": ll["cet"], "iof": 0.0, "loan": ll,
                    "note": "Sem IOF. O carro fica no nome do banco até a última parcela (o banco paga o IPVA e repassa); "
                            + ("no Lucro Real as parcelas inteiras abatem do lucro. " if lucro_real(st) else "")
                            + "Taxa estimada igual à do CDC: peça a cotação de leasing ao banco."})
    meta = f.get("_promo", {"name": "Taxa promocional da montadora", "on_list_price": True})
    if meta is not None and f.get("promo") is not None:
        ip = f["promo"] / 100
        base_price = L if meta.get("on_list_price", True) else P
        dmin = base_price * (f.get("promoEnt") or 0) / 100
        okp = E >= dmin
        d2 = (max(dmin, min(E, trade_net)) if ip < r else E) if okp else dmin
        lp = loan(base_price + emp - d2, ip, int(f.get("promoPrazo") or f["prazo"]), f["tarifas"])
        if lp:
            terms = (f"Sobre o preço de tabela ({_brl(L)}), sem o desconto negociado." if meta.get("on_list_price", True)
                     else f"Taxa média do banco da montadora sobre o preço negociado; confirme a sua com o banco.")
            if meta.get("valid_until"):
                terms += f" Campanha válida até {date.fromisoformat(meta['valid_until']):%d/%m/%Y}."
            out.append({"id": "promo", "name": meta["name"], "ok": okp, "down": d2, "parc": lp["parc"], "n": lp["n"],
                        "total": d2 + lp["total"], "pv": d2 + lp["parc"] * ann_pv(r, lp["n"]), "cet": lp["cet"], "iof": lp["iof"], "loan": lp,
                        "short": max(0, dmin - E), "source": meta.get("source"),
                        "note": terms if okp else f"Exige entrada de {f['promoEnt']:.0f}% ({_brl(dmin)}); faltam {_brl(dmin - E)}."})
    cap = f.get("_captive")
    if cap:
        d3 = min(E, max(trade_net, 0)) if cap["rate"] / 100 < r else E
        lc = loan(P + emp - d3, cap["rate"] / 100, int(f["prazo"]), f["tarifas"])
        if lc:
            out.append({"id": "captive", "name": cap["name"], "ok": True, "down": d3, "parc": lc["parc"], "n": lc["n"],
                        "total": d3 + lc["total"], "pv": d3 + lc["parc"] * ann_pv(r, lc["n"]), "cet": lc["cet"], "iof": lc["iof"],
                        "loan": lc, "source": cap["source"],
                        "note": "Taxa média do banco da montadora sobre o preço negociado; confirme a sua com o banco."})
    if lucro_real(st):  # compare after IRPJ/CSLL: loan interest is deductible; leasing installments are, but the car is not depreciated
        dep_pv = sum(PJ_TAX * P / PJ_TAX_DEP_YEARS / (1 + r) ** (12 * y) for y in range(1, PJ_TAX_DEP_YEARS + 1))
        for o in out:
            l = o.get("loan")
            if not l:
                o["pv_ir"] = o["pv"]
                continue
            if o["id"] == "leasing":
                # installments are deductible; the down payment works as advance residual value (VRG): it becomes the car's
                # cost and is depreciated, so only the financed share loses the depreciation shield
                # the instalments are the expense of the financed share; the VRG paid up front becomes the car's cost, so its tax
                # shield still comes back (as cost against the sale or as depreciation): only the financed share loses it
                share_fin = min(1.0, max(0.0, l["F"] / P))
                o["pv_ir"] = o["pv"] - PJ_TAX * l["parc"] * ann_pv(r, l["n"]) + dep_pv * share_fin
                o["note"] = (o.get("note") or "") + (" Depois do IR/CSLL: as parcelas abatem do lucro como despesa; a parte paga como VRG "
                                                     "vira custo do carro e reduz o imposto sobre o ganho na venda.")
                continue
            bal, sh = l["F"], 0.0
            for k in range(1, l["n"] + 1):
                j = bal * l["i"]
                sh += PJ_TAX * j / (1 + r) ** k
                bal -= l["parc"] - j
            o["pv_ir"] = o["pv"] - sh
            o["juros_dedutivel"] = sh
        for o in out:
            o["pv_antes_ir"], o["pv"] = o["pv"], o["pv_ir"]
    ok = [o for o in out if o["ok"]]
    # leasing runs on an assumed rate (equal to the CDC's): it is shown and can be chosen, never picked by default
    pickable = [o for o in ok if o["id"] != "leasing"] or ok
    best = min(pickable, key=lambda o: o["pv"]) if pickable else next((o for o in out if o["id"] == "cdc"), out[0])
    chosen = next((o for o in out if o["id"] == f.get("escolha") and o["ok"]), best)
    carta = max(0.0, P + emp - E)
    for o in out:
        o["vs_best"] = o["pv"] - best["pv"] if o["ok"] else None
        if o["id"] == "leasing" and o["vs_best"] is not None and o["vs_best"] < 0:
            o["note"] = (o.get("note") or "") + (f" Com a taxa estimada, sai {_brl(-o['vs_best'])} mais barato que o selo de menor custo; "
                                                 "o selo só passa para o leasing com a cotação do banco"
                                                 + (" e a confirmação de que o desconto de venda direta vale no leasing." if venda_direta(st) else "."))
    # a small balance financed carries the bank's fixed fees and IOF on a tiny base: the effective rate explodes
    falta = out[0]["short"] if not out[0].get("completar") else 0
    pequeno = None
    if 0 < falta <= max(10000.0, .15 * P):
        lo = next((o for o in out if o.get("loan")), None)
        pequeno = {"falta": falta, "cet": lo["cet"] if lo else None,
                   "texto": f"Faltam só {_brl(falta)} para pagar à vista. Financiar esse valor custa "
                            + (f"{lo['cet']:.0%} ao ano (CET)".replace(".", ",") if lo else "caro")
                            + " por causa das tarifas e do IOF. Vale mais completar à vista com dinheiro guardado"
                            + ("" if (st.get("u") or {}).get("canal") in (None, "private_sale") or not (st.get("u") or {}).get("tem")
                               else ", vender o usado por conta própria") + " ou escolher uma versão um pouco mais barata. "
                            "A tarifa de cadastro e o IOF pesam muito num valor pequeno: por isso o custo efetivo (CET) fica bem acima da taxa do banco."}
    return {"options": out, "best": best["id"], "chosen": chosen["id"], "E": E, "trade_net": trade_net, "P": P,
            "emplacamento": emp, "saldo_pequeno": pequeno, "sobra": E - (P + emp) if E >= P + emp else None,
            "consorcio": {"carta": carta, "parc": carta * 1.18 / 80, "n": 80} if carta >= 30000 else None, "_chosen": chosen}


def tco(c, st, trade_net):
    N = int(st["c"]["anos"])
    fo = fin_options(c, st, trade_net)
    o = fo["_chosen"]
    P, M, emp = fo["P"], market_price(c, st), fo["emplacamento"]
    a0 = annual_costs(c, st)
    rate = ipva_rate(st, c) / 100
    v, ipva, ins, fu, man = M, 0.0, 0.0, 0.0, 0.0
    for t in range(1, N + 1):
        ipva += ipva_year(st, c, t) / 100 * (P if t == 1 else v)
        ins += (st["c"]["seg"] * v / M) if (c["id"] == st["car"] and st["c"].get("seg", 0) > 0) else insurance(c, v, st["p"])["annual"]
        fu += a0["fuel"]
        man += service_cost(c, st, t)
        v = M * (1 - c["dep_rate"] * (1.15 if c.get("dep_source") == "estudo" else 1.4)) if t == 1 else v * (1 - c["dep_rate"])
    m = 12 * N
    acq = o["down"] if o["id"] == "vista" else o["down"] + o["parc"] * min(o["n"], m) + balance_after(o.get("loan"), m)
    acq -= emp  # registration is shown on its own line
    interest = max(0.0, acq - (o["down"] - emp if o["id"] == "vista" else P))
    resale = v * .95 * km_resale_factor(st, N)
    total = acq + emp + ipva + ins + fu + man - resale
    return {"years": N, "acquisition": acq, "interest": interest, "resale": resale, "depreciation": P - resale, "ipva": ipva,
            "insurance": ins, "fuel": fu, "service": man, "registration": emp, "total": total, "monthly": total / m,
            "ajuste_km": km_resale_factor(st, N), "valor_mercado": M}


def buy_vs_subscribe(c, st, trade_net, fee, contract_months=None, readjust=.06):
    """Owning (the chosen payment option, same costs as tco) against subscribing for `fee` a month and keeping the money
    that would go into the purchase in fixed income at the after-tax CDI (opp_rate). Both paths are taken to the end of
    the horizon month by month: every outflow is valued as if it had stayed invested, and the car's resale comes back
    at the end. ganho_assinando > 0 means subscribing leaves the buyer that much richer at the end of the horizon."""
    N, r = int(st["c"]["anos"]), opp_rate(st)
    m = 12 * N
    fo = fin_options(c, st, trade_net)
    o, P, M = fo["_chosen"], fo["P"], market_price(c, st)
    fuel_m = annual_costs(c, st)["fuel"] / 12
    rate = ipva_rate(st, c) / 100
    own = [0.0] * (m + 1)
    own[0] = o["down"] if o["id"] == "vista" or o.get("loan") else o["down"] + fo["emplacamento"]
    v = M
    for y in range(1, N + 1):
        ins = (st["c"]["seg"] * v / M) if (c["id"] == st["car"] and st["c"].get("seg", 0) > 0) else insurance(c, v, st["p"])["annual"]
        per = (ipva_year(st, c, y) / 100 * (P if y == 1 else v) + ins + service_cost(c, st, y)) / 12 + fuel_m
        for k in range(12 * (y - 1) + 1, 12 * y + 1):
            own[k] += per + (o["parc"] if o.get("n") and k <= o["n"] else 0)
        v = M * (1 - c["dep_rate"] * (1.15 if c.get("dep_source") == "estudo" else 1.4)) if y == 1 else v * (1 - c["dep_rate"])
    run = [0.0] + [own[k] - (o["parc"] if o.get("n") and k <= o["n"] else 0) for k in range(1, m + 1)]  # IPVA, insurance, service, energy
    own[m] += balance_after(o.get("loan"), m)
    resale = v * .95 * km_resale_factor(st, N)
    own[m] -= resale
    # after the contract the fee is renewed with a yearly readjustment (about inflation plus the car's own price rise)
    fee_k = [0.0] + [fee * (1 + readjust) ** (((k - 1 - contract_months) // 12) + 1) if contract_months and k > contract_months else fee
                     for k in range(1, m + 1)]
    sub = [0.0] + [fee_k[k] + fuel_m for k in range(1, m + 1)]
    kept = own[0]
    tax = None
    if lucro_real(st):
        # what each path takes off the company's taxable profit, month by month
        own_tax, sub_tax = [0.0] * (m + 1), [0.0] * (m + 1)
        l = o.get("loan")
        leasing = o["id"] == "leasing"
        for k in range(1, m + 1):
            ded = run[k]
            if leasing:  # the whole lease installment is an expense; the company owns no asset to depreciate
                ded += o["parc"] if k <= o["n"] else 0
            else:
                if k <= 12 * PJ_TAX_DEP_YEARS:
                    ded += P / (12 * PJ_TAX_DEP_YEARS)
                if l and k <= l["n"]:
                    ded += balance_after(l, k - 1) * l["i"]
            own_tax[k] = PJ_TAX * ded
            sub_tax[k] = PJ_TAX * (fee_k[k] + fuel_m)
        if leasing:  # the down payment (VRG) buys the car at the end: it is the book value; installments left are paid off
            book = o["down"]
            own_tax[m] += PJ_TAX * balance_after(l, m)
        else:
            book = P * max(0.0, 1 - N / PJ_TAX_DEP_YEARS)
        gain_tax = PJ_TAX * max(0.0, resale - book)
        own_tax[m] -= gain_tax
        for k in range(m + 1):
            own[k] -= own_tax[k]
            sub[k] -= sub_tax[k]
        tax = {"aliquota": PJ_TAX, "economia_compra": sum(own_tax[1:]) + gain_tax, "imposto_ganho_venda": gain_tax,
               "economia_assinatura": sum(sub_tax), "valor_contabil_final": book}
    gain_pres = None
    if presumido(st):
        gain_pres = PRESUMIDO_GAIN_TAX * max(0.0, resale - P * max(0.0, 1 - N / PJ_TAX_DEP_YEARS))
        own[m] += gain_pres
    fv = lambda fl: sum(x * (1 + r) ** (m - k) for k, x in enumerate(fl))  # noqa: E731
    return {"years": N, "fee": fee, "imposto_venda_presumido": gain_pres, "fuel_month": fuel_m, "own_month": sum(own) / m - fuel_m,  # entrada, parcelas, seguro, IPVA, revisões, menos a revenda
            "kept_today": kept, "kept_balance": kept * (1 + r) ** m, "cdi_net_year": (1 + r) ** 12 - 1,
            "resale": resale, "ganho_assinando": fv(own) - fv(sub), "payment": o["name"], "impostos": tax}


def subscribe_break_even(c, st, trade_net, contract_months=None):
    """Highest monthly subscription fee at which subscribing still leaves the buyer no poorer than buying with the chosen
    payment, over the same horizon and with the same contract and readjustment as the verdict. The comparison is linear
    in the fee, so two evaluations give the exact point."""
    g1 = buy_vs_subscribe(c, st, trade_net, 1000.0, contract_months=contract_months)["ganho_assinando"]
    g2 = buy_vs_subscribe(c, st, trade_net, 2000.0, contract_months=contract_months)["ganho_assinando"]
    slope = (g2 - g1) / 1000.0
    return max(0.0, 1000.0 - g1 / slope) if slope else None


# ---------------- recommendation ----------------
ATTR_NAMES = {"economia": "Custo mensal", "seguranca": "Segurança", "espaco": "Espaço",
              "tecnologia": "Tecnologia e conforto", "desempenho": "Desempenho", "revenda": "Revenda",
              "avaliacoes": "Avaliações (imprensa e Reclame Aqui)"}


def fit_label(score):
    return ("Combina muito com você" if score >= 85 else "Combina bem" if score >= 70
            else "Combina em parte" if score >= 50 else "Pouco indicado para você")


# Notes that cost points but do not break anything the buyer asked for
SOFT_CUTS = {"apertar o orçamento", "não ter recarga em casa", "plug-in sem tomada", "ser automático", "parcela no limite", "categoria abaixo da sua",
             "precisar de prazo maior", "ser versão de frota/PcD", "concessionária longe", "caber no custo total"}  # a longer term that fits is a choice, not a broken limit;
# round 39: an installment over the limit whose TOTAL monthly cost fits the reference budget is not a broken
# limit either — the buyer pays the total, not the installment alone — so the relief never takes the +5 away.
# a far dealership is not a failure of fit either (regra-rede-mais-proxima §3): the car fits everything the buyer
# asked for, the store is just far — so the distance cut never takes the +5 "cabe em tudo" bonus away.
BODY_RANK = {"hatch": 1, "sedan": 2, "suv": 2, "picape": 2, "suvm": 3, "picapem": 3, "minivan": 3, "suvg": 4}


MID_SEDANS = {"Corolla", "Civic", "Jetta", "Sentra", "Seal", "Accord", "Camry", "King", "Seal 06"}


def body_rank(body, price, model=None):
    """Size class: a mid-size sedan (Corolla, Civic, Jetta, Sentra) is a class above Virtus, City or HB20S."""
    if body == "sedan":
        return 3 if (model in MID_SEDANS if model else price >= 165000) else 2
    return BODY_RANK.get(body, 2)


def _level(x):
    return "ótimo" if x >= .9 else "bom" if x >= .7 else "médio" if x >= .45 else "fraco"


# Peer groups for showing levels: a car is described against rivals of the same type.
PEER_GROUP = {"minivan": "suvg"}
MID_PICKUPS = {"Toro", "Rampage", "Maverick"}
MINICARS = {"Kwid", "Mobi", "Kwid E-Tech", "Dolphin Mini", "E-JS1", "Ora 03"}  # bigger than Strada/Saveiro/Montana/Oroch, smaller than Hilux/Ranger


def _gk(c):
    if c["body"] == "picape" and c["model"] in MID_PICKUPS:
        return "picapei"
    if c["body"] == "sedan" and c["model"] in MID_SEDANS:
        return "sedanm"  # a Corolla or a King competes with mid-size sedans, not with Onix Plus and HB20S
    return PEER_GROUP.get(c["body"], c["body"])
PEER_NAME = {"hatch": "dos hatches", "sedan": "dos sedãs compactos", "sedanm": "dos sedãs médios", "suv": "dos SUVs compactos", "suvm": "dos SUVs médios",
             "suvg": "dos SUVs grandes e minivans", "picape": "das picapes compactas", "picapei": "das picapes intermediárias", "picapem": "das picapes médias"}
RELATIVE_ATTRS = ("economia", "espaco", "desempenho", "revenda")  # safety/tech are absolute 1-5 ratings


def _share_better(v, values, higher_is_better):
    """Share of rivals (excluding the car itself) this value beats; ties count half. 1 = best of the group."""
    others = list(values)
    if v in others:  # a plug-in is compared with the combustion/hybrid rivals it is not part of
        others.remove(v)
    if not others:
        return .5
    better = sum((v > o) if higher_is_better else (v < o) for o in others)
    ties = sum(v == o for o in others)
    return (better + .5 * ties) / len(others)


def _peer_level(share):
    return "ótimo" if share >= .75 else "bom" if share >= .5 else "médio" if share >= .25 else "fraco"


def _body_lc(b):
    lab = BODY.get(b, "picape intermediária" if b == "picapei" else str(b))
    return lab if lab.startswith("SUV") else lab[0].lower() + lab[1:]


def _brl(v):
    return f"R$ {v:,.0f}".replace(",", ".")


UBER_COMFORT_IN = {"Corolla Cross", "HR-V", "T-Cross", "Creta", "Basalt", "Onix Plus", "HB20S", "Virtus", "Cronos", "Versa", "City Sedan",
                   "Corolla", "Kicks", "Dolphin", "Spin", "Tracker", "Compass", "Renegade"}  # Uber Comfort list (2025 base, 2026 update)
# leaving Comfort on 11/01/2027 (Uber announcement reported by AutoPapo/Olhar Digital, jun/2026)
UBER_COMFORT_2027_OUT = {"Argo", "Polo", "Voyage", "Prisma", "Yaris", "208"}
UBER_COMFORT_OUT = {"Kardian", "Peugeot e-2008", "e-2008", "Kona", "Tiggo 3X", "iEV40", "Logan"}  # Uber list in force from 05/01/2026


def charge_hours(c, p):
    """Hours a month spent at public chargers when there is no home charging: energy at ~30 kW average (fast and slow
    chargers mixed), plus about 25 minutes per stop to reach the charger and wait for a free post."""
    kwh = (p.get("kmMes") or 1000) * c["kwh_100km"] / 100
    stops = (p.get("kmMes") or 1000) / max(80.0, (c.get("ev_range_km") or 250) * .6)
    return kwh / 30 + stops * .42


def _plan_rate(c, st, snap, promos):
    """Monthly rate of the financing plan the payment step would offer for this car: the cheapest of the market
    rate, the brand's captive-bank rate and an active campaign rate on the negotiated price. The card warning used
    to quote the market rate while the plan offered the captive bank's — Sr. José was warned R$ 1.885 for a plan
    of R$ 1.618. A campaign priced on the list price is left out: its base price differs, so the rate alone does
    not say which option is cheaper; the payment step shows that campaign separately."""
    from . import rates as _rates
    i = (st["f"].get("taxa") if st["f"].get("taxa") is not None else DEFAULT_FINANCE["cdc_rate"]) / 100
    cap = _rates.captive_for(c["brand"], snap)
    if cap:
        i = min(i, cap["month_pct"] / 100)
    for pr in promos:  # the payment step offers the first matching campaign only
        if pr["brand"] != c["brand"]:
            continue
        if pr.get("model_ids"):
            if c["id"] not in pr["model_ids"]:
                continue
        elif pr["model"] and pr["model"].lower() not in c["model"].lower():
            continue
        if not pr["on_list_price"]:
            i = min(i, pr["rate_month_pct"] / 100)
        break
    return i


def _pv_parcela(parc_max, i, n=72):
    """What a monthly installment of parc_max finances over n months at monthly rate i
    (Price table, no fees — a ceiling for the ranking, not a loan offer)."""
    if not parc_max or not i:
        return 0.0
    return parc_max * (1 - (1 + i) ** -n) / i


def freight_estimate(c, st):
    """Estimated 0 km delivery freight (cegonha) for this car to the buyer's region,
    from data/freight.json — or None when the buyer's UF is unknown. An estimate only:
    the real freight varies by dealer and route, and many brands already include it in
    the list price, so it is shown as a separate line, never added to the financed total."""
    from .config import REGION
    uf = (st.get("p") or {}).get("uf") or ""
    reg = REGION.get(uf.upper())
    if not reg:
        return None
    try:
        table = json.loads((DATA_DIR / "freight.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    base = table.get("regioes", {}).get(reg)
    if base is None:
        return None
    extra = 0
    if c["body"] == "picapem":
        extra = table.get("adicional_picape_media", 0)
    elif c["body"] in ("picape", "picapei"):
        extra = table.get("adicional_picape_compacta", 0)
    nomes = {"N": "Norte", "NE": "Nordeste", "CO": "Centro-Oeste", "SE": "Sudeste", "S": "Sul"}
    return {"valor": base + extra, "regiao": nomes.get(reg, reg), "uf": uf.upper(),
            "estimativa": True,
            "nota": "Estimativa de frete (cegonha): varia por concessionária e rota, e muitas marcas já incluem o frete no preço de tabela. Confirme com a concessionária."}


def limite_preco(st, i=None):
    """What the buyer can actually pay for the car: the price ceiling they typed, or the
    cash + trade-in they hold plus what the installment limit finances over 72 months —
    whichever is higher. A buyer with R$ 186.942 in hand (R$ 35 mil + R$ 151.942 de troca)
    and a R$ 4.500 installment limit can afford far more than a R$ 150.000 ceiling. i is
    the monthly plan rate; without one the market rate is used (conservative: captive
    rates only lower it)."""
    from . import rates as _rates
    p = st.get("p") or {}
    orc = p.get("orc") or 0
    parc_max = p.get("parcMax") or 0
    if not parc_max:
        return orc
    if i is None:
        i = _rates.snapshot()["market_avg"]["month_pct"] / 100
    down = max(0.0, (p.get("cash") or 0) + (st.get("_trade_net") or 0))
    emplac = (st.get("c") or {}).get("emplac", 0) or 0
    return max(orc, down + _pv_parcela(parc_max, i) - emplac)


def _is_fleet_version(c):
    """Fleet/PcD trims — today the six 'Sense' versions (Polo, T-Cross, Virtus MT/AT,
    Kicks, Versa Sense): sold mainly to PcD buyers and companies, so a retail PF
    buyer may not be able to buy one at that price at all. One place to add a
    future fleet trim. A None car (an id the active catalog no longer carries —
    e.g. a round-42 discontinued version in a stale rec list) is not a fleet
    version: since round 42, car_by_id can legitimately miss, and a miss must
    never become a 500 (same doctrine as the audit-#5 stale-input guard)."""
    if c is None:
        return False
    return bool(re.search(r"\bsense\b", c.get("version", "") or "", re.I))


def _brand_dep_ranges(cat):
    """Per-brand depreciation range: (min, max, n) of the annual value loss across the brand's models with
    depreciation MEASURED in real listings (dep_source "anuncios"). A single measured model is not a range,
    and estimates / press-study blends do not count. Round 16, item 7."""
    out = {}
    for c in cat:
        if c.get("dep_source") == "anuncios":
            out.setdefault(c["brand"], []).append(c["dep_rate"])
    return {b: (min(v), max(v), len(v)) for b, v in out.items() if len(v) >= 2}


def _revenda_peer_map(cat):
    """The rival each car names in its Revenda detail (round 17, item 9): the same brand and body group, annual loss
    at least 1pp apart (on the rounded % the card shows), biggest gap wins, closest price breaks ties. A Tera names
    the T-Cross Sense and vice versa — the mechanism is general, it works for any pair in the response. Display
    only: the text never enters the score."""
    by_key = {}
    for c in cat:
        by_key.setdefault((c["brand"], _gk(c)), []).append(c)
    out = {}
    for c in cat:
        mine = round(c["dep_rate"] * 1000) / 10
        cands = [o for o in by_key.get((c["brand"], _gk(c)), []) if o["id"] != c["id"]
                 and abs(round(o["dep_rate"] * 1000) / 10 - mine) >= 1.0]
        if not cands:
            continue
        out[c["id"]] = min(cands, key=lambda o: (-abs(o["dep_rate"] - c["dep_rate"]), abs(o["price"] - c["price"]), o["id"]))
    return out


def _revenda_peer_name(peer):
    """'T-Cross Sense', 'Nivus Comfortline' — model plus trim; a version that starts with an engine ('1.0 MPI')
    reads as the model alone."""
    first = (peer["version"] or "").split()[0]
    return f"{peer['model']} {first}" if first and not first[0].isdigit() else peer["model"]


def recommend(st):
    """Scores every catalog version 0-100 for the buyer and explains the score in plain language.

    score = 100 x fit^0.6 x cuts. 'fit' is the priority-weighted average of seven 0-1 attributes (reviews only when there are any);
    'cuts' are multipliers for conflicts with stated needs (budget, seats, gearbox, body type...).
    Each cut is reported as the points it removed, so base - sum(losses) = final score."""
    from .reviews import ranking as reviews
    from .specs import score as spec_score
    from . import rates as _rates
    _snap, _promos = _rates.snapshot(), _rates.promotions()  # once per ranking: the warning must use the plan's rate
    p, cat = st["p"], catalog()
    pr = {k: p["pr"].get(k, 0) for k in ATTR_NAMES}  # sessions saved before 'avaliacoes' existed weigh it 0
    reps = reviews.build()["cars"]
    from .reviews import importers
    ncap = importers.safety_for_all()
    recalls = importers.recalls_index()
    use = [(lambda a: (a["fuel"] + a["service"]) / 12)(annual_costs(c, st, use_quote=False)) for c in cat]
    own = [own_cost_month(c, st) for c in cat]
    groups = {}
    for c, o in zip(cat, own):
        g = groups.setdefault(_gk(c), {"economia": [], "espaco": [], "desempenho": [], "revenda": []})
        g["economia"].append(round(o, 2)); g["espaco"].append(c["trunk_l"]); g["revenda"].append(c["dep_rate"])
        if c["fuel"] not in ("phev", "ev"):  # 300-400 hp plug-ins would make a 175 hp SUV look weak: the typical rival is a combustion/hybrid one
            g["desempenho"].append(c["hp"])
    # cost is compared across every body type the buyer marked: a compact pickup and a mid-size one compete for the same money.
    # Round 16, item 4 — tested and REJECTED: comparing economia within the body group only (like espaco/desempenho)
    # lifts João's Hilux SR 13th -> 11th locally (base 72 -> 82, economia "médio" -> "ótimo") but reorders 12 of the
    # 18 personas' #1 (Paulo top-10 overlap 3/10, José 5/10, Fernanda 6/10) and flips Irene's #1 to the Poer, breaking
    # the round-16 item-1 guard. The Hilux stays out of the top 10 because the entry SR trim (no Latin NCAP, simple
    # equipment) and the monthly outlay (R$ 6.103, 44% of income) are the real drags, not the pooled comparison.
    marked = set(p.get("corp") or [])
    pool_own = [round(o, 2) for c, o in zip(cat, own) if c["body"] in marked] if marked else []
    pool_med = median(pool_own) if pool_own else None
    used_rank = None
    used_ref_price = 0.0  # the trade-in model's reference new price (same row as used_rank)
    used_tradein = None  # "Brand Model" of the trade-in, for the round-17 item-4 cut reason
    u_ = st.get("u") or {}
    limite_geral = limite_preco(st, _snap["market_avg"]["month_pct"] / 100)
    if u_.get("tem") and u_.get("family_id"):
        import csv as _csv
        for r_ in _csv.DictReader(open(DATA_DIR / "used_families.csv", encoding="utf-8")):
            if r_["family_id"] == u_["family_id"]:
                used_rank = body_rank(r_["body"], float(r_["ref_new_price"] or 0), r_["model"])
                used_ref_price = float(r_["ref_new_price"] or 0)
                used_tradein = f"{r_['brand']} {r_['model']}"
        # only push upward if the buyer can actually afford a few cars of the current car's class
        if used_rank and sum(1 for c_ in cat if body_rank(c_["body"], c_["price"], c_["model"]) >= used_rank
                             and (not p.get("corp") or c_["body"] in p["corp"]) and neg_price(c_, st) <= limite_geral) < 3:
            used_rank = None
    pool_attr = {"espaco": [c["trunk_l"] for c in cat if c["body"] in marked], "desempenho": [c["hp"] for c in cat if c["body"] in marked],
                 "revenda": [c["dep_rate"] for c in cat if c["body"] in marked]} if marked else None
    pool_txt = " e ".join(dict.fromkeys("dos sedãs" if b == "sedan" else PEER_NAME[PEER_GROUP.get(b, b)] for b in sorted(marked))) if marked else None
    # Round 16, item 7 — per-brand depreciation range (see _brand_dep_ranges): min–max annual loss across the
    # brand's models with depreciation MEASURED in real listings. Live, BYD measures 10,3% (Dolphin) to 18,3% (Shark).
    _brand_dep = _brand_dep_ranges(cat)
    _revenda_peers = _revenda_peer_map(cat)  # round 17, item 9: the rival each card names in its Revenda detail
    # Nearest-dealership rule (regra-rede-mais-proxima §3): the distance to the
    # nearest store is a property of the BRAND, not of the version — compute it
    # once per brand for this buyer and reuse it for every car of the brand in
    # the loop below. sem_dados brands (no base, incomplete base, no buyer
    # city) simply get no cut.
    from . import extras as _ex
    _dealer_km = {b: _ex.nearest_dealer(b, p.get("uf"), p.get("cidade"))
                  for b in {c["brand"] for c in cat}}
    def _run(dkm, alivio_ref=None, coleta=None):
        """One scoring pass over the catalog with a given brand -> nearest-dealer
        map: the stored base's answers, or (round 20, item 3) the same map
        enriched with Google Places distances for incomplete-base brands in
        the result set. Everything else is identical between passes, so a
        re-run changes only the distance cuts and their texts.

        Round 39: alivio_ref is the frozen total-cost reference (see the
        pre-rule pass in recommend()); when given, a car whose installment
        breaks the limit but whose effective monthly outlay fits the
        reference budget takes the installment cut at factor 1.0 with the
        reason naming the reference. coleta, when given, collects per-car
        {bolso_ef, elegivel_ref, nome} for that pre-rule pass."""
        out = []
        _corte_bolso = {}  # round 19, item 1b: per-car wallet-cut flag, read by the post-sort pass below
        for c, u, o in zip(cat, use, own):
            gk = _gk(c)
            ge = pool_own if (pool_own and c["body"] in marked) else groups[gk]["economia"]
            lo, hi = min(ge), max(ge)
            resale = max(0, 1 - (c["dep_rate"] - .07) / .15)
            newcomer = c["brand"] in NEWCOMERS and c["dep_source"] != "anuncios"
            _br = _brand_dep.get(c["brand"])  # round 16, item 7: (min, max, n) measured dep across the brand, or None
            if newcomer:  # resale of a brand new to Brazil is a guess: half weight until real resale data exists
                resale = .5 * resale + .5 * max(0, 1 - (median(groups[gk]["revenda"]) - .07) / .15)
            med_e = median(ge)
            k_e = 1.5 if p.get("app") else 2.5  # a driver's cost is his margin: keep the scale open so R$ 1,000/month still counts
            n = {"economia": min(1.0, max(0.0, .5 + (med_e - o) / med_e * k_e)) if med_e else .5, "seguranca": c["safety"] / 5,
                 "espaco": min(1, (min(c["trunk_l"], 650) - 200) / 450 * .7 + (.3 if c["seats"] > 5 else 0) + .1)
                           if not (p["pessoas"] > 5 and c["seats"] > 5) else
                           min(1, .35 * {"adulto": 1, "adolescente": .75, "crianca": .45}.get(c.get("third_row"), .6)
                               + .35 * min(1, max(0, ((c.get("trunk7_l") or 150) - 40) / 260)) + .3),
                 "tecnologia": c["tech"] / 5, "desempenho": min(1, max(0, (c["hp"] - 70) / 180)),
                 "revenda": resale}
            sp = c.get("spec") or {}
            t_spec, s_spec = spec_score.tech(sp), spec_score.safety(sp)
            wb_score, space_txt = spec_score.space_extra(sp)
            pw_score, perf_txt = spec_score.performance_extra(sp, c["hp"])
            if t_spec:  # equipment read from the official sheet replaces the 1-5 estimate
                n["tecnologia"] = t_spec[0]
            if wb_score is not None:
                n["espaco"] = .75 * n["espaco"] + .25 * wb_score
            if pw_score is not None:
                n["desempenho"] = .5 * n["desempenho"] + .5 * pw_score
            sr = ncap.get(c["id"])
            if sr:  # measured crash and safety-assist results replace the catalog's 1-5 equipment rating
                n["seguranca"] = sr["score"] / 100
                if sr.get("stars") is not None:
                    n["seguranca"] = min(n["seguranca"], {5: 1, 4: .8, 3: .6, 2: .4, 1: .25, 0: .1}.get(sr["stars"], 1))
                    if sr["stars"] == 5:  # a recent 5-star result is the best a buyer can get
                        n["seguranca"] = max(n["seguranca"], .92)
            elif s_spec:
                n["seguranca"] = s_spec[0]
            from . import extras as _ex
            twin = _ex.safety_twin(c)
            if not sr:  # without a Latin NCAP result, equipment alone stays below a tested 4-5 star car
                n["seguranca"] = min(n["seguranca"], .6 if pr.get("seguranca", 0) >= 4 else .78)
            rep = reps.get(c["id"])
            if rep:  # without reviews the attribute is left out and the other priorities share its weight
                n["avaliacoes"] = rep["reputacao"] / 100
            gk = _gk(c)
            g, peers = groups[gk], PEER_NAME[gk]
            pooled = pool_attr is not None and c["body"] in marked
            # resale compares across every type the buyer marked; space and power only make sense against the same type
            # (power too: a buyer who marked compact and mid-size SUVs compares engines across both)
            gp = {"espaco": g["espaco"], "desempenho": g["desempenho"], "revenda": pool_attr["revenda"] if pooled else g["revenda"]}
            typ = {k: median(v) if v else (c["hp"] if k == "desempenho" else 0) for k, v in g.items()}  # the typical rival of the same type
            if pooled:
                typ["revenda"] = median(gp["revenda"])
            share = {"economia": _share_better(round(o, 2), ge, False), "espaco": _share_better(c["trunk_l"], gp["espaco"], True),
                     "desempenho": _share_better(c["hp"], gp["desempenho"], True), "revenda": _share_better(c["dep_rate"], gp["revenda"], False)}
            level = {k: _peer_level(share[k]) if k in RELATIVE_ATTRS else _level(n[k]) for k in n}
            # a few percent from the typical rival is not weak nor excellent: the label needs a real difference
            ratio = {"espaco": c["trunk_l"] / max(1, typ["espaco"]), "desempenho": c["hp"] / max(1, typ["desempenho"]),
                     "revenda": typ["revenda"] / max(.01, c["dep_rate"])}
            for k, r_ in ratio.items():
                if level[k] == "fraco" and r_ >= .88:
                    level[k] = "médio"
                elif level[k] == "ótimo" and r_ <= 1.08:
                    level[k] = "bom"
                elif level[k] in ("bom", "ótimo") and k in ("espaco", "desempenho", "revenda") and r_ < 1.02:
                    level[k] = "médio"  # at the typical rival's level: average, not good
            # monthly cost: a label that flips with a couple of percent (or with the holding period) is noise; weak needs ~18% above typical
            r_e = median(ge) / max(1.0, o)
            if level.get("economia") == "fraco" and r_e > .85:
                level["economia"] = "médio"
            elif level.get("economia") == "ótimo" and r_e < 1.08:
                level["economia"] = "bom"
            if p["pessoas"] >= 5 and c["model"] in MINICARS:  # three adults in the back of a city car ride shoulder to shoulder
                level["espaco"] = min(level["espaco"], "médio", key=["fraco", "médio", "bom", "ótimo"].index)
            if p["pessoas"] >= 6 and c["seats"] >= 7:  # a big family measures space by the third row, not by the boot
                row3 = (_seven_seats().get(c["id"]) or {}).get("third_row")
                if row3:
                    level["espaco"] = {"adulto": "ótimo", "adolescente": "bom", "criança": "médio", "crianca": "médio"}.get(row3, level["espaco"])
            if rep:
                level["avaliacoes"] = reviews.level(rep["reputacao"])
                if rep["confianca"] == "baixa" or not rep.get("especialistas"):  # thin evidence: never more than "bom"
                    level["avaliacoes"] = min(level["avaliacoes"], "bom", key=["fraco", "médio", "bom", "ótimo"].index)
                its = (rep.get("especialistas") or {}).get("itens") or []
                import re as _re
                pos = [_re.match(r"(\d+)º de (\d+)", i.get("nota_original") or "") for i in its]
                if pos and all(m_ and m_.group(1) == m_.group(2) for m_ in pos):  # last in every comparison it was in
                    level["avaliacoes"] = min(level["avaliacoes"], "médio", key=["fraco", "médio", "bom", "ótimo"].index)
                cr = rep.get("consumidores")
                if cr and cr["nota"] < 6:  # owners' complaints badly handled ("Ruim" on Reclame Aqui)
                    level["avaliacoes"] = min(level["avaliacoes"], "fraco" if cr["nota"] < 5 else "médio", key=["fraco", "médio", "bom", "ótimo"].index)
            if sr:
                level["seguranca"] = "ótimo" if sr["score"] >= 85 else "bom" if sr["score"] >= 70 else "médio" if sr["score"] >= 50 else "fraco"
                if sr.get("stars") == 5:
                    level["seguranca"] = "ótimo"
                if sr.get("stars") is not None:  # the stars are what buyers know: never call a 0-2 star car good
                    level["seguranca"] = {5: level["seguranca"], 4: min(level["seguranca"], "bom", key=["fraco", "médio", "bom", "ótimo"].index),
                                          3: "médio"}.get(sr["stars"], "fraco")
            elif pr.get("seguranca", 0) >= 4:  # no recent crash test: never better than "médio" for a safety-minded buyer
                level["seguranca"] = min(level["seguranca"], "médio", key=["fraco", "médio", "bom", "ótimo"].index)
            if not sr and twin:  # a crash test of the same car sold abroad is a useful hint, weighed less than Latin NCAP
                if twin["estrelas"] <= 2:
                    level["seguranca"], n["seguranca"] = "fraco", min(n["seguranca"], .3)
                elif twin["estrelas"] == 3:
                    level["seguranca"], n["seguranca"] = "médio", min(n["seguranca"], .55)
                elif twin["programa"] == "Latin NCAP":
                    pass
                else:
                    level["seguranca"] = max(level["seguranca"], "bom", key=["fraco", "médio", "bom", "ótimo"].index)
                    n["seguranca"] = max(min(n["seguranca"], .78), .72)
            # relative levels also move the score, so what the screen calls weak is what loses points
            for k in ("espaco", "desempenho", "revenda"):
                n[k] = .5 * n[k] + .5 * {"ótimo": 1, "bom": .75, "médio": .5, "fraco": .2}[level[k]]
            if rep:
                n["avaliacoes"] = min(n["avaliacoes"], {"ótimo": 1, "bom": .8, "médio": .6, "fraco": .35}[level["avaliacoes"]])
                if not rep.get("especialistas"):  # only the brand's after-sales reputation: it says little about this car
                    n["avaliacoes"] = min(n["avaliacoes"], .7)
            pw = {k: pr[k] * (2.0 if p.get("app") and k == "economia" else 1) for k in n}  # a driver's margin is the cost per km
            w = sum(pw.values())
            sc0 = sum(pw[k] * n[k] for k in n) / w if w else .5
            P = neg_price(c, st)
            pcd = pcd_exemption(c, st) if p.get("pcd") else None  # breakdown for the card; P already has the exemption
            elet = c["fuel"] in ("hev", "phev", "ev")

            # bonuses (added to fit) and cuts (multipliers): (factor or delta, full reason, short reason)
            bonus = []
            if p["uso"] == "terra" and c["body"] in ("picape", "picapem"):
                bonus.append((.08, "Picape ajuda no uso em estrada de terra", "ser picape no uso rural"))
            if p["uso"] == "terra" and ("4x4" in c["version"].lower() or "awd" in c["version"].lower()):
                bonus.append((.05, "Tração 4x4: mais segura no barro e em subida de terra", "ter 4x4"))
            ice_sib = [oo for cc, oo in zip(cat, own) if cc["brand"] == c["brand"] and cc["model"] == c["model"]
                       and cc["fuel"] in ("ice", "diesel", "mhev")]
            # the electrified bonus only when it does not cost more to have than the combustion version (or the typical rival)
            cheap_enough = o <= (min(ice_sib) if ice_sib else median(ge))
            if p["uso"] == "cidade" and elet and cheap_enough and not (c["fuel"] == "phev" and not p["recarga"]):
                bonus.append((.05, "Eletrificado economiza mais no trânsito da cidade", "ser eletrificado na cidade"))
            cuts = []
            warn_ev = warn_bolso = warn_renda20 = None
            a_run = annual_costs(c, st, P, use_quote=False)
            run_m = (a_run["ins"] + a_run["ipva"] + a_run["fuel"] + a_run["service"]) / 12
            down = max(0.0, (p.get("cash") or 0) + (st.get("_trade_net") or 0))
            fin = max(0.0, P + st["c"].get("emplac", 0) - down)
            i_plan = _plan_rate(c, st, _snap, _promos)  # the rate the payment step would offer, not the market average
            lo_est = loan(fin, i_plan, int(st["f"].get("prazo") or 48), st["f"].get("tarifas") or DEFAULT_FINANCE["fees"]) if fin > 0 else None
            parc_est = lo_est["parc"] if lo_est else 0.0  # the same loan the payment step builds: IOF and fees included
            parc_max = p.get("parcMax") or 0
            # Round 15, item 6b — the shortest term whose installment fits the limit (0 = cash covers it,
            # None = no limit stated, or not even 72x fits). The #1 rule reads this: the best car whose
            # 48x (the buyer's chosen term) fits is #1; when no near-tie car fits, #1 stays the best
            # match and the response names the term it needs instead.
            prazo_cabe, parc_prazo_cabe, parc_72x = None, None, None
            if parc_max and fin > 0:
                for _nn in (24, 36, 48, 60, 72):
                    _lp = loan(fin, i_plan, _nn, st["f"].get("tarifas") or DEFAULT_FINANCE["fees"])["parc"]
                    if _lp <= parc_max:
                        prazo_cabe, parc_prazo_cabe = _nn, _lp
                        break
                parc_72x = loan(fin, i_plan, 72, st["f"].get("tarifas") or DEFAULT_FINANCE["fees"])["parc"]
            elif parc_max:
                prazo_cabe, parc_prazo_cabe = 0, 0.0
            # Round 39 — the effective monthly outlay: the installment the buyer would actually
            # pay (the shortest term that fits his limit; 72x when no term fits — the round-17
            # notion) plus the monthly running cost (insurance, IPVA, fuel, service). It feeds
            # the total-cost relief in the installment cut below and, via coleta, the reference
            # budget of the pre-rule pass.
            bolso_ef = None
            if parc_max:
                _parc_ef = parc_prazo_cabe if prazo_cabe is not None else parc_72x
                if _parc_ef is not None:
                    bolso_ef = _parc_ef + run_m
            # Round 16, item 5 — the three affordability cuts below (installment over the limit / monthly outlay over
            # 35% of income / price over the affordability ceiling) all measure the SAME constraint, the wallet, so
            # they are collected here and only the WORST of them (smallest factor) moves the score; the others stay
            # visible in the explanation with 0 points and a note (see the flush after the over-limite cut).
            afford, afford_absorbed = [], set()
            if parc_max and parc_est > parc_max:
                over_p = parc_est - parc_max
                f = .4 if parc_est > parc_max * 1.3 else 1 - .5 * over_p / (parc_max * .3)
                n_cur = int(st["f"].get("prazo") or 48)
                fit_n = next((nn for nn in (24, 36, 48, 60, 72) if nn > n_cur and fin > 0
                              and loan(fin, i_plan, nn, st["f"].get("tarifas") or DEFAULT_FINANCE["fees"])["parc"] <= parc_max), None)
                msg = f"Parcela estimada de {_brl(parc_est)} em {n_cur}x passa {_brl(over_p)} do seu limite de {_brl(parc_max)}"
                # Round 39 — total-cost relief (Breno's decision, 2026-12-18, reference B): the
                # installment limit stays the buyer's objective, but a car whose installment
                # breaks it can still fit the SAME total budget when its running cost is lower
                # (the classic case: an electrified car dearer to finance, cheaper to run).
                # When this car's effective monthly outlay fits the reference budget T — the
                # bolso_ef of the best car that fits the installment, frozen from the pre-rule
                # pass — the installment cut costs no points (round-18 precedent: a real fit
                # costs no points; a partial factor would be an invented number) and the card
                # says why, naming the reference and labelling the running cost an estimate.
                # The fit_n branch below keeps precedence: there the installment itself fits
                # at a longer term, a stronger claim than the total-cost one.
                alivio_msg = None
                if (alivio_ref is not None and not fit_n and bolso_ef is not None
                        and bolso_ef <= alivio_ref["bolso_ef"] and c["id"] != alivio_ref["id"]):
                    alivio_msg = (f"A parcela em {n_cur}x passa {_brl(over_p)} do seu limite, mas o custo total "
                                  f"estimado no mês (parcela + seguro, IPVA, combustível e revisões) fica em "
                                  f"{_brl(bolso_ef)} — o mesmo orçamento do {alivio_ref['nome']}, que cabe na "
                                  f"sua parcela e custa {_brl(alivio_ref['bolso_ef'])} no total.")
                if over_p <= 50:  # a few reais over the limit: a note, not a broken constraint
                    if alivio_msg:
                        afford.append((1.0, alivio_msg, "caber no custo total"))
                    else:
                        afford.append((max(f, .97), msg + " (diferença pequena)", "parcela no limite"))
                elif fit_n:  # Round 18, item 9 — score with the term the buyer will actually use.
                    # The 48x the buyer picked does not fit, but the shortest longer term that does
                    # (fit_n — the same term already shown as prazo_cabe) is the term he will actually
                    # sign, so the installment at THAT term fits the limit and costs no points. The
                    # 48x gap stays visible as a warning — the message still names it and the term it
                    # needs — and the cut entry is kept at factor 1.0 so the message survives into
                    # warn/why (a 0-point cut never blocks "caber em tudo": its curto is a SOFT_CUTS
                    # one). Round 15, item 6b's .90 (~8 points) read as a failing grade for a
                    # legitimate work car (Anderson's #1: 73 while its 72x, R$ 1.986, fits his
                    # R$ 2.200 limit). Buyers whose 48x already fits never reach this branch (no cut
                    # at all); buyers for whom even 72x does not fit still take the .85 / f cuts below.
                    lp = loan(fin, i_plan, fit_n, st["f"].get("tarifas") or DEFAULT_FINANCE["fees"])["parc"]
                    afford.append((1.0, msg + f"; em {fit_n}x fica {_brl(lp)} e cabe", "precisar de prazo maior"))
                elif alivio_msg:  # Round 39: fits the reference total budget — no points lost (see above)
                    afford.append((1.0, alivio_msg, "caber no custo total"))
                elif n_cur < 72 and fin > 0 and (l72 := loan(fin, i_plan, 72, st["f"].get("tarifas") or DEFAULT_FINANCE["fees"])["parc"]) <= parc_max * 1.05:
                    afford.append((max(f, .85), msg + f"; em 72x fica {_brl(l72)}, só {_brl(l72 - parc_max)} acima", "precisar de prazo maior"))
                else:
                    afford.append((f, msg, "passar da parcela que cabe"))
            renda = p.get("renda") or 0
            _renda_cut = False  # round 39: read by the coleta below (a reference may not trip this cut)
            # the business, not the household, pays work fuel and service (an MEI's business and pocket are the same money)
            work = p.get("app") or venda_direta(st)
            bolso = parc_est + run_m - ((a_run["fuel"] + a_run["service"]) / 12 if work else 0)
            if renda and bolso > .35 * renda and p.get("app"):  # a driver lives off the car: a note, not points
                warn_bolso = f"Parcela, seguro e IPVA: {_brl(bolso)} por mês, {bolso / renda:.0%} da renda (sem combustível e revisões): aperta o orçamento"
            elif renda and bolso > .35 * renda:  # parcel + running costs above ~35% of income
                _renda_cut = True
                # squeezes the household; for a driver whose car costs less than the typical rival per month, the energy saved pays it
                share_r = bolso / renda
                afford.append((max(.6, 1 - (share_r - .35) * 1.5), (f"Parcela, seguro e IPVA: {_brl(bolso)} por mês, {share_r:.0%} da renda (sem combustível e revisões, do trabalho): aperta o orçamento"
                              if work else f"Sai do bolso {_brl(bolso)} por mês, {share_r:.0%} da renda: aperta o orçamento"),
                             "apertar o orçamento"))
            # Round 17, item 11a — the 20% income alert Josefa asked for: a WARNING, not a cut and not a
            # score change (the 35% bolso cut above still does the scoring). The installment the buyer
            # would actually pay: the shortest term that fits her limit, else the smallest one (72x),
            # else the 48x estimate when no limit was stated; cash (0) never warns.
            if renda:
                _parc_pagar = parc_prazo_cabe if prazo_cabe else (parc_72x if parc_max else parc_est)
                if _parc_pagar and _parc_pagar > .20 * renda:
                    warn_renda20 = (f"A parcela de {_brl(_parc_pagar)} é {_parc_pagar / renda:.0%} da sua renda "
                                    f"— acima de 20%")
            limite = limite_preco(st, i_plan)
            if P > limite:
                over = P - limite
                f = .25 if P > limite * 1.15 else 1 - .5 * over / (limite * .15)
                from .buy import national_price as _np_
                base = ("pelo preço de venda direta" if venda_direta(st) and (p.get("vd") or 0) > 0 else
                        "pelo preço nacional" if _np_(c).get("origem") == "oferta_oficial" else "pelo preço de tabela") \
                    if st["f"].get("desc") is None else "já com %g%% de desconto" % st["f"]["desc"]
                msg = (f"Custa {_brl(over)} a mais do que você pode pagar: com a entrada de {_brl(down)} e a parcela "
                       f"de {_brl(parc_max)} em até 72x, o teto é {_brl(limite)} (você informou {_brl(p['orc'])})"
                       if limite > p["orc"] else
                       f"Custa {_brl(over)} a mais que o seu limite de {_brl(p['orc'])} ({base})")
                afford.append((f, msg, "passar do orçamento"))
            # Round 16, item 5 (flush) — apply only the WORST affordability cut: the three all measure the wallet, so
            # multiplying them made the list read as a failing grade (Rafael's #1: 85 base, −8 for the longer term and
            # −13 for the budget = 64, although the recommendation was right). The others are appended with factor 1.0
            # so they stay visible in the explanation (0 points + note) and in the warnings; a hard one that is absorbed
            # still counts against "fits everything" (afford_hard), so a car over the ceiling never gains the +5.
            afford_hard = False
            if afford:
                afford.sort(key=lambda t: t[0])
                cuts.append(afford[0])
                for _f, _full, _short in afford[1:]:
                    cuts.append((1.0, _full, _short))
                    afford_absorbed.add(_full)
                    afford_hard = afford_hard or _short not in SOFT_CUTS
            if coleta is not None:
                # Round 39, pre-rule pass: what recommend() needs to freeze the reference
                # budget — this car's effective outlay, and whether it could BE the
                # reference (fits the installment at some term, under the affordability
                # ceiling, and clear of the 35%-of-income cut).
                coleta[c["id"]] = {"bolso_ef": bolso_ef,
                                   "elegivel_ref": bool(prazo_cabe is not None and P <= limite and not _renda_cut),
                                   "nome": f"{c['brand']} {c['model']} {c['version']}"}
            # Round 15, item 5 — DECISION: keep the affordability ceiling (limite_preco = what the buyer
            # can actually pay: cash + trade-in + what the installment limit finances over 72x), do NOT
            # hard-cap at orc — that would re-break João (R$ 35 mil + R$ 150 mil of trade-in against a
            # R$ 150 mil cap). But never show a car above the stated cap in silence: when P is over orc
            # yet inside the affordability ceiling, the card says why, naming the cap and the math.
            orc_explicacao = None
            _orc = p.get("orc") or 0
            if _orc and P > _orc and P <= limite:
                orc_explicacao = (f"Passa {_brl(P - _orc)} do teto de {_brl(_orc)} que você informou, mas aparece porque "
                                  f"cabe no que você pode pagar: entrada de {_brl(down)} (dinheiro + troca) e parcela de até "
                                  f"{_brl(parc_max)} em até 72x, teto de {_brl(limite)}.")
            # Round 18, item 6a — a car buried by a GENUINE affordability cut (its
            # effective price is over BOTH the typed ceiling and the affordability
            # ceiling limite_preco, so the "passar do orçamento" cut really fired)
            # says why in ONE line on the card, instead of only sinking in the
            # ranking (Eduardo's Corolla Cross XRX Hybrid: 79th, score 30, with the
            # reason split across a parcela warning and an absorbed 0-point cut).
            # Display only: no score, cut or price changes. Cars merely over the
            # typed ceiling but inside what the buyer can pay keep orc_explicacao
            # (round 15, item 5) and do NOT get this line.
            fora_do_teto = None
            if _orc and P > _orc and P > limite:
                fora_do_teto = (f"Fora do teto: {_brl(P)} contra o teto de {_brl(_orc)} que você informou "
                                f"— e acima do que cabe no seu bolso ({_brl(limite)} com a sua entrada e parcela).")
            elif _orc and c["price"] > _orc and P <= _orc and vd_pct(c, st) > 0:
                # the list price is over the cap but the discount brings the price under it: the reason
                # the car shows is the discount, not the affordability ceiling (Irene's Toro: list
                # R$ 220.490, 18% producer discount, effective R$ 180.802 against a R$ 200 mil cap).
                _vd = vd_pct(c, st)
                orc_explicacao = (f"O preço de tabela ({_brl(c['price'])}) passa {_brl(c['price'] - _orc)} do seu teto "
                                  f"de {_brl(_orc)}, mas com o desconto de venda direta ({f'{_vd:g}'.replace('.', ',')}%) "
                                  f"sai por {_brl(P)} — abaixo do teto.")
            if p["pessoas"] > c["seats"]:
                cuts.append((.2, f"Tem {c['seats']} lugares e você precisa de {p['pessoas']}", "ter poucos lugares"))
            if p.get("sete_lugares") and c["seats"] < 7:
                cuts.append((.2, "Tem 5 lugares e você precisa de 7 lugares (3ª fileira)", "ter poucos lugares"))
            if p["corp"] and c["body"] not in p["corp"]:
                cuts.append((.6, f"É {_body_lc(c['body'])}, fora dos tipos que você pediu ({', '.join(_body_lc(b) for b in p['corp'])})",
                             f"ser {_body_lc(c['body'])}"))
            if p["comb"] == "eletrificado" and not elet:
                cuts.append((.55, "Não é híbrido nem elétrico, como você prefere", "não ser eletrificado"))
            if p["comb"] == "flex" and (not c["flex"] or "só etanol" in c.get("version", "").lower()):
                cuts.append((.6, "Não é flex: o motor só aceita etanol" if c["flex"] else "Não é flex, como você prefere", "não ser flex"))
            if "só etanol" in c.get("version", "").lower() and p["comb"] != "flex":
                # an ethanol-only car is a bad first car, a bad PcD car and a bad work car
                # for a driver — and a worse-than-flex choice for anyone else too (round 16,
                # item 8: Lucas and Bianca both have a trade-in, so the old "first car with
                # no trade-in" branch never fired and the ECO sat 5th/2nd with no warning).
                # The flex branch above already cut .6 when the buyer asked for flex, so
                # this branch never double-counts with it.
                if p.get("pcd"):
                    cuts.append((.6, "Motor só a etanol: com a isenção PcD, um carro que só aceita etanol limita onde você abastece e revende pior; prefira um flex",
                                 "ser só a etanol"))
                elif p.get("app"):
                    cuts.append((.6, "Motor só a etanol: rodando no aplicativo, você não pode escolher gasolina onde o etanol está caro ou não há posto",
                                 "ser só a etanol"))
                else:
                    cuts.append((.75, "Motor só a etanol: um flex dá mais escolha no posto e revende melhor",
                                 "ser só a etanol"))
            if _is_fleet_version(c) and not p.get("pcd"):
                # Round 16, item 2 — a fleet/PcD version must not lead for a retail PF
                # buyer: the T-Cross Sense was #1 for Camila, Bianca and Eduardo, all PF
                # without PcD, and the warning alone did not change the recommendation.
                # The .90 cut (same order as "precisar de prazo maior") demotes without
                # burying. PcD buyers (Sônia legitimately buys Sense) are not demoted.
                # Round 17, item 4 — DECISION (Breno approved the round-16 list, so
                # the change branch is implemented, not the "record as desired"
                # branch): the demotion now also applies to CNPJ buyers whose
                # trade-in/current car is a category above the Sense version
                # (Paulo: Compass suvm -> T-Cross Sense; Fernanda: City sedan ->
                # T-Cross Sense). "A category above" is the same body_rank the
                # "categoria abaixo" cut uses: strictly higher, or the same rank
                # with the trade-in's reference new price above the Sense version's
                # list price (same size class, dearer car — the City's R$ 135 mil
                # reference against the T-Cross Sense's R$ 119.990). A CNPJ buyer
                # whose trade-in is NOT a category above (Cícero's Uno, a hatch
                # below every Sense version) keeps the current behavior, and a
                # CNPJ buyer with no trade-in has nothing to compare against.
                _sense_rank = body_rank(c["body"], c["price"], c["model"])
                _tradein_above = bool(used_rank and (_sense_rank < used_rank
                                                     or (_sense_rank == used_rank
                                                         and (used_ref_price or 0) > c["price"])))
                if p.get("comprador", "pf") == "pf" or (p.get("comprador") == "cnpj" and _tradein_above):
                    if p.get("comprador") == "cnpj":
                        cuts.append((.90, f"Versão de frota/PcD: um degrau abaixo do seu {used_tradein} — para quem compra como empresa e já roda num carro de categoria acima, as versões de varejo fazem mais sentido",
                                     "ser versão de frota/PcD"))
                    else:
                        cuts.append((.90, "Versão de frota/PcD: perde pontos porque a loja pode não vendê-la no varejo para pessoa física",
                                     "ser versão de frota/PcD"))
            if p["comb"] == "diesel" and c["fuel"] != "diesel":
                cuts.append((.5, "Não é diesel, como você prefere", "não ser diesel"))
            if c["fuel"] == "ev" and not p["recarga"]:
                h = charge_hours(c, p)
                if p.get("app"):  # the hours are money for a driver: they are already in the monthly cost, not in points
                    warn_ev = (f"Sem tomada em casa: cerca de {h:.0f} horas por mês em carregadores públicos; "
                               f"a R$ 30 por hora parada, {_brl(h * 30)} de corridas perdidas já estão no custo mensal")
                else:
                    road = p["uso"] in ("misto", "estrada")
                    short = road and (c.get("ev_range_km") or 0) < 350  # short range on the road: charging stops on every trip
                    cuts.append((max(.75 if road else .8, 1 - h / (90 if road else 120)) * (.9 if short else 1),
                                 f"Sem tomada em casa: cerca de {h:.0f} horas por mês em carregadores públicos"
                                 + (", e nas viagens a recarga depende da rede da estrada" if road else "")
                                 + (f"; com {int(c.get('ev_range_km') or 0)} km de autonomia, viagens pedem paradas" if short else ""), "não ter recarga em casa"))
            if c["fuel"] == "phev" and not p["recarga"]:
                cuts.append((.85, "Plug-in sem tomada em casa: roda quase sempre a gasolina, e você paga pela bateria sem usar",
                             "plug-in sem tomada"))
            if p["cambio"] == "auto" and c["trans"] == "manual":
                cuts.append((.35, "Câmbio manual, e você quer automático", "ter câmbio manual"))
            if p["cambio"] == "manual" and c["trans"] == "auto":
                cuts.append((.9, "É automático, e você prefere manual", "ser automático"))
            if p["uso"] == "terra" and c["body"] not in ("picape", "picapem", "suv", "suvm", "suvg"):
                cuts.append((.7, "Pouco adequado para estrada de terra (altura e suspensão)", "ser pouco adequado para terra"))

            if used_rank and not p.get("app") and body_rank(c["body"], c["price"], c["model"]) < used_rank:
                # Round 15, item 10 — the cut's weight now scales with the size of the step down.
                # Round 14's budget change widened the gate (limite_preco instead of orc), so the cut
                # started firing where it had not: Sr. José's City (compact sedan, one class below his
                # Corolla) lost 11 points and the Tiggo 7 took #1, although the City's own score had
                # risen 87 -> 88. One class down inside the same family is a small compromise, so it
                # costs ~4 points (.95, like the sibling "categoria abaixo" cut); two or more classes
                # down (a minicar after a mid-size SUV — Marcos's EX2) keeps the full .87.
                _gap = used_rank - body_rank(c["body"], c["price"], c["model"])
                cuts.append((.95 if _gap <= 1 else .87, f"É {_body_lc(c['body'])}{' compacto' if c['body'] == 'sedan' else ''}, categoria abaixo do seu carro atual, e o seu orçamento permite subir", "categoria abaixo da sua"))
            elif p["orc"] >= 150000 and P < .5 * p["orc"]:
                cuts.append((.95, f"Custa menos da metade do seu orçamento: categoria abaixo do que ele permite", "categoria abaixo da sua"))
            # for a driver, resale is already inside the cost per km: do not charge it twice
            stars = sr.get("stars") if sr else (twin["estrelas"] if twin else None)
            if pr.get("seguranca", 0) >= 4 and stars is not None and stars <= 1:  # 0-1 star crash test for a buyer who put safety first
                cuts.append((.70, f"Teste de colisão com {stars}★: proteção ruim, e segurança é prioridade para você", "nível fraco em segurança"))
            for k in [k for k in n if pr[k] >= 4 and level[k] == "fraco" and not (p.get("app") and k == "revenda")
                      and not (k == "seguranca" and stars is not None and stars <= 1 and pr.get("seguranca", 0) >= 4)]:
                cuts.append((.92, f"{ATTR_NAMES[k]}: nível fraco, e você marcou como importante", f"nível fraco em {ATTR_NAMES[k].lower()}"))
            # Nearest-dealership rule (regra-rede-mais-proxima §2-§3): past 50 km the
            # nearest store turns every service visit into a trip, so the score takes
            # a graduated cut — .95 up to 100 km, .90 up to 200 km, .85 beyond (at
            # most ~12 points: distance never dominates price or installment). It
            # fires only when a distance exists: a complete store base, or —
            # since round 20, item 3 — a Google Places answer for an
            # incomplete-base brand in the result set (nearest_dealer
            # returns sem_dados otherwise), it is a separate pocket from the wallet
            # cuts (not absorbed by the round-16 worst-pocket rule), and its curto is
            # in SOFT_CUTS — a far store is not a failure of fit, so the cut never
            # takes the +5 "cabe em tudo" bonus away.
            _nd = dkm.get(c["brand"]) or {}
            if not _nd.get("sem_dados") and _nd.get("distancia_km") is not None:
                _df = _ex.dealer_distance_factor(_nd["distancia_km"])
                if _df < 1.0:
                    cuts.append((_df, f"A concessionária {c['brand']} mais próxima fica a {_nd['distancia_km']} km ({_nd['cidade']}/{_nd['uf']})"
                             + (" — distância via Google" if _nd.get("via_google") else ""), "concessionária longe"))
            sc = min(1.0, sc0 + sum(b[0] for b in bonus))
            base0 = 100 * max(0, sc0) ** .6
            cur = 100 * max(0, sc) ** .6
            adj = [{"motivo": b[1], "curto": b[2], "pontos": None} for b in bonus]
            if bonus:
                adj[0]["pontos"] = cur - base0  # bonuses reported together on the first line
            for f, full, short in cuts:
                nxt = cur * f
                absorbed = full in afford_absorbed  # round 16, item 5: same wallet, already counted — visible, not multiplied
                adj.append({"motivo": full + (" (não soma na nota: só o maior corte de bolso pesa)" if absorbed else ""),
                            "curto": short, "pontos": nxt - cur, "orig": full})
                cur = nxt
            score = round(cur)
            base = round(base0)
            fits_all = not any(a["pontos"] < 0 and a["curto"] not in SOFT_CUTS and not a["curto"].startswith("nível fraco")
                               for a in adj if a["pontos"] is not None) and not afford_hard
            if fits_all:  # the "fits everything" bonus used to live only in the sort key, so the
                # displayed score did not order the list: fold it into the score, visibly.
                adj.append({"motivo": "Cabe em tudo que você pediu (orçamento, parcela, lugares e tipo)",
                            "curto": "caber em tudo", "pontos": 5})
                score = min(100, score + 5)
            shown = [a for a in adj if a["pontos"] is not None]
            for a in shown:
                a["pontos"] = round(a["pontos"])
            if shown:  # keep the arithmetic exact after rounding
                shown[-1]["pontos"] += score - base - sum(a["pontos"] for a in shown)
            adj = [a for a in adj if a["pontos"] is not None]

            cut_msgs = {full for _, full, _ in cuts}
            warn = [a["motivo"] for a in sorted(adj, key=lambda a: a["pontos"]) if a["pontos"] < 0 or a.get("orig", a["motivo"]) in cut_msgs]  # worst first
            if orc_explicacao:  # round 15, item 5: the over-orc explanation is a warning too, so the card shows it
                warn.append(orc_explicacao)
            if warn_ev:
                warn.append(warn_ev)
            if warn_bolso:
                warn.insert(0, warn_bolso)
            if warn_renda20:  # round 17, item 11a: right behind the 35% outlay warning
                warn.insert(1 if warn_bolso else 0, warn_renda20)
            if pcd and not pcd["elegivel"]:  # above the IPI/ICMS ceilings: the buyer pays full price
                warn.append(pcd["motivo"] + "; sem isenção de IPI/ICMS")
            if c["fuel"] == "ev" and p["kmMes"] > 2500:
                warn.append("Rodagem alta: recarga quase todo dia" if p["uso"] == "cidade" else "Rodagem alta: planeje paradas de recarga em viagens")
            if c["brand"] in NEWCOMERS:
                warn.append("Marca recente no Brasil: rede de concessionárias ainda em formação"
                            + ("" if c["dep_source"] in ("anuncios", "estudo") else " e revenda ainda sem histórico"))
            if c["dep_rate"] >= .17:
                warn.append(f"Desvaloriza mais rápido que a média: cerca de {c['dep_rate']:.0%} ao ano"
                            + (" (estimativa, sem histórico de revenda)" if c["dep_source"] == "estimativa" else
                               " (estimativa combinada com estudo de revenda da imprensa)" if c["dep_source"] == "estudo" else "")
                            + (f"; na {c['brand']}, de {_pct1(_br[0])} a {_pct1(_br[1])} ao ano conforme o modelo (medido em anúncios)" if _br else ""))
            if p["pessoas"] > 5 and c["seats"] > 5 and c.get("third_row") == "crianca":
                warn.append("3ª fileira serve só para crianças, segundo testes da imprensa")
            if p.get("app") and (c["model"] in UBER_COMFORT_OUT or f"{c['brand']} {c['model']}" in UBER_COMFORT_OUT):
                warn.append("Fora da lista do Uber Comfort em 2026: só roda como UberX")
            if p["pessoas"] >= 5 and c["model"] in MINICARS:
                warn.append("Banco traseiro estreito: três adultos atrás vão apertados")
            if "só etanol" in c.get("version", "").lower():
                warn.append("Motor só a etanol: não aceita gasolina; em viagem, confira se há etanol no caminho")
            if _is_fleet_version(c) and p.get("comprador", "pf") == "pf" and not p.get("pcd"):
                warn.append("Versão de frota/PcD: a loja pode não vender no varejo para pessoa física — confirme antes de contar com esse preço")
            from . import extras as _eqx
            eq = _eqx.equipment(c["id"])
            if eq and eq["aeb"] is False and pr.get("seguranca", 0) >= 4:
                warn.append("Esta versão não tem frenagem automática de emergência; as versões acima costumam ter")
            if c["ins_factor"] >= 1.2:
                warn.append("Modelo visado ou caro de reparar: seguro acima da média")
            if rep and rep["consumidores"] and rep["consumidores"]["reputacao"] in ("Ruim", "Não recomendada"):
                cr = rep["consumidores"]
                warn.append(f"Pós-venda da {c['brand']} mal avaliado pelos consumidores ({cr['fonte']}: "
                            f"{cr['nota']:.1f}".replace(".", ",") + f", {cr['reputacao']})")
            if sr and sr.get("stars") is not None and sr["stars"] <= 2 and pr.get("seguranca", 0) >= 4:
                warn.append(f"Latin NCAP: só {sr['stars']} estrela{'s' if sr['stars'] != 1 else ''}, e você marcou segurança como importante"
                            + (" (unidade testada feita na Tailândia; a versão brasileira tem mais itens de segurança)" if (c["brand"], c["model"]) in SAFETY_CAVEAT else ""))
            if sr and sr["adult_pct"] < 50:
                warn.append(f"Latin NCAP: proteção a adultos de só {sr['adult_pct']:.0f}% na versão mais básica testada")
            rc = recalls.get(c["id"])
            if rc:
                warn.append(f"{len(rc)} recall{'s' if len(rc) > 1 else ''} nos últimos 3 anos (o mais recente em "
                            f"{date.fromisoformat(rc[0]['started_on']):%m/%Y}): confira se a unidade foi atendida")


            _brand_txt = ""
            if _br:  # round 16, item 7: the brand range answers "how much does a BYD depreciate in 4 years" —
                # the range is the min–max annual loss across the brand's measured models, and the 4-year loss
                # compounds it: 1 − (1 − rate)⁴. Live, BYD measures 10,3% (Dolphin) to 18,3% (Shark), i.e. 35–55% in 4 years.
                _lo, _hi, _ = _br
                _brand_txt = (f"; na {c['brand']}, de {_pct1(_lo)} a {_pct1(_hi)} ao ano conforme o modelo "
                              f"(medido em anúncios) — em 4 anos, perde de {1 - (1 - _lo) ** 4:.0%} "
                              f"a {1 - (1 - _hi) ** 4:.0%} do valor")
            cargo = "caçamba" if c["body"] in ("picape", "picapem") else "porta-malas"
            _peer = _revenda_peers.get(c["id"])
            _peer_txt = ""
            if _peer:  # round 17, item 9: name the rival's measured loss, so "does the Tera lose more than the T-Cross?"
                # is answered on the card instead of across two cards
                _peer_txt = (f"; desvaloriza {'mais' if c['dep_rate'] > _peer['dep_rate'] else 'menos'} que o "
                             f"{_revenda_peer_name(_peer)} ({_pct1(_peer['dep_rate'])}/a)")
            ecopeers = pool_txt if (pool_own and c["body"] in marked) else peers
            detail = {"economia": f"~{_brl(o)}/mês para ter o carro, somando perda de valor, rendimento do dinheiro, seguro, IPVA, "
                                  f"energia e revisões{', já descontado o IR/CSLL' if lucro_real(st) else ''} "
                                  f"(típico {ecopeers}: {_brl(median(ge))})",
                      "seguranca": (f"Latin NCAP{' ' + str(sr['stars']) + ' estrela' + ('s' if sr['stars'] != 1 else '') if sr.get('stars') is not None else ''}: adultos {sr['adult_pct']:.0f}%, crianças {sr['child_pct']:.0f}%, pedestres e ciclistas "
                                    f"{sr['vru_pct']:.0f}%, assistências {sr['assist_pct']:.0f}% (versão mais básica testada)"
                                    + (f"; {SAFETY_CAVEAT[(c['brand'], c['model'])]}" if (c["brand"], c["model"]) in SAFETY_CAVEAT else "")) if sr else
                                   s_spec[1] if s_spec else (f"{twin['programa']} {twin['estrelas']}★ ({twin['ano']}) "
                                                             + ("na ficha do HB20, que cita hatch e sedã" if twin["programa"] == "Latin NCAP"
                                                                else f"para {twin['gemeo'].split(' (')[0]}, vendido em outro mercado")
                                                             if twin else "sem teste Latin NCAP recente") + "; " + (
                                   "airbags completos e frenagem automática" if c["safety"] >= 5 else
                                   "bom conjunto de airbags e assistências" if c["safety"] >= 4 else
                                   "itens de segurança essenciais" if c["safety"] >= 3 else "poucos itens de segurança"),
                      "espaco": (f"{c['seats']} lugares, " if c["body"] not in ("picape", "picapem") else "")
                                + f"{cargo} de {c['trunk_l']} L{space_txt} (típico {peers}: {typ['espaco']:.0f} L)"
                                + (f"; com os 7 lugares em uso, {c['trunk7_l']} L" if c.get("trunk7_l") and c["seats"] > 5 else "")
                                + (f"; 3ª fileira para {'adultos' if c['third_row'] == 'adulto' else 'adolescentes' if c['third_row'] == 'adolescente' else 'crianças'} (testes da imprensa)"
                                   if c.get("third_row") and c["seats"] > 5 else ""),
                      "tecnologia": t_spec[1] if t_spec else
                                    {5: "multimídia e assistentes completos", 4: "boa multimídia e conectividade"}.get(c["tech"], "equipamentos simples")
                                    + " (estimativa)",
                      "desempenho": f"{c['hp']} cv{perf_txt} (típico {peers}: {typ['desempenho']:.0f} cv)",
                      "revenda": f"perde cerca de {_pct1(c['dep_rate'])} do valor por ano (típico {peers}: {_pct1(typ['revenda'])}; "
                                 + (f"medido em {c['dep_n']} anúncios de seminovos)" if c["dep_source"] == "anuncios" else
                                    f"média da estimativa com um estudo da imprensa: {c['dep_study']['ret']:.0%} do preço de novo após {c['dep_study']['months']:.0f} meses)"
                                    if c["dep_source"] == "estudo" else
                                    "estimativa; marca recente, conta pela metade até haver anúncios suficientes)" if newcomer else "estimativa)") + _brand_txt + _peer_txt,
                      "avaliacoes": reviews.describe(rep) if rep else None}
            attrs = [{"nome": ATTR_NAMES[k], "nivel": level[k], "detalhe": detail[k], "peso": pr[k],
                      "comparado_com": (ecopeers.replace("dos ", "").replace("das ", "") if k == "economia" else PEER_NAME[gk][4:])
                                       if k in RELATIVE_ATTRS and not (k != "economia" and pooled) else (peers[4:] if k in RELATIVE_ATTRS else "escala absoluta")}
                     for k in sorted(n, key=lambda k: -pr[k]) if pr[k] > 0]
            if pr.get("avaliacoes", 0) > 0 and "avaliacoes" not in n:  # say so instead of silently dropping the buyer's weight
                attrs.append({"nome": ATTR_NAMES["avaliacoes"], "nivel": "sem dados", "peso": pr["avaliacoes"], "comparado_com": "",
                              "detalhe": "ainda não há avaliações de consumidores nem de imprensa para este modelo; o peso foi dividido entre as outras prioridades"})
            rank = {"ótimo": 3, "bom": 2, "médio": 1, "fraco": 0}
            why = [f"{ATTR_NAMES[k]} ({level[k]}): {detail[k]}"
                   for k in sorted([k for k in n if pr[k] > 0 and rank[level[k]] >= 2],
                                   key=lambda k: (-pr[k] * rank[level[k]], -pr[k]))[:3]]
            # Round 16, item 6 — a buyer who needs 7 seats asks first about the third row: who fits there and how much
            # boot is left with all seats up. The space attribute already carries it in its detail, but it only reaches
            # the card's "porquê" when space scores "bom" or better (Renata's Spin is "médio", so the answer never showed).
            # Name the verdict outright, first. The trigger is needing 7 seats (sete_lugares, or 6+ people): Renata has
            # 5 people + sete_lugares, so "pessoas >= 6" alone would miss her.
            if (p.get("sete_lugares") or p["pessoas"] >= 6) and c["seats"] >= 7 and c.get("third_row"):
                _who = {"adulto": "adultos", "adolescente": "adolescentes"}.get(c["third_row"], "crianças")
                _row3 = (f"3ª fileira: serve para {_who}"
                         + (f", com {c['trunk7_l']} L de porta-malas com os 7 lugares em uso" if c.get("trunk7_l") else "")
                         + " (testes da imprensa)")
                if not any("3ª fileira" in w for w in why[:3]):
                    why.insert(0, _row3)
            fc = fuel_cost(c, p, st["c"])
            if c["flex"] and fc["source"].startswith("etanol"):
                why.append("Flex: hoje o etanol compensa")
            selos = []  # short facts that must not be cut from the card
            if p["uf"] == "SP" and p["reg"] == "capital" and c["fuel"] in ("ev", "phev", "hev"):
                selos.append("Livre do rodízio em SP até 2030")
            elif p["uf"] == "SP" and p["reg"] == "capital":
                selos.append("Entra no rodízio de SP: 1 dia útil por semana no horário de pico")
            if (p.get("idade") or 0) >= 60:
                selos.append("Banco alto: fácil de entrar e sair" if c["body"] in ("suv", "suvm", "suvg", "minivan", "picape", "picapem")
                             else "Banco baixo: exige mais para entrar e sair")
            if p.get("app"):
                if c["model"] in UBER_COMFORT_2027_OUT or c["model"].split()[0] in UBER_COMFORT_2027_OUT:
                    selos.append("Sai do Uber Comfort em 11/01/2027: depois roda como UberX/99Pop")
                elif c["model"] in UBER_COMFORT_IN:
                    selos.append("Aceito no Uber Comfort (modelo 2023 ou mais novo)")
                else:  # only models on the Comfort list qualify: the rest run as UberX/99Pop, with lower fares
                    selos.append("Fora do Uber Comfort: roda como UberX/99Pop")
            if not sr and twin:
                selos.append(f"{twin['programa']} {twin['estrelas']}★ ({twin['ano']}) " + ("na ficha do HB20 (hatch e sedã)" if twin["programa"] == "Latin NCAP"
                                                                                       else "na versão de outro mercado"))
                if twin["estrelas"] <= 2:
                    warn.append(f"Sem Latin NCAP; o mesmo carro vendido como {twin['gemeo'].split(' (')[0]} teve só {twin['estrelas']} estrela no {twin['programa']} ({twin['ano']})")
            elif not sr:
                selos.append("Sem teste Latin NCAP recente")
            if elet:
                selos.append("Bateria com garantia de 8 anos")
            if pcd and pcd["elegivel"]:
                if pcd.get("icms") == "nao":
                    selos.append("Isenção PcD só de IPI (estimativa)")
                    # Round 17, item 11c — the ceiling reason is stated ONCE, on the
                    # highest-ranked car above it (see after the sort below): repeating
                    # it on every card put "R$ 120 mil" 99 times in Sônia's response.
                else:
                    selos.append("Isenção PcD: sem IPI e ICMS (estimativa)")
            if elet and not any("carregar" in x for x in warn) and (c["fuel"] == "hev" or p["recarga"]):
                why.append({"hev": "Híbrido: gasta bem menos no trânsito", "phev": "Plug-in: roda boa parte na tomada de casa",
                            "ev": "Elétrico: custo por km muito baixo com recarga em casa"}[c["fuel"]])

            losses = [a for a in adj if a["pontos"] < 0]
            gains = [a for a in adj if a["pontos"] > 0]
            weak = [ATTR_NAMES[k].lower() for k in n if pr[k] >= 3 and level[k] == "fraco"]
            top_k = max(n, key=lambda k: pr[k])
            mid_top = ATTR_NAMES[top_k].lower() if pr[top_k] >= 5 and level[top_k] == "médio" else None
            if not losses:
                summary = (f"Nota {score}: {fit_label(score).lower()} pelas suas prioridades"
                           + (f", com bônus por {gains[0]['curto']}." if gains else
                              "." if weak or mid_top else ", sem nenhum ponto de conflito."))
                if weak:
                    summary += f" Atenção: nível fraco em {' e '.join(weak)}."
                if mid_top:
                    summary += f" {mid_top.capitalize()}, sua maior prioridade, fica só em médio" + (
                        ": sem teste Latin NCAP recente." if top_k == "seguranca" and not sr and not twin else ".")
            else:
                parts = [f"{abs(a['pontos'])} por {a['curto']}" for a in losses]
                summary = (f"Nota {score}: pelas suas prioridades seria {base + sum(a['pontos'] for a in gains)}, mas perde "
                           + (", ".join(parts[:-1]) + " e " + parts[-1] if len(parts) > 1 else parts[0]) + ".")
            # Round 19, item 1 — display only (no score, cut or order changes):
            # (a) a car that fits NO term within the buyer's installment limit says
            # so on its own card. Rafael's #2 (Tracker, 68) fits nothing — 72x is
            # R$ 2.232 against his R$ 2.200 limit — and until now the reason lived
            # only in the destravar block, so the card read as if the car were
            # simply available. Same pattern as fora_do_teto (round 18, item 6a).
            # "Fits no term" is exactly: a limit was stated, there is something to
            # finance, and prazo_cabe stayed None (parc_72x is always set in that
            # branch; prazo_cabe == 0 means cash covers it and never lands here).
            nao_cabe = None
            if parc_max and fin > 0 and prazo_cabe is None:
                nao_cabe = (f"Não cabe em nenhum prazo no seu limite de {_brl(parc_max)}: "
                            f"nem em 72x, a parcela seria {_brl(parc_72x)}.")
            # (b) the wallet flag for the #1 budget context (post-sort pass below):
            # the monthly-outlay cuts — outlay over ~35% of income, installment at
            # the limit, installment needing a longer term. The price-ceiling cut
            # ("passar do orçamento") is NOT here: orc_explicacao already explains
            # that case on the card. A 0-point entry (round 18, item 9: the term
            # the buyer will actually use fits) does not count — pontos < 0 only.
            _corte_bolso[c["id"]] = any(a["pontos"] < 0 and a["curto"] in (
                "apertar o orçamento", "parcela no limite", "precisar de prazo maior") for a in adj)
            out.append({"id": c["id"], "brand": c["brand"], "model": c["model"], "version": c["version"], "body": c["body"],
                        "body_label": "Picape intermediária" if _gk(c) == "picapei" else "Sedã médio" if _gk(c) == "sedanm" else BODY[c["body"]], "fuel_label": fuel_label(c), "trans": c["trans"], "seats": c["seats"],
                        "hp": c["hp"], "trunk_l": c["trunk_l"], "price": c["price"], "price_source": c["price_source"],
                        "carga_kg": (_ex.payload(c) or {}).get("kg"),
                        "trunk7": (_seven_seats().get(c["id"]) or {}).get("trunk7"), "third_row": (_seven_seats().get(c["id"]) or {}).get("third_row"),
                        "brand_origin": c["brand_origin"], "consumption": fc["label"],
                        "consumption_source": c.get("consumption_source", "estimate"),
                        "spec": {k: v["value"] for k, v in (c.get("spec") or {}).items()},
                        "spec_source": next((v["source"] for v in (c.get("spec") or {}).values()), None),
                        "safety_test": {"source": "Latin NCAP", "score": sr["score"], "stars": sr.get("stars"), "adult_pct": sr["adult_pct"], "child_pct": sr["child_pct"],
                                        "vru_pct": sr["vru_pct"], "assist_pct": sr["assist_pct"], "link": sr["source_url"]} if sr else None,
                        "safety_twin": {"programa": twin["programa"], "estrelas": twin["estrelas"], "gemeo": twin["gemeo"]} if twin and not sr else None,
                        "score": score, "fit_label": fit_label(score), "why": why[:3], "warn": warn, "monthly_use": u, "own_month": o,
                        "parc_est": parc_est, "bolso_mes": parc_est + run_m, "preco_efetivo": P, "selos": selos,
                        "orc_explicacao": orc_explicacao, "fora_do_teto": fora_do_teto, "nao_cabe": nao_cabe, "pcd_explicacao": None, "prazo_cabe": prazo_cabe, "parc_prazo_cabe": parc_prazo_cabe,
                        "parc_72x": parc_72x,
                        "vd": vd_card(c, st), "frete": freight_estimate(c, st),
                        "pcd": pcd,
                        "custo_km": o / max(1, p.get("kmMes") or 1), "ev_range_km": c.get("ev_range_km") or 0,
                        "kwh_100km": c.get("kwh_100km") or 0, "fuel": c["fuel"], "dentro_do_perfil": fits_all,
                        "motivo_fora": next((a["motivo"] for a in sorted(adj, key=lambda a: a["pontos"]) if a["pontos"] < 0
                                             and a["curto"] not in SOFT_CUTS and not a["curto"].startswith("nível fraco")), None),
                        "reputation": {"score": rep["reputacao"], "confidence": rep["confianca"], "summary": reviews.describe(rep)} if rep else None,
                        "explain": {"summary": summary, "priority_score": base, "adjustments": [{"motivo": a["motivo"], "pontos": a["pontos"]} for a in adj],
                                    "attributes": attrs}})
        # on a near tie, a car that fits everything goes ahead of one that breaks a limit
        # ties: the car better on the buyer's top priority first, then the cheaper one
        # (the score already includes the +5 "fits everything" bonus, so the list is
        # ordered by the score the buyer sees)
        top_k = max(pr, key=lambda k: pr[k]) if pr else None
        lv = {"ótimo": 3, "bom": 2, "médio": 1, "fraco": 0}
        def top_level(x):
            a = next((a for a in x["explain"]["attributes"] if a["nome"] == ATTR_NAMES.get(top_k)), None)
            return lv.get(a["nivel"], 1) if a else 1
        out = sorted(out, key=lambda x: (-x["score"], -top_level(x), x["own_month"]))
        # Round 19, item 1b — the #1 card carries the budget context when a wallet
        # cut is what holds its score down (Rafael's Onix Turbo AT, 70: the −14
        # "apertar o orçamento" cut made 70 read as a bad car; it is the best car
        # that fits his budget). Only when the #1 DOES fit some term — a #1 that
        # fits nothing already carries nao_cabe and the destravar block. Display
        # only: no score is renormalized and the order does not change.
        if out and _corte_bolso.get(out[0]["id"]) and out[0].get("prazo_cabe") is not None:
            _f = out[0]
            if _f["prazo_cabe"] == 0:
                _f["orc_contexto"] = ("É o carro de maior nota que cabe no seu bolso: com a sua entrada, "
                                      "ele sai à vista, sem parcela. A nota pesa o aperto no orçamento "
                                      "(parcela e custos), não a qualidade do carro.")
            else:
                _f["orc_contexto"] = (f"É o carro de maior nota que cabe no seu bolso: {_f['prazo_cabe']}x de "
                                      f"{_brl(_f.get('parc_prazo_cabe'))}, dentro do seu limite de {_brl(parc_max)}. "
                                      f"A nota pesa o aperto no orçamento (parcela e custos), não a qualidade do carro.")
        # Round 17, item 11c — the R$ 120 mil PcD ceiling, stated once: the highest-ranked car above
        # it carries the reason; every affected card still flags the loss with its selo
        # ("Isenção PcD só de IPI") and its pcd.icms field, and the pcd_guia states the ceiling too.
        if p.get("pcd"):
            _teto = next((r for r in out if (r.get("pcd") or {}).get("elegivel")
                          and (r.get("pcd") or {}).get("icms") == "nao"), None)
            if _teto is not None:
                _teto["warn"].append(f"Passa do teto de R$ 120 mil do ICMS para PcD: perde a isenção de ICMS"
                                     + (" e de IPVA em MG" if (p.get("uf") == "MG") else "")
                                     + "; uma versão abaixo do teto pode sair mais barata")
        # Round 18, item 12 — DIAGNOSIS (see docs/rodada18-fase4.md): Sônia's Versa
        # Sense is NOT scored at full price. neg_price() applies pcd_exemption()
        # before every ranking use, so both cards are scored on the EXEMPT price
        # (live round 17: Onix R$ 111.990 -> R$ 95.751 exempt, score 83; Versa
        # R$ 119.990 -> R$ 103.191 exempt, score 82 — same priority_score 81; the
        # 1-point gap is the monthly-outlay cut, −3 vs −4, because the Versa's
        # exempt price and own_month, R$ 2.677 vs R$ 2.516, are genuinely higher).
        # So there is no price fix to make; what was missing is the explanation.
        # Display only: a fleet/PcD ("Sense") version that finishes within 10
        # points of the #1 for a PcD buyer — the Versa is the classic PcD car —
        # says on its own card why the #1 wins, with both exempt prices named.
        if p.get("pcd") and len(out) >= 2:
            _top = out[0]
            for r in out[1:]:
                _dm = r["own_month"] - _top["own_month"]
                if (_is_fleet_version(r) and r["score"] >= _top["score"] - 10 and _dm > 0
                        and (r.get("pcd") or {}).get("elegivel") and (_top.get("pcd") or {}).get("elegivel")):
                    if r["preco_efetivo"] > _top["preco_efetivo"] + 1:
                        _clause = (f"ele sai por {_brl(_top['preco_efetivo'])} com isenção, contra "
                                   f"{_brl(r['preco_efetivo'])} deste, e custa {_brl(_dm)}/mês a menos para ter")
                    elif r["preco_efetivo"] < _top["preco_efetivo"] - 1:
                        _clause = (f"mesmo com este saindo por {_brl(r['preco_efetivo'])} com isenção, contra "
                                   f"{_brl(_top['preco_efetivo'])} dele, ele custa {_brl(_dm)}/mês a menos para ter")
                    else:
                        _clause = (f"os dois saem pelo mesmo preço com isenção ({_brl(r['preco_efetivo'])}), "
                                   f"e ele custa {_brl(_dm)}/mês a menos para ter")
                    r["pcd_explicacao"] = (
                        f"Por que o {_top['brand']} {_top['model']} lidera para PcD: a isenção já está no preço "
                        f"dos dois — {_clause}. Nota {r['score']} contra {_top['score']} dele.")
        # the displayed score orders the list: on equal scores the car better on the
        # buyer's top priority goes first, then the cheaper one. (A 1-2 point swap used
        # to reorder near-ties here, so a lower score could rank above a higher one.)
        # Round 17, item 5, branch (a) — when the #1 costs more per month than the
        # #2 yet leads by a few points, the #1's explain must say why it wins
        # (Cícero: the Saveiro leads the Strada by 2 points while its instalment
        # is R$ 774/mês higher and it has no MEI discount). The win is real — the
        # Saveiro resells better (8,7%/a measured, ótimo, against the Strada's
        # médio) — but the card never said so. Only near ties (gap <= 5) where the
        # #1 is the dearer car get the line, and only when the deciding attributes
        # can be named from the two cards; a clear win, or a cheaper #1, needs no
        # explanation. Branch (b) was NOT taken: the discount already reaches the
        # score through the price and the monthly cost (economia), and adding a
        # separate bonus for it would double-count the same money — and sizing one
        # to flip this pair would be hand-tuning the Strada's score.
        if len(out) >= 2:
            _top, _second = out[0], out[1]
            _gap = _top["score"] - _second["score"]
            _diff = (_top.get("own_month") or 0) - (_second.get("own_month") or 0)
            if 0 <= _gap <= 5 and _diff > 100:
                _lvl = {"ótimo": 3, "bom": 2, "médio": 1, "fraco": 0}
                _a2 = {a["nome"]: a for a in _second["explain"]["attributes"]}
                _dec = []
                for a in _top["explain"]["attributes"]:
                    b = _a2.get(a["nome"])
                    # "sem dados" is not a level a car can win on: a weak review
                    # does not beat no review at all.
                    if (b and a["peso"] >= 3 and a["nivel"] in _lvl and b["nivel"] in _lvl
                            and _lvl[a["nivel"]] > _lvl[b["nivel"]]):
                        _dec.append((a["peso"], f"{a['nome']} ({a['nivel']} contra {b['nivel']})"))
                if _dec:
                    _dec.sort(key=lambda t: -t[0])
                    _attrs = " e ".join(d for _, d in _dec[:2])
                    _vd2 = _second.get("vd") or {}
                    _pct2 = _vd2.get("pct") or 0
                    _disc = (f"com o desconto de venda direta de {('%g' % _pct2).replace('.', ',')}% da {_second['model']} "
                             if _vd2.get("documentado_min") is not None and _pct2 > 0 else "")
                    _lead = (f"por {_gap} ponto{'s' if _gap != 1 else ''} sobre {_second['brand']} {_second['model']}"
                             if _gap else f"empatado com {_second['brand']} {_second['model']}")
                    _top["explain"]["summary"] += (f" Fica em 1º {_lead} porque "
                                                   f"{_attrs} — mesmo {_disc}custando {_brl(_diff)}/mês a mais para ter.")
        # Round 20, item 6 — an exact tie at the top reads as an arbitrary order
        # unless the card says what broke it (Anderson: three Hyundais at 80
        # since round 18, the order unexplained). The sort above already
        # decided: better on the buyer's top priority first, then the cheaper
        # monthly cost; when neither separates the two, they are
        # interchangeable and the card can say so. Display only — and only
        # when the round-17 near-tie line above did not already explain the
        # lead (it covers the dearer-#1 cases, ties included).
        if len(out) >= 2 and out[0]["score"] == out[1]["score"] \
                and " Fica em 1º " not in out[0]["explain"]["summary"]:
            _t, _s = out[0], out[1]
            _nome_s = f"{_s['brand']} {_s['model']} {_s['version']}"
            if top_level(_t) != top_level(_s):
                _attr = next((a for a in _t["explain"]["attributes"]
                              if a["nome"] == ATTR_NAMES.get(top_k)), None)
                _why = (f"é melhor em {ATTR_NAMES.get(top_k).lower()} ({_attr['nivel']}), "
                        f"a sua maior prioridade") if _attr else "é melhor na sua maior prioridade"
                out[0]["explain"]["summary"] += (
                    f" Empata em {_t['score']} com o {_nome_s}: fica na frente porque {_why}.")
            elif (_t.get("own_month") or 0) != (_s.get("own_month") or 0):
                _dm = abs((_t.get("own_month") or 0) - (_s.get("own_month") or 0))
                out[0]["explain"]["summary"] += (
                    f" Empata em {_t['score']} com o {_nome_s}: fica na frente porque custa "
                    f"{_brl(_dm)}/mês a menos para ter.")
            else:
                out[0]["explain"]["summary"] += (
                    f" Empata em {_t['score']} com o {_nome_s}, com o mesmo custo por mês: "
                    f"a ordem entre eles não muda a recomendação.")
        return out
    # Round 39 — freeze the total-cost reference BEFORE the scored pass: a full
    # pre-rule run (no relief) whose best-ranked car that fits the installment
    # (at some term, under the affordability ceiling, clear of the 35%-of-income
    # cut) lends its effective monthly outlay as the reference budget T. That is
    # the recommendation the app would make without the rule — Breno's reference
    # B (2026-12-18). No eligible car, no reference, no relief; and when no car
    # can be relieved the pre-rule run IS the final result (identical code path).
    _ref39 = None
    _pre39 = None
    if p.get("parcMax"):
        _info39 = {}
        _pre39 = _run(_dealer_km, coleta=_info39)
        for _r in _pre39:
            _i = _info39.get(_r["id"]) or {}
            if _i.get("elegivel_ref") and _i.get("bolso_ef") is not None:
                _ref39 = {"id": _r["id"], "nome": _i["nome"], "bolso_ef": _i["bolso_ef"]}
                break
    if _pre39 is not None and _ref39 is None:
        out = _pre39  # no reference: nothing can be relieved, the pre-rule run is final
    elif _ref39 is not None:
        out = _run(_dealer_km, alivio_ref=_ref39)
    else:
        out = _run(_dealer_km)
    # Round 20, item 3 — Google Places fallback for brands whose store base
    # is incomplete (Chevrolet with zero stores; BYD, GWM, Caoa Chery, Kia
    # and Mitsubishi partial): the stored path honestly returns sem_dados
    # for them, so no distance cut ever fired for the largest network in
    # the country. When such a brand appears in this buyer's result set —
    # the first 15 recs (the shortlist the page leads with) plus the
    # anchor candidates (the chosen car, the declared preference, the
    # trade-in's model) — ask Places live for its nearest dealer
    # (extras.nearest_dealer_google, over the integration's 24h cache)
    # and, when Google answers, re-run the scoring ONCE with those
    # distances in place: same bands, same SOFT_CUTS entry, the cut's
    # motivo labelled "distância via Google". Brands with a complete base
    # never take this path, brands outside the result set are never
    # queried (the cost/latency bound), and a Places failure or an empty
    # answer keeps the first pass exactly as it was.
    _cand = {r["brand"] for r in out[:15]}
    for _cid in (st.get("car"), p.get("preferencia")):
        _cc = car_by_id(_cid) if _cid else None
        if _cc:
            _cand.add(_cc["brand"])
    if used_tradein:
        _tb = next((b for b in {c_["brand"] for c_ in cat} if used_tradein.startswith(b)), None)
        if _tb:
            _cand.add(_tb)
    _google_km = {}
    for _b in sorted(_cand):
        if not (_dealer_km.get(_b) or {}).get("sem_dados"):
            continue  # the stored path answered (complete base, or no city to ask about)
        _g = _ex.nearest_dealer_google(_b, p.get("uf"), p.get("cidade"))
        if not _g.get("sem_dados"):
            _google_km[_b] = _g
    if _google_km:
        out = _run({**_dealer_km, **_google_km}, alivio_ref=_ref39)
    return out


def cheaper_alike(recs, car_id, used_family=None):
    """Up to two cars of other models, same type, that fit as well (at most 5 points below, no conflict with the buyer's needs)
    and costs clearly less per month: at least R$ 300 or 8% less. None when there is no such car."""
    cur = next((r for r in recs if r["id"] == car_id), None)
    if not cur:
        return None
    gk = PEER_GROUP.get(cur["body"], cur["body"])  # alternatives: same body type (Toro and Strada are both pickups)
    if not cur["dentro_do_perfil"]:  # the chosen car breaks a limit: any similar car that fits and costs less helps
        cands = [r for r in recs if r["id"] != car_id and PEER_GROUP.get(r["body"], r["body"]) == gk and r["dentro_do_perfil"]
                 and r["score"] >= cur["score"] - 5 and r["own_month"] < cur["own_month"] and not _downgrade(cur, r, used_family)]
    else:
        gap = max(300, .08 * cur["own_month"])
        cands = [r for r in recs if r["id"] != car_id and PEER_GROUP.get(r["body"], r["body"]) == gk
                 and r["score"] >= cur["score"] - 5 and not any(a["pontos"] < 0 for a in r["explain"]["adjustments"])
                 and cur["own_month"] - r["own_month"] >= gap and not _downgrade(cur, r, used_family)]
    out, seen = [], set()
    for b in sorted(cands, key=lambda r: (-r["score"], r["own_month"])):
        if (b["brand"], b["model"]) in seen or (b["brand"], b["model"]) == (cur["brand"], cur["model"]):
            continue
        seen.add((b["brand"], b["model"]))
        out.append({"id": b["id"], "nome": f"{b['brand']} {b['model']}", "versao": b["version"], "nota": b["score"],
                    "custo_mes": b["own_month"], "economia_mes": cur["own_month"] - b["own_month"], "preco": b["price"]})
        if len(out) == 2:
            break
    return {"custo_mes_atual": cur["own_month"], "opcoes": out} if out else None


def _downgrade(cur, r, used_family):
    """A cheaper option is not "as good" if it is the model the buyer is leaving, or weaker on something marked important."""
    if used_family and r["id"].startswith(used_family.split("-")[0] + "-") and r["model"].split()[0].lower() in used_family:
        return True
    rank = {"ótimo": 3, "bom": 2, "médio": 1, "fraco": 0}
    lv = lambda x: {a["nome"]: (rank.get(a["nivel"], 1), a["peso"]) for a in x["explain"]["attributes"]}  # noqa: E731
    a, b = lv(cur), lv(r)
    # a step down only counts when it lands on average or weak: "good" instead of "excellent" is still as good for the buyer
    return any(w >= 4 and k in b and b[k][0] < v and b[k][0] <= 1 for k, (v, w) in a.items())


# ---------------- dealer quotes ----------------
def rank_quotes(quotes, st, used_val):
    r = opp_rate(st)
    alt = 0.0
    if used_val and not used_val.get("unvalued"):
        ch = used_val["channels"]
        alt = max(ch["private_sale"]["value"] - ch["private_sale"]["costs"], ch["instant_buyer"]["value"])
    out = []
    for i, q in enumerate(quotes):
        aval = (q.get("aval") or 0) if used_val and not used_val.get("unvalued") else 0
        base = q["preco"] - aval - q["ent"]
        parc, l = 0.0, None
        if base <= 0 or not q["prazo"]:
            pay = q["preco"] - aval
        else:
            l = loan(base, q["taxa"] / 100, int(q["prazo"]), st["f"]["tarifas"])
            parc = l["parc"]
            pay = q["ent"] + parc * ann_pv(r, int(q["prazo"]))
        real = pay + alt + (0 if q.get("emplac") else st["c"]["emplac"]) - q.get("brinde", 0)
        out.append({"index": i, "loja": q["loja"], "troco": q["preco"] - aval, "parc": parc, "prazo": q["prazo"],
                    "cet": l["cet"] if l else None, "real_cost": real, "used_alt": alt, "example": q.get("ex", False)})
    out.sort(key=lambda x: x["real_cost"])
    for x in out:
        x["vs_best"] = x["real_cost"] - out[0]["real_cost"]
    return out
