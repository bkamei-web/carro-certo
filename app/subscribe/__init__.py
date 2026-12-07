"""Subscribing instead of buying, with the money that would go into the car kept in fixed income.

- Programs (data/subscription_programs.json): official automaker subscription programs and rental companies' programs,
  each with its own site. No checkout of our own: the contract, the credit check and the payment happen on the program's
  site, opened from the plan with one click.
- Monthly fee: the lowest official fee found by the weekly offer crawl (offer_type 'assinatura', approved or auto-approved,
  read in the last FRESH_DAYS). Without one, an estimate (ESTIMATE_RATE of the price) clearly labelled as such.
- Investment: a simulation at the after-tax CDI and a link to the Tesouro Direto; no product recommendation and no
  investment flow of our own until there is a licensed partner ("parceiro" in the data file).
"""
from __future__ import annotations
import json
from datetime import date, timedelta
from ..config import DATA_DIR
from .. import pricing

FRESH_DAYS = 21
ESTIMATE_RATE = .024
MARKET_LOW, MARKET_HIGH = .020, .028  # monthly fee as a share of the price in public offers (Pulse ~2.0%, Dolphin Mini 2.35-2.7%, Corolla Cross 2.8%)


def _data() -> dict:
    p = DATA_DIR / "subscription_programs.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"programs": [], "investimento": None}


def km_terms(conditions: str | None) -> tuple[int | None, float | None]:
    """Monthly km allowance and price per extra km read from an offer's conditions ("franquia 1.500 km/mês; km excedente R$ 0,85")."""
    import re
    t = (conditions or "").lower()
    m = re.search(r"franquia[^0-9]{0,20}(\d{1,2}(?:\.\d{3})|\d{3,5})\s*km", t)
    k = re.search(r"excedente[^0-9]{0,20}r?\$?\s*(\d+(?:,\d{1,2})?)", t)
    return (int(m.group(1).replace(".", "")) if m else None, float(k.group(1).replace(",", ".")) if k else None)


def import_quotes(rows: list[dict], today: date | None = None) -> dict:
    """Admin CSV of real subscription prices (partner tables, quotes received): programa, marca, modelo, versao, mensalidade,
    prazo_meses, km_mes, km_excedente, uf, inclui, fonte_url, valido_ate. Stored as approved offers of the program."""
    from ..offers import store as offers
    progs = {p["id"]: p for p in _data().get("programs", [])}
    items, errors = {}, []
    for i, r in enumerate(rows, start=2):
        r = {k.strip().lower(): (v or "").strip() for k, v in r.items() if k}
        pid = r.get("programa")
        try:
            fee = float(r.get("mensalidade", "").replace(".", "").replace(",", ".")) if "," in r.get("mensalidade", "") else float(r.get("mensalidade") or 0)
        except ValueError:
            fee = 0
        if pid not in progs:
            errors.append(f"linha {i}: programa '{pid}' não cadastrado ({', '.join(progs)})"); continue
        if not 300 <= fee <= 60000:
            errors.append(f"linha {i}: mensalidade inválida"); continue
        ids = offers.match_models(r.get("marca"), " ".join(x for x in (r.get("modelo"), r.get("versao")) if x) or None)
        if not ids:
            errors.append(f"linha {i}: {r.get('marca')} {r.get('modelo')} não está no catálogo"); continue
        cond = "; ".join(x for x in [f"franquia {int(float(r['km_mes']))} km/mês" if r.get("km_mes") else None,
                                     f"km excedente R$ {r['km_excedente'].replace('.', ',')}" if r.get("km_excedente") else None,
                                     r.get("uf"), r.get("inclui")] if x)
        o = {"brand": r.get("marca"), "model": r.get("modelo"), "version": r.get("versao") or None, "offer_type": "assinatura",
             "rate_month_pct": None, "down_min_pct": None, "term_max": int(float(r["prazo_meses"])) if r.get("prazo_meses") else None,
             "list_price": None, "offer_price": fee, "bonus_value": None, "valid_from": (today or date.today()).isoformat(),
             "valid_until": r.get("valido_ate") or None, "audience": "pf", "conditions": cond, "evidence": "importado pelo admin",
             "evidence_in": "planilha", "confidence": "alta", "source_url": r.get("fonte_url") or progs[pid]["url"], "model_ids": ids}
        items.setdefault(pid, []).append((o, "approved", []))
    n = 0
    for pid, its in items.items():
        offers.save_offers({"id": pid, "kind": "assinatura", "name": progs[pid]["nome"], "url": progs[pid]["url"]}, its, "admin_csv")
        n += len(its)
    return {"importadas": n, "erros": errors}


