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


def terms(car, st, trade_net, plan=None):
    """Installment, total paid and interest for each term, with the same down payment and the same rate as the
    plan the buyer is looking at (captive bank, campaign or bank CDC), so the table never contradicts the plan."""
    pl = (plan or {}).get("loan")
    if pl and pl.get("base"):
        base, rate = pl["base"], pl["i"]
    else:
        P = pricing.neg_price(car, st) + (st["c"].get("emplac") or 0)
        base, rate = P - max(0.0, st["p"]["cash"] + trade_net), _rate(st)
    if base <= 0:
        return None
    renda = st["p"].get("renda") or 0
    out = []
    for n in TERMS:
        l = pricing.loan(base, rate, n, _fees(st))
        out.append({"prazo": n, "parcela": l["parc"], "total": l["total"], "juros": l["total"] - base,
                    "pct_renda": l["parc"] / renda if renda else None,
                    "cabe": not st["p"].get("parcMax") or l["parc"] <= st["p"]["parcMax"]})
    return {"financiado": base, "taxa_mes": rate, "plano": (plan or {}).get("name"), "opcoes": out}


def unlock(recs, st, trade_net):
    """When the best match breaks a stated limit, say what would make a car that fits the rest of the profile possible:
    a longer term, a bigger down payment, or subscribing.
    Round 15, item 9 — a longer term fitting is not the end of the question. When the best match
    fits everything only because a longer term fixes the installment, the buyer still wants to
    know how much more down payment makes the chosen term fit (Rafael: the 60x/72x fit, so
    destravar came back empty and the 48x answer never appeared). Only return None when the
    chosen term fits too."""
    lim, cur_n = st["p"].get("parcMax") or 0, int(st["f"].get("prazo") or 48)
    gap48 = None  # the best top-5 match that fits everything except the chosen term's installment
    if lim and any(r["dentro_do_perfil"] for r in recs[:5]):
        over = [r for r in recs[:5] if r["dentro_do_perfil"] and (r.get("parc_est") or 0) > lim]
        if over:
            gap48 = max(over, key=lambda r: r["explain"]["priority_score"])
        else:
            return None  # something near the top already fits everything, at the chosen term too
    if not gap48 and any(r["dentro_do_perfil"] for r in recs[:5]):  # something near the top already fits everything
        return None
    pay = ("Parcela estimada", "Custa ", "Sai do bolso", "Parcela, seguro e IPVA")
    soft = ("Sem tomada em casa", "É automático", "Plug-in sem tomada", "É sedã compacto", "Custa menos da metade")
    only_money = [r for r in recs if all(a["pontos"] >= 0 or a["motivo"].startswith(pay + soft) or "nível fraco" in a["motivo"]
                                         for a in r["explain"]["adjustments"])]
    if not only_money:
        cheap = min(recs, key=lambda r: r["preco_efetivo"]) if recs else None
        hint = f" O mais barato que combina com o resto é o {cheap['brand']} {cheap['model']} ({pricing._brl(cheap['preco_efetivo'])})." if cheap else ""
        return {"texto": "Nenhum carro cabe em todas as suas escolhas ao mesmo tempo." + hint, "opcoes": []}
    down = max(0.0, st["p"]["cash"] + trade_net)
    s_all = {**st, "_vd_all": True}
    emp = st["c"].get("emplac") or 0
    need = lambda r: pricing.neg_price(pricing.car_by_id(r["id"]), s_all) + emp - down  # noqa: E731
    # Round 15, phase 3 — the plan's rate per car, not the market rate: the card's installments
    # (parc_est / parc_72x) already use each car's captive-bank or campaign rate, and destravar
    # quoted the market CDC (~1,97%/mês) for the same car — Rafael's HB20 Limited "didn't fit
    # even in 72x (R$ 2.829)" while its card showed 72x R$ 2.111. Same helper recommend() uses.
    from . import rates as _rates
    _snap, _promos = _rates.snapshot(), _rates.promotions()
    plan_i = lambda car: pricing._plan_rate(car, st, _snap, _promos)  # noqa: E731
    orc = st["p"].get("orc") or 0
    only_money = [r for r in only_money if not orc or r["preco_efetivo"] <= orc * 1.3] or only_money  # the smallest change first
    fits72 = [r for r in only_money if need(r) <= 0 or not lim
              or pricing.loan(need(r), plan_i(pricing.car_by_id(r["id"])), 72, _fees(st))["parc"] <= lim]
    if gap48:  # the 48x question is about this car: it fits everything else, only the chosen term is over
        best = gap48
    elif fits72:  # the best match that a longer term alone makes possible
        best = max(fits72, key=lambda r: (r["explain"]["priority_score"], -r["own_month"]))
    else:  # otherwise the closest to fitting among the good matches
        top_p = max(r["explain"]["priority_score"] for r in only_money)
        best = min([r for r in only_money if r["explain"]["priority_score"] >= top_p - 12], key=need)
    car = pricing.car_by_id(best["id"])
    P = pricing.neg_price(car, s_all) + emp
    i = plan_i(car)  # this car's plan rate: the 60x/72x options and the extra down payment below match its card
    opts = []
    if P > (st["p"].get("orc") or 0):
        opts.append({"tipo": "orcamento", "texto": f"Subir o teto de preço para {pricing._brl(P - (st['c'].get('emplac') or 0))}"})
    for n in (60, 72):
        if n > cur_n and P - down > 0:
            l = pricing.loan(P - down, i, n, _fees(st))
            opts.append({"tipo": "prazo", "prazo": n, "parcela": l["parc"], "cabe": not lim or l["parc"] <= lim,
                         "texto": f"Em {n}x a parcela fica em {pricing._brl(l['parc'])}" + (" e cabe no seu limite" if not lim or l["parc"] <= lim else "")})
    if lim and P - down > 0:
        pc = pricing.loan(P - down, i, cur_n, _fees(st))["parc"]
        extra = (P - down) * (pc - lim) / pc  # the same rule the payment step uses
        if extra > 0:
            opts.append({"tipo": "entrada", "extra": extra,
                         "texto": f"Com mais {pricing._brl(extra)} de entrada, a parcela em {cur_n}x cabe nos {pricing._brl(lim)}"})
    if not st["p"].get("app"):
        lo = pricing.market_price(car, st) * .020
        if lim and lo <= lim:
            opts.append({"tipo": "assinatura", "texto": f"Assinar: ofertas de mercado a partir de cerca de {pricing._brl(lo)} por mês, sem entrada"})
    if gap48:  # it fits everything except the chosen term: say which term fits, then answer the 48x question
        _fit = [o for o in opts if o["tipo"] == "prazo" and o["cabe"]]
        if _fit:
            texto = (f"O {best['brand']} {best['model']} cabe no seu limite de {pricing._brl(lim)}"
                     f" em {_fit[0]['prazo']}x ({pricing._brl(_fit[0]['parcela'])});"
                     f" para a parcela caber em {cur_n}x:")
        else:  # not even 72x fits: say so plainly instead of claiming it fits (Anderson locally,
            # Rafael: 72x is R$ 11 over) — the entrada option below still answers the 48x question
            _p72 = pricing.loan(P - down, i, 72, _fees(st))["parc"] if P - down > 0 else 0
            texto = (f"O {best['brand']} {best['model']} não cabe no seu limite de {pricing._brl(lim)}"
                     + (f" nem em 72x ({pricing._brl(_p72)});" if _p72 else ";")
                     + f" para a parcela caber em {cur_n}x:")
    else:
        texto = (f"Nenhum carro cabe em tudo o que você pediu. "
                 + (f"O primeiro da lista, o {best['brand']} {best['model']}, fica possível assim:" if best["id"] == recs[0]["id"] else
                    f"O primeiro da lista é o {recs[0]['brand']} {recs[0]['model']}; o que fica possível com a menor mudança é o "
                    f"{best['brand']} {best['model']}:"))
    return {"carro": {"id": best["id"], "nome": f"{best['brand']} {best['model']} {best['version']}", "nota_sem_limite": best["explain"]["priority_score"]},
            "texto": texto,
            "opcoes": opts}


