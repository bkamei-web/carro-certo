"""New-car side: recommendation, fuel, insurance, credit, total cost of ownership, dealer quotes."""
from __future__ import annotations
import math
from functools import lru_cache
from . import db
from .config import IPVA, INS_UF, IOF_FIXED, IOF_DAILY, REF_YEAR

NEWCOMERS = {"Leapmotor", "GAC", "Zeekr", "Geely", "Omoda", "Jaecoo", "JAC"}
BODY = {"hatch": "Hatch", "sedan": "Sedã", "suv": "SUV compacto", "suvm": "SUV médio", "suvg": "SUV grande / 7 lugares",
        "picape": "Picape compacta", "picapem": "Picape média", "minivan": "Minivan / 7 lugares"}
FUEL = {"ice": "Combustão", "mhev": "Híbrido leve", "hev": "Híbrido", "phev": "Híbrido plug-in", "ev": "Elétrico", "diesel": "Diesel"}


@lru_cache(maxsize=1)
def catalog() -> tuple:
    with db.session() as con:
        return tuple(dict(r) for r in con.execute("SELECT * FROM catalog_versions ORDER BY brand, model, price"))


def car_by_id(cid):
    return next((c for c in catalog() if c["id"] == cid), None)


def fuel_label(c):
    if c["fuel"] in ("ice", "mhev", "hev"):
        return FUEL[c["fuel"]] + (" flex" if c["flex"] else "")
    return FUEL[c["fuel"]]


# ---------------- running costs ----------------
def fuel_cost(c, p, prices):
    w = {"cidade": .8, "misto": .5, "estrada": .2, "terra": .5}[p["uso"]]
    kml = 1 / (w / c["kml_city"] + (1 - w) / c["kml_hwy"]) if c["kml_city"] else 0
    if c["fuel"] == "ev":
        pr = prices["kwh"] if p["recarga"] else prices["kwh_pub"] * .7 + prices["kwh"] * .3
        return {"rs_km": c["kwh_100km"] / 100 * pr, "label": f"{c['kwh_100km']:.1f} kWh/100 km".replace(".", ","),
                "source": "recarga em casa" if p["recarga"] else "recarga majoritariamente pública"}
    if c["fuel"] == "phev":
        share = min(.85, c["ev_range_km"] * 22 * .8 / max(1, p["kmMes"])) if p["recarga"] else .1
        rs = share * c["kwh_100km"] / 100 * prices["kwh"] + (1 - share) * prices["gas"] / kml
        return {"rs_km": rs, "label": f"{kml:.1f} km/l + {int(c['ev_range_km'])} km elétricos".replace(".", ","),
                "source": f"{round(share * 100)}% dos km na tomada"}
    if c["fuel"] == "diesel":
        return {"rs_km": prices["die"] / kml, "label": f"{kml:.1f} km/l diesel".replace(".", ","), "source": "diesel"}
    g = prices["gas"] / kml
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
    b = 1 - min(10, p["bonus"]) * .03
    ev = 1.08 if c["fuel"] in ("ev", "phev") else 1.0  # battery/parts repair cost
    v = max(1500, value * .031 * ag * uf * g * a * b * c["ins_factor"] * ev)
    return {"annual": v, "low": v * .8, "high": v * 1.25, "deductible": value * .055,
            "factors": [["Idade do condutor", ag], [f"Região ({p['uf']}, {'capital/RM' if p['reg'] == 'capital' else 'interior'})", uf],
                        ["Garagem em casa e no trabalho", g], ["Uso para aplicativo", a], [f"Classe de bônus {p['bonus']}", b],
                        ["Risco do modelo (roubo/peças)", c["ins_factor"]], ["Bateria e reparo de eletrificado", ev]]}


def ipva_rate(st):
    return st["c"].get("ipva") if st["c"].get("ipva") is not None else IPVA[st["p"]["uf"]]


def neg_price(c, st):
    return c["price"] * (1 - st["f"]["desc"] / 100)


def annual_costs(c, st, value=None, use_quote=True):
    v = value if value is not None else neg_price(c, st)
    seg = st["c"]["seg"] if (use_quote and st["c"].get("seg", 0) > 0 and c["id"] == st["car"]) else insurance(c, v, st["p"])["annual"]
    return {"fuel": fuel_cost(c, st["p"], st["c"])["rs_km"] * st["p"]["kmMes"] * 12, "ins": seg,
            "ipva": ipva_rate(st) / 100 * v, "service": c["service_year"]}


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


def opp_rate(st):
    return (1 + st["f"]["cdi"] / 100 * .85) ** (1 / 12) - 1


def loan(base, i, n, fees):
    if base <= 0 or n <= 0:
        return None
    b2 = base + fees
    F = b2 / (1 - iof_ratio(i, n))
    parc = pmt(i, n, F)
    return {"F": F, "i": i, "n": n, "parc": parc, "iof": F - b2, "cet": (1 + irr(base, parc, n)) ** 12 - 1, "total": parc * n}