def official_fees(car: dict, today: date | None = None) -> list[dict]:
    """Official monthly fees for this catalog version, lowest per program."""
    try:
        from ..offers import store as offers
        cutoff = ((today or date.today()) - timedelta(days=FRESH_DAYS)).isoformat()
        best = {}
        for o in offers.live_offers(offer_type="assinatura", today=today):
            if car["id"] not in (o.get("model_ids") or []) or not o.get("offer_price") or (o.get("last_seen") or "") < cutoff:
                continue
            if o["source_id"] not in best or o["offer_price"] < best[o["source_id"]]["offer_price"]:
                best[o["source_id"]] = o
        return sorted(({"programa": s, "mensalidade": o["offer_price"], "prazo_meses": o.get("term_max"), "condicoes": _clean_cond(o.get("conditions")),
                        "versao": o.get("version"), "fonte": o.get("source_url"),
                        "km_mes": km_terms(o.get("conditions"))[0], "km_excedente": km_terms(o.get("conditions"))[1]}
                       for s, o in best.items()), key=lambda x: x["mensalidade"])
    except Exception:
        return []


GENERIC = {"auto", "at", "mt", "cvt", "flex", "turbo", "tsi", "tgdi", "mpi", "aut", "manual", "hybrid", "híbrido", "hev", "1.0", "1.3", "1.6", "2.0"}


def _clean_cond(t):
    """Conditions read from a site, without scraping leftovers ("BR;", "(texto do site)")."""
    import re
    if not t:
        return t
    t = re.sub(r";\s*BR\s*;", ";", t)
    t = re.sub(r"^BR\s*;\s*", "", t)
    return re.sub(r"\s*\(texto do site\)", "", t).strip(" ;")


def same_version(offer_version: str | None, car_version: str) -> bool:
    """An offer read for another trim or engine of the model is not this car's price: 'Tera 170 TSI/MPI' is not 'Tera High 200 TSI'."""
    import re
    if not offer_version:
        return True
    tok = lambda s: {t for t in re.split(r"[\s/()-]+", s.lower()) if t and not re.fullmatch(r"\d{2}/\d{2}", t)}  # noqa: E731
    o, c = tok(offer_version) - GENERIC, tok(car_version) - GENERIC
    nums_o = {t for t in o if t.isdigit()}
    nums_c = {t for t in c if t.isdigit()}
    if nums_o and nums_c and not nums_o & nums_c:
        return False
    words_o = {t for t in o if not t.isdigit()}
    words_c = {t for t in c if not t.isdigit()}
    return not words_o or words_o == words_c  # the trim names must match exactly: Comfortline is not Highline


def _np_price(car):
    from ..buy import national_price
    return national_price(car)["preco"]