def used_instead(car, st):
    """The same model two years old: price from the depreciation curve, financed at the used-car rate, and its monthly cost
    over the same horizon. A rough guide, not an offer."""
    import csv
    from .valuation import engine as _engine
    rows = list(csv.DictReader(open(pricing.DATA_DIR / "used_families.csv", encoding="utf-8")))
    first = None
    for r in rows:
        if r["brand"].lower() == car["brand"].lower() and r["model"].lower() == car["model"].lower():
            first = int(r["first_year"] or 0) or None
    if first is None:
        # Split families (round 15, item 3): the valuation aggregates sub-families
        # (valuation/engine.py SUBFAMILIES, via subfamilies()), but this path matched
        # the CSV by exact model — "City Sedan" never matched the parent row "City",
        # so Fernanda's seminovo said the model was not in the used table while the
        # valuation of the same model worked. Reuse the engine helper as the authority
        # for "this is a split family" instead of duplicating the mapping: a car whose
        # model is a child of a split parent's model uses the parent's first_year.
        for r in rows:
            if (r["brand"].lower() == car["brand"].lower() and _engine.subfamilies(r["family_id"])
                    and car["model"].lower().startswith(r["model"].lower() + " ")):
                first = int(r["first_year"] or 0) or None
                break
    if first is None or first > 2024:  # no two-year-old car of this model exists yet (or we do not know it)
        # Round 18, item 6b — say it plainly instead of silence / a bare
        # "not in the table": there is no seminovo of this model in the base
        # yet because the model is too new, and NO price is estimated for it
        # (never invent a seminovo price). Eduardo's Yaris Cross is the case:
        # the model has no row in used_families.csv at all, so the old text
        # only said it was missing from a table the buyer never asked about.
        return {"disponivel": False,
                "motivo": (f"O {car['brand']} {car['model']} chegou ao Brasil em {first}: ainda não há seminovo "
                           "deste modelo na base — modelo novo demais para já ter seminovos de dois anos "
                           "com preço de referência.") if first and first > 2024 else
                          (f"Ainda não há seminovo do {car['brand']} {car['model']} na base — modelo novo demais: "
                           "o modelo não está na tabela de usados que usamos como referência, então não "
                           "estimamos um preço de seminovo para ele.")}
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
    lost = pricing.charge_hours(car, st["p"]) * 30 * 12 * N if car["fuel"] == "ev" and not st["p"].get("recarga") and st["p"].get("app") else 0.0
    own = (U - resale + cap + run + lost) / (12 * N)
    new_own = pricing.own_cost_month(car, st)
    return {"disponivel": True, "modelo": f"{car['brand']} {car['model']}", "ano": "2 anos de uso", "preco": U, "parcela": l["parc"] if l else 0,
            "taxa": i, "custo_mes": own, "custo_mes_novo": new_own, "economia_mes": new_own - own,
            "avisos": ["Garantia de fábrica restante menor (em geral 1 a 3 anos).", "Financiamento de usado tem juros maiores.",
                       "Confira histórico, laudo cautelar e recalls pela placa antes de fechar."]}


