"""Answers the buyer's next questions on the plan: which term, what unlocks a car that does not fit, a 2-year-old used
car instead of a new one, and whether the diesel, hybrid or turbo version of the same model pays for itself."""
from __future__ import annotations

from . import pricing
from .config import DEFAULT_FINANCE

TERMS = (24, 36, 48, 60, 72)
USED_RATE_EXTRA = 0.45  # used-car financing costs about 0.4-0.5 p.p. a month more than a new car's (Banco Central averages)


def _rate(st):
    return (st["f"].get("taxa") if st["f"].get("taxa") is not None else DEFAULT_FINANCE["cdc_rate"]) / 100


def _fees(st):
    return st["f"].get("tarifas") or DEFAULT_FINANCE["fees"]


def terms(car, st, trade_net):
    """Installment, total paid and interest for each term, with the same down payment as the plan."""
    P = pricing.neg_price(car, st) + (st["c"].get("emplac") or 0)
    down = max(0.0, st["p"]["cash"] + trade_net)
    base = P - down
    if base <= 0:
        return None
    renda = st["p"].get("renda") or 0
    out = []
    for n in TERMS:
        l = pricing.loan(base, _rate(st), n, _fees(st))
        out.append({"prazo": n, "parcela": l["parc"], "total": l["total"], "juros": l["total"] - base,
                    "pct_renda": l["parc"] / renda if renda else None,
                    "cabe": not st["p"].get("parcMax") or l["parc"] <= st["p"]["parcMax"]})
    return {"financiado": base, "opcoes": out}


def unlock(recs, st, trade_net):
    """When the best match breaks a stated limit, say what would make a car that fits the rest of the profile possible:
    a longer term, a bigger down payment, or subscribing."""
    top = recs[0]
    if top["dentro_do_perfil"]:
        return None
    pay = ("Parcela estimada", "Custa ")
    only_money = [r for r in recs if all(a["pontos"] >= 0 or a["motivo"].startswith(pay) for a in r["explain"]["adjustments"])]
    if not only_money:
        return {"texto": "Nenhum carro do catálogo atende a todas as suas escolhas. Reveja tipo de carroceria, câmbio ou lugares.", "opcoes": []}
    down = max(0.0, st["p"]["cash"] + trade_net)
    lim, i, cur_n = st["p"].get("parcMax") or 0, _rate(st), int(st["f"].get("prazo") or 48)
    s_all = {**st, "_vd_all": True}
    emp = st["c"].get("emplac") or 0
    need = lambda r: pricing.neg_price(pricing.car_by_id(r["id"]), s_all) + emp - down  # noqa: E731
    fits72 = [r for r in only_money if need(r) <= 0 or not lim or pricing.loan(need(r), i, 72, _fees(st))["parc"] <= lim]
    if fits72:  # the best match that a longer term alone makes possible
        best = max(fits72, key=lambda r: (r["explain"]["priority_score"], -r["own_month"]))
    else:  # otherwise the closest to fitting among the good matches
        top_p = max(r["explain"]["priority_score"] for r in only_money)
        best = min([r for r in only_money if r["explain"]["priority_score"] >= top_p - 12], key=need)
    car = pricing.car_by_id(best["id"])
    P = pricing.neg_price(car, s_all) + emp
    opts = []
    if P > (st["p"].get("orc") or 0):
        opts.append({"tipo": "orcamento", "texto": f"Subir o teto de preço para {pricing._brl(P - (st['c'].get('emplac') or 0))}"})
    for n in (60, 72):
        if n > cur_n and P - down > 0:
            l = pricing.loan(P - down, i, n, _fees(st))
            opts.append({"tipo": "prazo", "prazo": n, "parcela": l["parc"], "cabe": not lim or l["parc"] <= lim,
                         "texto": f"Em {n}x a parcela fica em {pricing._brl(l['parc'])}" + (" e cabe no seu limite" if not lim or l["parc"] <= lim else "")})
    if lim and P - down > 0:
        unit = pricing.loan(100000.0, i, cur_n, _fees(st))["parc"] / (100000.0 + _fees(st))
        base_ok = lim / unit - _fees(st)
        extra = (P - down) - base_ok
        if extra > 0:
            opts.append({"tipo": "entrada", "extra": extra,
                         "texto": f"Com mais {pricing._brl(extra)} de entrada, a parcela em {cur_n}x cabe nos {pricing._brl(lim)}"})
    if not st["p"].get("app"):
        lo = pricing.market_price(car, st) * .020
        if lim and lo <= lim:
            opts.append({"tipo": "assinatura", "texto": f"Assinar: ofertas de mercado a partir de cerca de {pricing._brl(lo)} por mês, sem entrada"})
    return {"carro": {"id": best["id"], "nome": f"{best['brand']} {best['model']} {best['version']}", "nota_sem_limite": best["explain"]["priority_score"]},
            "texto": f"Nenhum carro cabe em tudo o que você pediu. O que mais combina com as suas prioridades é o {best['brand']} {best['model']}; veja o que o torna possível:",
            "opcoes": opts}