def balance_after(l, m):
    if not l or m >= l["n"]:
        return 0.0
    g = (1 + l["i"]) ** m
    return l["F"] - l["parc"] * m if l["i"] == 0 else l["F"] * g - l["parc"] * (g - 1) / l["i"]


def fin_options(c, st, trade_net):
    f = st["f"]
    P, L, r = neg_price(c, st), c["price"], opp_rate(st)
    E = max(0.0, st["p"]["cash"] + trade_net)
    out = []
    pv = P * (1 - f["descVista"] / 100)
    out.append({"id": "vista", "name": "À vista", "ok": E >= pv, "down": pv, "parc": 0, "n": 0, "total": pv, "pv": pv,
                "cet": 0, "short": max(0, pv - E),
                "note": (f"Sobram R$ {E - pv:,.0f} entre usado e dinheiro." if E - pv > 500 else "Usa o usado e o dinheiro disponíveis.")
                if E >= pv else f"Faltam R$ {pv - E:,.0f} para pagar à vista."})
    i = f["taxa"] / 100
    d1 = min(E, max(trade_net, 0)) if i < r else E
    l = loan(P - d1, i, int(f["prazo"]), f["tarifas"])
    if l:
        out.append({"id": "cdc", "name": "Financiamento bancário (CDC)", "ok": True, "down": d1, "parc": l["parc"], "n": l["n"],
                    "total": d1 + l["total"], "pv": d1 + l["parc"] * ann_pv(r, l["n"]), "cet": l["cet"], "iof": l["iof"], "loan": l,
                    "note": f"Taxa {f['taxa']:.2f}% a.m. sobre R$ {P - d1:,.0f}; IOF de R$ {l['iof']:,.0f} e tarifas embutidos."})
    ip = f["promo"] / 100
    dmin = L * f["promoEnt"] / 100
    okp = E >= dmin
    d2 = (max(dmin, min(E, trade_net)) if ip < r else E) if okp else dmin
    lp = loan(L - d2, ip, int(f["promoPrazo"]), f["tarifas"])
    if lp:
        out.append({"id": "promo", "name": "Taxa promocional da montadora", "ok": okp, "down": d2, "parc": lp["parc"], "n": lp["n"],
                    "total": d2 + lp["total"], "pv": d2 + lp["parc"] * ann_pv(r, lp["n"]), "cet": lp["cet"], "iof": lp["iof"], "loan": lp,
                    "short": max(0, dmin - E),
                    "note": f"Sobre o preço de tabela (R$ {L:,.0f}), sem o desconto negociado." if okp
                    else f"Exige entrada de {f['promoEnt']:.0f}% (R$ {dmin:,.0f}); faltam R$ {dmin - E:,.0f}."})
    ok = [o for o in out if o["ok"]]
    best = min(ok, key=lambda o: o["pv"]) if ok else next((o for o in out if o["id"] == "cdc"), out[0])
    chosen = next((o for o in out if o["id"] == f.get("escolha") and o["ok"]), best)
    carta = max(0.0, P - E)
    for o in out:
        o["vs_best"] = o["pv"] - best["pv"] if o["ok"] else None
    return {"options": out, "best": best["id"], "chosen": chosen["id"], "E": E, "trade_net": trade_net, "P": P,
            "consorcio": {"carta": carta, "parc": carta * 1.18 / 80, "n": 80}, "_chosen": chosen}


def tco(c, st, trade_net):
    N = int(st["c"]["anos"])
    fo = fin_options(c, st, trade_net)
    o = fo["_chosen"]
    P = fo["P"]
    a0 = annual_costs(c, st)
    rate = ipva_rate(st) / 100
    v, ipva, ins, fu, man = P, 0.0, 0.0, 0.0, 0.0
    for t in range(1, N + 1):
        ipva += rate * v
        ins += (st["c"]["seg"] * v / P) if (c["id"] == st["car"] and st["c"].get("seg", 0) > 0) else insurance(c, v, st["p"])["annual"]
        fu += a0["fuel"]
        man += c["service_year"] * 1.08 ** (t - 1)
        v = P * (1 - c["dep_rate"] * 1.4) if t == 1 else v * (1 - c["dep_rate"])
    m = 12 * N
    acq = o["down"] if o["id"] == "vista" else o["down"] + o["parc"] * min(o["n"], m) + balance_after(o.get("loan"), m)
    interest = max(0.0, acq - (o["down"] if o["id"] == "vista" else P))
    resale = v * .95
    total = acq + st["c"]["emplac"] + ipva + ins + fu + man - resale
    return {"years": N, "acquisition": acq, "interest": interest, "resale": resale, "depreciation": P - resale, "ipva": ipva,
            "insurance": ins, "fuel": fu, "service": man, "registration": st["c"]["emplac"], "total": total, "monthly": total / m}