def versions(car, st, recs):
    """Other versions of the same model with another engine or fuel: does the dearer one pay for itself in fuel?"""
    by_id = {r["id"]: r for r in recs}
    p = st["p"]
    fits = lambda c: ((p.get("cambio") not in ("auto", "manual") or c["trans"] == p["cambio"])  # noqa: E731
                      and c["seats"] >= (p.get("pessoas") or 1))
    sibs = [c for c in pricing.catalog() if c["brand"] == car["brand"] and c["model"] == car["model"] and c["id"] != car["id"]
            and c["id"] in by_id and fits(c)]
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
        x = {"id": c["id"], "versao": c["version"], "combustivel": pricing.fuel_label(c), "dif_preco": dp, "dif_combustivel_mes": df,
             "cambio": "automático" if c["trans"] == "auto" else "manual", "cv": c["hp"], "dif_cv": c["hp"] - car["hp"],
             "lugares": c["seats"], "carga_l": c["trunk_l"],
             "dif_custo_mes": by_id[c["id"]]["own_month"] - by_id[car["id"]]["own_month"] if car["id"] in by_id else None,
             "meses_para_pagar": pays}
        if c["fuel"] == "phev" and not p.get("recarga") and p.get("garagem"):
            # Round 15, item 9 — Renata: she has a garage but no charger yet, so the comparison
            # above prices the PHEV as if it almost never charged (10% of km on the battery).
            # A PHEV buyer with a garage would fit a charger: show the same comparison with home
            # charging, without counting the charger install (not priced here).
            st_chg = {**s_all, "p": {**s_all["p"], "recarga": True}}
            df_chg = pricing.annual_costs(c, st_chg, use_quote=False)["fuel"] / 12 - me_f
            pays_chg = dp / -df_chg if dp > 0 and df_chg < 0 else None
            x["dif_combustivel_mes_com_recarga"] = df_chg
            x["meses_para_pagar_com_recarga"] = pays_chg
            yrs = int(st["c"].get("anos") or 4)
            x["com_recarga_texto"] = (
                f"Com recarga em casa (você tem garagem), a {c['version']} economizaria "
                f"{pricing._brl(-df_chg)}/mês de combustível e "
                + (f"se pagaria em {pays_chg / 12:.1f} anos.".replace(".", ",", 1)
                   if pays_chg and pays_chg <= 12 * yrs else
                   f"não se paga em {yrs} anos nem com recarga em casa.")
                + " (sem contar o custo de instalar a tomada.)")
        out.append(x)
    concl = None
    dearer = [x for x in out if x["dif_preco"] > 0 and x["dif_combustivel_mes"] < 0]
    if dearer:
        x = dearer[0]
        yrs = int(st["c"].get("anos") or 4)
        pays = x["meses_para_pagar"] and x["meses_para_pagar"] <= 12 * yrs
        concl = (f"Pelo bolso, a versão {x['versao']} ({x['combustivel'].lower()}) economiza "
                 f"{pricing._brl(-x['dif_combustivel_mes'])}/mês de combustível e "
                 + (f"se paga em {x['meses_para_pagar'] / 12:.1f} anos de economia de combustível.".replace(".", ",", 1) if pays else
                    f"não se paga em {yrs} anos rodando {_n(st['p'].get('kmMes') or 0)} km por mês: escolha por outros motivos "
                    + ("(4x4, torque, carga)" if car['body'] in ('picape', 'picapem') else
                       "(conforto, desempenho, rodízio)" if st['p'].get('uf') == "SP" and st['p'].get('reg') == "capital" else "(conforto, desempenho)")
                    + ", não pela economia."))
        if x.get("com_recarga_texto"):
            concl += " " + x["com_recarga_texto"]
    cheaper = [x for x in out if x["dif_preco"] < 0 and x["dif_custo_mes"] is not None and x["dif_custo_mes"] < 0]
    if not concl and cheaper:
        x = min(cheaper, key=lambda x: x["dif_custo_mes"])
        concl = f"A versão {x['versao']} custa menos para comprar e para ter: {abs(x['dif_custo_mes']):,.0f} reais por mês a menos.".replace(",", ".")
    if not concl and out and all(abs(x["dif_combustivel_mes"]) < 30 for x in out):
        concl = ("As outras versões gastam quase o mesmo combustível: a diferença de preço compra equipamentos e acabamento, não economia. "
                 "Compare pelo que você vai usar no dia a dia.")
    for x in out:
        if x["lugares"] != car["seats"]:
            concl = (concl or "") + (f" A {x['versao']} tem {x['lugares']} lugares e {x['carga_l']} L de "
                                     + ("caçamba" if car["body"] in ("picape", "picapem") else "porta-malas")
                                     + f" (esta: {car['seats']} lugares e {car['trunk_l']} L).")
    extra = []
    if car["body"] in ("picape", "picapem"):
        die = [x for x in out if "diesel" in x["combustivel"].lower()]
        if car["fuel"] != "diesel" and die:
            x = die[0]
            extra.append(f"Diesel compensa? A {x['versao']} custa {pricing._brl(x['dif_preco'])} a mais e "
                         + (f"economiza {pricing._brl(-x['dif_combustivel_mes'])}/mês de combustível" if x["dif_combustivel_mes"] < 0 else "não gasta menos")
                         + "; o diesel vale mais pela força com carga e na terra do que pela conta"
                         + (f". A {x['versao']} é 4x4, e a {car['version']} é 4x2." if ("4X4" in x["versao"].upper() and "4X4" not in car["version"].upper()) else "."))
        elif car["fuel"] == "diesel":
            extra.append("Diesel: mais torque com carga e reboque, e procura maior no usado em regiões agrícolas (a conta de revenda não conta com isso); a manutenção é mais cara que a do flex.")
    if car["fuel"] in ("ice",) and not any(x["combustivel"].lower().startswith(("híbrido", "elétrico", "plug")) for x in out):
        weak = lambda r: any(at["peso"] >= 4 and at["nivel"] == "fraco" for at in r["explain"]["attributes"])  # noqa: E731
        hyb = [r for r in recs if r["body"] == car["body"] and r["fuel"] in ("hev", "phev") and r["id"] != car["id"] and not weak(r)]
        if hyb:
            h = min(hyb, key=lambda r: r["own_month"])
            me = by_id.get(car["id"])
            if me:
                d = h["own_month"] - me["own_month"]
                kind = "plug-in" if h["fuel"] == "phev" else "híbrido"
                notes = [w for w in h["warn"] if w.startswith(("Custa ", "Plug-in sem tomada", "Parcela estimada"))][:1]
                extra.append(f"Híbrido do mesmo tipo: o {h['brand']} {h['model']} {h['version']} ({kind}) custa {pricing._brl(abs(d))}/mês "
                             + ("a mais" if d > 0 else "a menos") + " para ter, contando combustível e perda de valor"
                             + (f"; {notes[0][0].lower() + notes[0][1:]}" if notes else "") + ".")
    import re
    # diesel pickups are all turbo; "Hybrid" in a combustion version is a turbo mild hybrid (Pulse, Fastback, Tiggo 5X Pro)
    is_turbo = lambda v: bool(re.search(r"turbo|tsi|tgdi|\bt\d{3}\b|\bthp\b|\btgi\b|\becoboost\b|diesel|hybrid|\b1\.\dt\b", v.lower()))  # noqa: E731
    cat = {c["id"]: c for c in pricing.catalog()}
    turbo = [x for x in out if is_turbo(x["versao"]) != is_turbo(car["version"]) and x["dif_cv"] != 0
             and cat[x["id"]]["fuel"] in ("ice", "mhev") and car["fuel"] in ("ice", "mhev")]
    if turbo:
        x = turbo[0]
        extra.append(f"Turbo x aspirado: a {x['versao']} tem {x['cv']} cv ({'+' if x['dif_cv'] >= 0 else '−'}{abs(x['dif_cv'])} cv) e custa "
                     f"{pricing._brl(abs(x['dif_preco']))} {'a mais' if x['dif_preco'] > 0 else 'a menos'}; o turbo dá mais força em subida "
                     "e ultrapassagem e costuma gastar parecido na estrada.")
    elif is_turbo(car["version"]) and car["trans"] == "auto" and car["fuel"] in ("ice", "mhev"):  # no aspirated sibling: the closest aspirated automatic of the same type
        orc = p.get("orc") or 0
        bad = lambda r: any(at["peso"] >= 4 and at["nivel"] == "fraco" for at in r["explain"]["attributes"]) or any(  # noqa: E731
            "mal avaliado" in w or "Latin NCAP: só" in w for w in r["warn"])
        asp = [r for r in recs if r["body"] == car["body"] and r["trans"] == "auto" and r["fuel"] in ("ice", "mhev")
               and not is_turbo(r["version"]) and r["id"] != car["id"] and not bad(r) and (not orc or r["preco_efetivo"] <= orc)]
        me = by_id.get(car["id"])
        if me:  # the question is "is the turbo worth paying more": only a cheaper aspirated car answers it
            asp = [r for r in asp if r["preco_efetivo"] < me["preco_efetivo"]]
        if not asp and me:
            extra.append("Turbo x aspirado: entre os automáticos do mesmo tipo dentro do seu orçamento, não há um aspirado mais barato "
                         "que combine com você; na prática, a escolha já é entre motores turbo.")
        if asp and me:
            a = min(asp, key=lambda r: abs(r["price"] - car["price"]))
            d = me["own_month"] - a["own_month"]
            dpp = a["preco_efetivo"] - me["preco_efetivo"]
            extra.append(f"Turbo x aspirado: o {a['brand']} {a['model']} {a['version']} ({a['hp']} cv, aspirado) custa "
                         f"{pricing._brl(abs(dpp))} {'a menos' if dpp < 0 else 'a mais'} e "
                         f"{pricing._brl(abs(d))}/mês {'a menos' if d > 0 else 'a mais'} para ter; o turbo ({car['hp']} cv) "
                         "dá mais fôlego com o carro cheio e em subida.")
    if p.get("uso") == "terra" and car["body"] in ("picape", "picapem"):
        named = next((x for x in out if concl and x["versao"] in concl), None)
        nv = named["versao"] if named else car["version"]
        if "4X4" not in nv.upper() and "AWD" not in nv.upper():
            mine4 = "4X4" in car["version"].upper() or "AWD" in car["version"].upper()
            q4 = [x for x in out if "4X4" in x["versao"].upper() or "AWD" in x["versao"].upper()]
            cheaper4 = [x for x in q4 if x["dif_preco"] < 0]
            msg = (f"Atenção: a versão {nv} é 4x2; em barro e subida de terra a tração 4x4 faz diferença."
                   + (" A sua versão já é 4x4" + (f"; a 4x4 mais em conta deste modelo é a {min(cheaper4, key=lambda x: x['dif_preco'])['versao']}."
                                                  if cheaper4 else ", a mais em conta deste modelo.") if mine4
                      else (f" A 4x4 mais em conta deste modelo é a {min(q4, key=lambda x: x['dif_preco'])['versao']}." if q4 else "")))
            concl = (concl + " " + msg) if concl else msg
    from . import extras as _ex
    mine = _ex.equipment(car["id"])
    if mine:
        tem = [f"{mine['airbags']} airbags" if mine["airbags"] else None,
               "ar-condicionado " + mine["ar"] if mine["ar"] else None,
               "frenagem automática de emergência" if mine["aeb"] else None, "alerta de ponto cego" if mine["ponto_cego"] else None,
               "piloto automático adaptativo" if mine["acc"] else None,
               "espelhamento do celular sem fio" if mine["sem_fio"] else None, f"rodas de {mine['rodas']}" if mine["rodas"] else None]
        falta = [t for k, t in (("aeb", "frenagem automática de emergência"), ("acc", "piloto automático adaptativo"),
                                ("ponto_cego", "alerta de ponto cego")) if mine[k] is False]
        extra.insert(0, f"A {car['version']} vem com " + ", ".join(x for x in tem if x)
                     + (". Não tem " + " nem ".join(falta) if falta else "") + f". (itens de série segundo a imprensa, {mine['data'][:7]})")
    for x in out:
        oid = next((r["id"] for r in recs if r["brand"] == car["brand"] and r["model"] == car["model"] and r["version"] == x["versao"]), None)
        other = _ex.equipment(oid) if oid else None
        if mine and other:
            mais, menos = _ex.equipment_diff(mine, other), _ex.equipment_diff(other, mine)
            if mais:
                extra.append(f"A {x['versao']} tem a mais: " + ", ".join(mais) + ".")
            if menos:
                extra.append(f"A {x['versao']} não tem: " + ", ".join(menos) + ".")
    return {"base": car["version"], "opcoes": out, "conclusao": concl, "extras": extra}