def options(car: dict, st: dict, trade_net: float, P: float, today: date | None = None) -> dict:
    d = _data()
    all_fees = official_fees(car, today)
    fees = [f for f in all_fees if same_version(f.get("versao"), car["version"])]
    import re as _re
    words = lambda v: {t for t in _re.split(r"[\s/()-]+", (v or "").lower()) if t and not t.replace(".", "").isdigit()  # noqa: E731
                       and not _re.fullmatch(r"\d{2}/\d{2}", t)} - GENERIC
    specific = [f for f in fees if words(f.get("versao"))]
    generico = False
    if specific:
        fees = specific  # the price of the trim the buyer chose beats a price that names no trim
    elif fees and words(car["version"]):
        generico = True  # a price that names no trim is the "from" price of the model: a reference, not this version's price
    outra = next((f for f in all_fees if f not in fees), None)
    by_prog = {f["programa"]: f for f in fees}
    progs = []
    for p in d.get("programs", []):
        f = by_prog.get(p["id"])
        if not f and not any(m.lower() == car["brand"].lower() for m in p.get("marcas", [])):
            continue
        progs.append({"id": p["id"], "nome": p["nome"], "tipo": p["tipo"], "url": p["url"], "como": p.get("como"),
                      "mensalidade": f["mensalidade"] if f else None, "prazo_meses": f["prazo_meses"] if f else None,
                      "condicoes": f["condicoes"] if f else None, "fonte_preco": f["fonte"] if f else None})
    progs.sort(key=lambda x: (x["mensalidade"] is None, x["mensalidade"] or 0, x["tipo"] != "montadora"))
    quote = float(st["c"].get("assinatura") or 0)
    if quote > 0:  # a quote the buyer got (rental companies such as Localiza only price after name, CPF and CEP)
        fee, origem = quote, "cotacao"
    elif fees:
        fee, origem = fees[0]["mensalidade"], "oficial"
    else:
        from ..buy import national_price  # rental companies price on the market price, not on a company's direct-sale discount
        fee, origem = national_price(car)["preco"] * ESTIMATE_RATE, "estimativa"
    km_user = float(st["p"].get("kmMes") or 0)
    franquia = None
    if origem == "oficial" and fees[0].get("km_mes"):
        extra_km = max(0.0, km_user - fees[0]["km_mes"])
        # driving past the plan's allowance is charged per km; without a published price, assume a higher plan costs ~R$ 0,60/km more
        extra_rs = extra_km * (fees[0].get("km_excedente") or .6)
        franquia = {"km_mes": fees[0]["km_mes"], "seu_km": km_user, "km_a_mais": extra_km, "custo_extra": extra_rs,
                    "preco_km": fees[0].get("km_excedente"), "mensalidade_base": fee}
        fee += extra_rs
    contrato = fees[0].get("prazo_meses") if origem == "oficial" else None
    if origem == "oficial" and not fees[0].get("km_mes"):
        # the lowest price a site shows is the smallest allowance (500 km/month): count the extra km like the other offers
        extra_km = max(0.0, km_user - 500)
        extra_rs = extra_km * .6
        franquia = {"km_mes": 500, "seu_km": km_user, "km_a_mais": extra_km, "custo_extra": extra_rs, "preco_km": None,
                    "mensalidade_base": fee, "presumida": True,
                    "aviso": "O programa não informa a franquia deste preço: consideramos a menor (500 km/mês) e o km a mais estimado; confira antes de assinar."}
        fee += extra_rs
    months = contrato or 24  # market contracts run 24 months; the limit and the verdict use the same one
    cmp = pricing.buy_vs_subscribe(car, st, trade_net, fee, contract_months=months)
    limit = pricing.subscribe_break_even(car, st, trade_net, contract_months=months)
    # A verdict needs a real fee: with only an estimate the buyer gets the limit to compare a quote against.
    # Within 5% of the limit the two paths are a tie: fees, km franchise and resale move more than that.
    motivo_depende = None
    entrada = car["price"] <= min((c["price"] for c in pricing.catalog() if c["brand"] == car["brand"] and c["model"] == car["model"]),
                                  default=car["price"])
    if entrada and generico:
        generico = False  # the "from" price of the model is the entry trim's price: the buyer's own
    if origem == "estimativa":
        veredito = "sem_cotacao"
    elif (origem == "oficial" and generico and fee > limit * 1.05) or (
            (franquia or {}).get("mensalidade_base", fee) > limit * 1.05):
        veredito = "comprar"  # even before any extra km the fee passes the limit: more km or a pricier trim only add to it
    elif (franquia and (franquia.get("km_mes") is None or franquia.get("presumida")) and km_user > 1500) or (
            origem == "cotacao" and km_user > 1500 and not st["c"].get("assinatura_franquia")):
        veredito, motivo_depende = "depende", "franquia"  # unknown km allowance and a lot of driving: the extra km can turn the result
    elif origem == "oficial" and generico and fee <= limit * .7:
        veredito = "assinar"  # even if the buyer's trim costs a good deal more, it stays under the limit
    elif origem == "oficial" and (generico or fee < _np_price(car) * MARKET_LOW * .9):
        veredito, motivo_depende = "depende", "versao"  # far below what the market charges: probably the smallest plan or another version
    elif abs(cmp["ganho_assinando"]) < 5000:
        veredito = "empate"
    else:
        veredito = "assinar" if cmp["ganho_assinando"] > 0 else "comprar"
    from ..buy import national_price as _np
    base_price = _np(car)["preco"]
    aviso = {"cotacao": None, "oficial": None,
             "estimativa": "Ainda não há preço oficial de assinatura lido para esta versão. Ofertas de mercado ficam entre 2,0% e 2,8% "
                           "do preço do carro por mês; informe a cotação que você receber para ter o veredito."}[origem]
    return {"programas": progs, "mensalidade": fee, "oficial": origem == "oficial", "origem": origem,
            "programa_do_preco": next((p["nome"] for p in progs if origem == "oficial" and p["id"] == fees[0]["programa"]), None),
            "comparacao": cmp, "recomenda_assinar": veredito == "assinar", "veredito": veredito, "motivo_depende": motivo_depende, "generico": generico,
            "faixa_mercado": [base_price * MARKET_LOW, base_price * MARKET_HIGH], "investimento": (d.get("investimento_pj") if pricing.norm_regime(st) in ("real", "presumido") else
                                {**d.get("investimento_pj", {}), "aviso": "Simulação com o CDI líquido de IR, não é recomendação de investimento."})
                               if pricing.is_pj(st) else d.get("investimento"),
            "limite_mensal": limit, "limite_pct": limit / P if limit and P else None, "franquia": franquia,
            "aviso": ((aviso + " ") if aviso else "") + (("O preço lido não diz a versão: é o 'a partir de' do modelo, que costuma ser o da versão de entrada, como a sua. "
                                                          if entrada else "O preço lido não diz a versão: é o 'a partir de' do modelo; a sua versão costuma custar mais. ")
                                                         if generico else "") + ("Picape de trabalho: confirme que o contrato permite uso comercial, carga e adaptações "
                                                          "(rack, escada); assinando, você também perde o desconto de venda direta."
                                                          if car["body"] in ("picape", "picapem") and pricing.is_pj(st) else "") or None,
            "prazo_contrato": contrato, "reajuste_aviso": "Depois do contrato a mensalidade é renovada com reajuste; a comparação assume 6% ao ano.",
            "outra_versao": {"versao": outra["versao"], "mensalidade": outra["mensalidade"], "programa": outra["programa"]} if outra and origem != "oficial" else None,
            "mostrar": quote > 0 or not ((pricing.venda_direta(st) and (veredito == "comprar" or (origem == "estimativa" and limit is not None
                                                                                       and base_price * MARKET_LOW > limit)))
                            or st["p"].get("uso") == "terra" or km_user > 3000),
            "pct_renda": (fee + cmp["fuel_month"]) / st["p"]["renda"] if st["p"].get("renda") else None,
            "tendencia": None if origem != "estimativa" or not limit else
                         "assinar" if base_price * MARKET_HIGH <= limit else "comprar" if base_price * MARKET_LOW >= limit else "depende"}