def used_instead(car, st):
    """The same model two years old: price from the depreciation curve, financed at the used-car rate, and its monthly cost
    over the same horizon. A rough guide, not an offer."""
    N = int(st["c"].get("anos") or 4)
    M = pricing.market_price(car, st)
    dep = car["dep_rate"]
    U = M * (1 - dep * 1.4) * (1 - dep) * pricing.km_resale_factor({"p": {"kmMes": 1100}}, 2)
    down = max(0.0, st["p"]["cash"] + (st.get("_trade_net") or 0))
    i = _rate(st) + USED_RATE_EXTRA / 100
    l = pricing.loan(max(0.0, U - down), i, int(st["f"].get("prazo") or 48), _fees(st)) if U > down else None
    r = pricing.opp_rate(st) * 12
    run = cap = 0.0
    v = U
    a0 = pricing.annual_costs(car, st, U, use_quote=False)
    for t in range(1, N + 1):
        run += pricing.ipva_rate(st, car) / 100 * v + pricing.insurance(car, v, st["p"])["annual"] + a0["fuel"] \
               + pricing.service_cost(car, st, t + 2) * 1.15  # out of the free-service period, more wear
        cap += v * r
        v *= 1 - dep
    resale = v * .95 * pricing.km_resale_factor(st, N)
    own = (U - resale + cap + run) / (12 * N)
    new_own = pricing.own_cost_month(car, st)
    return {"modelo": f"{car['brand']} {car['model']}", "ano": "2 anos de uso", "preco": U, "parcela": l["parc"] if l else 0,
            "taxa": i, "custo_mes": own, "custo_mes_novo": new_own, "economia_mes": new_own - own,
            "avisos": ["Garantia de fábrica restante menor (em geral 1 a 3 anos).", "Financiamento de usado tem juros maiores.",
                       "Confira histórico, laudo cautelar e recalls pela placa antes de fechar."]}


def versions(car, st, recs):
    """Other versions of the same model with another engine or fuel: does the dearer one pay for itself in fuel?"""
    by_id = {r["id"]: r for r in recs}
    sibs = [c for c in pricing.catalog() if c["brand"] == car["brand"] and c["model"] == car["model"] and c["id"] != car["id"]
            and c["id"] in by_id]
    if not sibs:
        return None
    s_all = {**st, "_vd_all": True}
    fuel_m = lambda c: pricing.annual_costs(c, s_all, use_quote=False)["fuel"] / 12  # noqa: E731
    me_p, me_f = pricing.neg_price(car, s_all), fuel_m(car)
    out = []
    for c in sorted(sibs, key=lambda c: c["price"])[:5]:
        dp, df = pricing.neg_price(c, s_all) - me_p, fuel_m(c) - me_f
        pays = None
        if dp > 0 and df < 0:
            pays = dp / -df
        elif dp < 0 and df > 0:
            pays = -dp / df
        out.append({"id": c["id"], "versao": c["version"], "combustivel": pricing.fuel_label(c), "dif_preco": dp, "dif_combustivel_mes": df,
                    "dif_custo_mes": by_id[c["id"]]["own_month"] - by_id[car["id"]]["own_month"] if car["id"] in by_id else None,
                    "meses_para_pagar": pays})
    concl = None
    dearer = [x for x in out if x["dif_preco"] > 0 and x["dif_combustivel_mes"] < 0]
    if dearer:
        x = dearer[0]
        yrs = int(st["c"].get("anos") or 4)
        pays = x["meses_para_pagar"] and x["meses_para_pagar"] <= 12 * yrs
        concl = (f"Pelo bolso, a versão {x['versao']} ({x['combustivel'].lower()}) "
                 + (f"se paga em {x['meses_para_pagar'] / 12:.1f} anos de economia de combustível.".replace(".", ",", 1) if pays else
                    f"não se paga em {yrs} anos rodando {int(st['p'].get('kmMes') or 0)} km por mês: escolha por outros motivos "
                    + ("(4x4, torque, carga)" if car['body'] in ('picape', 'picapem') else "(conforto, desempenho, rodízio)") + ", não pela economia."))
    cheaper = [x for x in out if x["dif_preco"] < 0 and x["dif_custo_mes"] is not None and x["dif_custo_mes"] < 0]
    if not concl and cheaper:
        x = min(cheaper, key=lambda x: x["dif_custo_mes"])
        concl = f"A versão {x['versao']} custa menos para comprar e para ter: {abs(x['dif_custo_mes']):,.0f} reais por mês a menos.".replace(",", ".")
    return {"base": car["version"], "opcoes": out, "conclusao": concl}


def trip(car, st, km=200):
    """A road trip with the car full: highway consumption about 10% worse loaded, and for an electric car the real
    highway range and charging stops."""
    p = st["p"]
    loaded = .9 if (p.get("pessoas") or 1) >= 4 else 1.0
    out = {"km": km}
    if car["fuel"] == "ev":
        rng = (car.get("ev_range_km") or 250) * .8  # highway speed takes about 20% of the official range
        kwh = km * car["kwh_100km"] / 100 * 1.15
        out.update(tipo="ev", autonomia_estrada=rng, paradas=max(0, int(-(-km // max(1, rng * .8))) - 1),
                   custo=kwh * (st["c"].get("kwh_pub") or 2.0),
                   texto=f"Na estrada o {car['model']} roda uns {rng:.0f} km por carga (80% da autonomia oficial). "
                         + (f"Uma viagem de {km} km cabe sem parar." if rng * .8 >= km else
                            f"Em {km} km, conte com {max(1, int(-(-km // max(1, rng * .8))) - 1)} parada(s) de recarga rápida."))
    else:
        kml = (car["kml_hwy"] or car["kml_city"] or 10) * loaded
        fuel = "diesel" if car["fuel"] == "diesel" else "gasolina"
        price = st["c"]["die"] if fuel == "diesel" else st["c"]["gas"]
        if car["fuel"] == "phev":
            kml = kml * 1.0
        out.update(tipo="comb", kml=kml, custo=km / kml * price,
                   texto=f"Na estrada{' com o carro cheio' if loaded < 1 else ''}, uns {kml:.1f} km/l de {fuel}: "
                         f"{km} km custam cerca de R$ {km / kml * price:,.0f}.".replace(",", "X").replace(".", ",").replace("X", "."))
    return out