def _n(x, d=0):
    return f"{x:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def trip(car, st, km=200):
    """A road trip, there and back, with the car full: highway consumption about 10% worse loaded, the fuel that pays off
    on the road, a plug-in using its battery first, and for an electric car the real highway range and charging stops."""
    p = st["p"]
    people = p.get("pessoas") or 1
    loaded = .9 if people >= 4 else 1.0
    total = km * 2
    out = {"km": km, "km_total": total}
    bag = ""
    trunk = car.get("trunk_l") or 0
    if people >= 6 and car.get("seats", 5) >= 7:  # with the third row in use the boot is what is left behind it
        trunk = (pricing._seven_seats().get(car["id"]) or {}).get("trunk7") or int(trunk * .35)
    if car["body"] in ("picape", "picapem"):
        bag = " Bagagem: na caçamba aberta, use capota marítima ou lona e prenda as malas; chuva e poeira entram."
    elif people >= 4 and trunk:
        bags = int(trunk // 100)  # a medium suitcase takes ~65 L, but shapes waste space: ~100 L each in practice
        bag = (f" Bagagem: o {'porta-malas' if car['body'] not in ('picape', 'picapem') else 'espaço de carga'} de {trunk} L"
               + (" (com todos os lugares ocupados)" if trunk != car.get("trunk_l") else "") + (f" leva 1 mala média" if bags == 1 else f" leva umas {bags} malas médias")
               + (f"; para {people} pessoas numa viagem longa fica apertado: use bolsas macias ou bagageiro de teto." if bags < people
                  else f": cabe uma mala média por pessoa ({people} pessoas){' e sobra espaço' if bags > people else ''}; "
                       "para 10 dias ou mais, malas médias e bolsas macias costumam caber."))
    serra = " Em serra, conte com 10% a 20% a mais de consumo."
    if car["fuel"] == "ev":
        rng = (car.get("ev_range_km") or 250) * .8  # highway speed takes about 20% of the official range
        kwh = total * car["kwh_100km"] / 100 * 1.15
        stops = max(0, int(-(-total // max(1, rng * .8))) - 1)
        home = min(total, rng) if p.get("recarga") else 0.0  # leaves home with a full battery charged at home prices
        cost_ev = (home * car["kwh_100km"] / 100 * 1.15 * (st["c"].get("kwh") or 1.0)
                   + (total - home) * car["kwh_100km"] / 100 * 1.15 * (st["c"].get("kwh_pub") or 2.0))
        out.update(tipo="ev", autonomia_estrada=rng, paradas=stops, custo=cost_ev)
        if p.get("uso") == "cidade" or p.get("app"):
            day = (p.get("kmMes") or 1500) / 26
            out["texto"] = (f"Na cidade o {car['model']} roda uns {_n(car.get('ev_range_km') or 250)} km por carga; você roda uns {_n(day)} km por dia, "
                            + ("então recarrega todo dia. " if (car.get('ev_range_km') or 250) * .9 // max(1, day) <= 1 else
                               f"então recarrega a cada {_n((car.get('ev_range_km') or 250) * .9 // max(1, day))} dias. ")
                            + f"Na estrada a autonomia cai para uns {_n(rng)} km.")
        else:
            out["texto"] = (f"Na estrada o {car['model']} roda uns {_n(rng)} km por carga (80% da autonomia oficial). "
                            + (f"Ida e volta ({km} km de ida, {_n(total)} km no total) cabem sem parar." if stops == 0 else
                               f"Ida e volta ({km} km de ida, {_n(total)} km no total): conte com {stops} {'parada' if stops == 1 else 'paradas'} de recarga rápida.")
                            + f" A energia sai por cerca de R$ {_n(out['custo'])}" + (" (a primeira carga em casa, o resto em carregador rápido)." if home else " em carregador público.") + serra + bag)
        return out
    pr = {"gas": st["c"]["gas"], "eta": st["c"]["eta"], "die": st["c"]["die"], "kwh": st["c"].get("kwh") or 1.0,
          "kwh_pub": st["c"].get("kwh_pub") or 2.0}
    road = {**p, "uso": "estrada"}
    kml = (car["kml_hwy"] or car["kml_city"] or 10) * loaded
    if car["fuel"] == "diesel":
        fuel, price = "diesel", pr["die"]
    elif car["flex"] and pr["eta"] / (kml * .7) < pr["gas"] / kml:
        fuel, price, kml = "etanol", pr["eta"], kml * .7
    else:
        fuel, price = "gasolina", pr["gas"]
    ev_km = 0.0
    if car["fuel"] == "phev" and p.get("recarga"):
        ev_km = min(total, (car.get("ev_range_km") or 0) * .8)  # leaves with a full battery
    cost = (total - ev_km) / kml * price + ev_km * car["kwh_100km"] / 100 * 1.1 * pr["kwh"]
    del road
    out.update(tipo="comb", kml=kml, combustivel=fuel, custo=cost,
               texto=(f"Na estrada{' com o carro cheio' if loaded < 1 else ''}, uns {_n(kml, 1)} km/l de {fuel}"
                      + (f", depois dos primeiros {_n(ev_km)} km na bateria" if ev_km else "")
                      + f". Ida e volta de {km} km ({_n(total)} km) custam cerca de R$ {_n(cost)}." + serra + bag))
    return out


def gearbox_hint(car, st, recs):
    """With gearbox "tanto faz" and a manual car chosen: what the cheapest automatic of the same types costs more."""
    p = st["p"]
    if p.get("cambio") in ("auto", "manual") or car["trans"] != "manual":
        return None
    me = next((r for r in recs if r["id"] == car["id"]), None)
    autos = [r for r in recs if r["trans"] == "auto" and (not p.get("corp") or r["body"] in p["corp"])]
    if not me or not autos:
        return None
    a = min(autos, key=lambda r: r["preco_efetivo"])
    dp, dm = a["preco_efetivo"] - me["preco_efetivo"], a["own_month"] - me["own_month"]
    return (f"Manual ou automático? O automático mais barato do seu perfil é o {a['brand']} {a['model']} {a['version']} "
            f"({pricing._brl(a['preco_efetivo'])}): {pricing._brl(abs(dp))} {'a mais' if dp > 0 else 'a menos'} no preço e "
            f"{pricing._brl(abs(dm))}/mês {'a mais' if dm > 0 else 'a menos'} para ter"
            + (f"; passa do seu teto de {pricing._brl(p['orc'])}" if p.get("orc") and a["preco_efetivo"] > p["orc"] else "") + ".")