# ---------------- recommendation ----------------
def recommend(st):
    p, cat = st["p"], catalog()
    use = [(lambda a: (a["fuel"] + a["service"]) / 12)(annual_costs(c, st, use_quote=False)) for c in cat]
    mn, mx = min(use), max(use)
    out = []
    for c, u in zip(cat, use):
        n = {"economia": 1 - (u - mn) / (mx - mn), "seguranca": c["safety"] / 5,
             "espaco": min(1, (min(c["trunk_l"], 650) - 200) / 450 * .7 + (.3 if c["seats"] > 5 else 0) + .1),
             "tecnologia": c["tech"] / 5, "desempenho": min(1, max(0, (c["hp"] - 70) / 180)),
             "revenda": max(0, 1 - (c["dep_rate"] - .07) / .15)}
        w = sum(p["pr"].values())
        sc = sum(p["pr"][k] * n[k] for k in n) / w if w else .5
        mult, why, warn = 1.0, [], []
        P = neg_price(c, st)
        if P > p["orc"] * 1.15:
            mult *= .25
        elif P > p["orc"]:
            mult *= 1 - .5 * (P - p["orc"]) / (p["orc"] * .15)
            warn.append(f"R$ {P - p['orc']:,.0f} acima do seu teto".replace(",", "."))
        if p["pessoas"] > c["seats"]:
            mult *= .2
            warn.append(f"Só {c['seats']} lugares")
        if p["corp"] and c["body"] not in p["corp"]:
            mult *= .6
        elet = c["fuel"] in ("hev", "phev", "ev")
        if p["comb"] == "eletrificado" and not elet:
            mult *= .55
        if p["comb"] == "flex" and not c["flex"]:
            mult *= .6
        if p["comb"] == "diesel" and c["fuel"] != "diesel":
            mult *= .5
        if c["fuel"] == "ev" and not p["recarga"]:
            mult *= .7
            warn.append("Sem recarga em casa, o custo por km sobe e a rotina pesa")
        if c["fuel"] == "ev" and p["kmMes"] > 2500:
            warn.append("Rodagem alta: planeje paradas de recarga em viagens")
        if p["cambio"] == "auto" and c["trans"] == "manual":
            mult *= .5
            warn.append("Câmbio manual")
        if p["cambio"] == "manual" and c["trans"] == "auto":
            mult *= .9
        if p["uso"] == "terra" and c["body"] not in ("picape", "picapem", "suv", "suvm", "suvg"):
            mult *= .7
        if p["uso"] == "terra" and c["body"] in ("picape", "picapem"):
            sc = min(1, sc + .08)
        if p["uso"] == "cidade" and elet:
            sc = min(1, sc + .05)
        if c["brand"] in NEWCOMERS:
            warn.append("Marca recente no Brasil: rede e revenda ainda em formação")
        elif c["dep_rate"] >= .17:
            warn.append("Desvalorização acima da média nos usados")
        if c["ins_factor"] >= 1.2:
            warn.append("Modelo visado ou caro de reparar: seguro acima da média")
        labels = {"economia": f"Custo de uso baixo: ~R$ {u:,.0f}/mês em energia e revisões".replace(",", "."),
                  "seguranca": "Pacote de segurança completo (airbags e frenagem autônoma)" if c["safety"] >= 5 else "Bom pacote de airbags e assistências",
                  "espaco": f"Caçamba de {c['trunk_l']} L" if c["body"] in ("picape", "picapem") else
                  f"{c['seats']} lugares e {c['trunk_l']} L de porta-malas" if c["seats"] > 5 else f"Porta-malas de {c['trunk_l']} L",
                  "tecnologia": "Multimídia, conectividade e assistências acima da faixa", "desempenho": f"{c['hp']} cv",
                  "revenda": "Boa liquidez e retenção de valor na revenda"}
        for k in sorted([k for k in n if p["pr"][k] > 0], key=lambda k: -p["pr"][k] * n[k])[:3]:
            if n[k] > .55:
                why.append(labels[k])
        f = fuel_cost(c, p, st["c"])
        if c["flex"] and f["source"].startswith("etanol"):
            why.append("Flex: hoje o etanol compensa")
        if elet and not any("recarga" in x for x in warn):
            why.append({"hev": "Híbrido: forte economia no trânsito urbano", "phev": "Plug-in: roda boa parte na tomada",
                        "ev": "Elétrico: custo por km muito baixo com recarga em casa"}[c["fuel"]])
        out.append({"id": c["id"], "brand": c["brand"], "model": c["model"], "version": c["version"], "body": c["body"],
                    "body_label": BODY[c["body"]], "fuel_label": fuel_label(c), "trans": c["trans"], "seats": c["seats"],
                    "hp": c["hp"], "trunk_l": c["trunk_l"], "price": c["price"], "price_source": c["price_source"],
                    "brand_origin": c["brand_origin"], "consumption": f["label"],
                    "score": round(100 * max(0, sc) ** .6 * mult), "why": why[:3], "warn": warn, "monthly_use": u})
    return sorted(out, key=lambda x: -x["score"])


# ---------------- dealer quotes ----------------
def rank_quotes(quotes, st, used_val):
    r = opp_rate(st)
    alt = 0.0
    if used_val:
        ch = used_val["channels"]
        alt = max(ch["private_sale"]["value"] - ch["private_sale"]["costs"], ch["instant_buyer"]["value"])
    out = []
    for i, q in enumerate(quotes):
        aval = q.get("aval", 0) if used_val else 0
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
