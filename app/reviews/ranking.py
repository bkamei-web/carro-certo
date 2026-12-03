"""Ranks catalog versions by what experts and owners say.

Per version, three numbers on 0-10, then a 0-100 reputation:

1. Experts (Autoesporte, Quatro Rodas...): each review's score is put on 0-10 (a comparison place becomes a score:
   1st of n = 10, last = 6). Each review is weighted by
     recency   half-life of 18 months; reviews older than 48 months are ignored (likely a previous generation)
     match     1.0 when it reviewed this version, 0.75 when it reviewed the model in general
     type      long-term test 1.2, comparison 1.1, road test 1.0, first impressions 0.6
   Reviews are averaged within each outlet first, and each outlet's weight is capped (1.5), so one outlet that
   publishes a lot does not outvote the others. The result is shrunk toward the average of rivals of the same
   type (k = 1 review's weight): a single review moves the score, it does not set it.

2. Owners (Reclame Aqui): the brand's 0-10 reputation for the most recent period (published, or recomputed with
   RA's formula from the four indicators). It is shrunk toward the average of all brands with k = 50 evaluated
   complaints, so a brand with few evaluations stays near the middle. Periods ending more than 12 months ago
   are ignored. Below 10 evaluated complaints there is no reputation (as on Reclame Aqui itself).
   It measures the AUTOMAKER's after-sales service (warranty, recalls, dealer network), not the car itself.

3. Combined: 0.6 experts + 0.4 owners, each scaled by its confidence (expert weight / 2; evaluations / 200).
   With only one side available, the reputation is that side, with lower confidence.
"""
from __future__ import annotations
from datetime import date
from statistics import mean
from . import store

HALF_LIFE_M, MAX_AGE_M = 18, 48
TYPE_W = {"longa_duracao": 1.2, "comparativo": 1.1, "avaliacao": 1.0, "primeiras_impressoes": 0.6}
MODEL_LEVEL_W = 0.75
OUTLET_CAP = 1.5
EXPERT_K = 1.0
RA_K, RA_MIN_EVAL, RA_MAX_AGE_M = 50, 10, 12
W_EXPERT, W_CONSUMER = 0.6, 0.4
PEER_GROUP = {"minivan": "suvg"}


def ra_label(score):
    """Reclame Aqui's reputation bands."""
    return ("Ótimo" if score >= 8 else "Bom" if score >= 7 else "Regular" if score >= 6 else "Ruim" if score >= 5 else "Não recomendada")


def level(reputation):
    """Level shown in the score card, on the same cut-offs as Reclame Aqui's bands (8 / 7 / 6 out of 10)."""
    return "ótimo" if reputation >= 80 else "bom" if reputation >= 70 else "médio" if reputation >= 60 else "fraco"


def _months(d_iso, today):
    d = date.fromisoformat(d_iso)
    return (today.year - d.year) * 12 + today.month - d.month + (today.day - d.day) / 30


def expert_score_0_10(r):
    if r.get("score_raw") is not None and r.get("score_scale"):
        return 10 * r["score_raw"] / r["score_scale"]
    return 10 - 4 * (r["position"] - 1) / (r["n_compared"] - 1)


def _fmt(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def build(today: date | None = None):
    """Index of reputation per catalog id, plus the brand table. Computed fresh from approved rows (cheap)."""
    from .. import pricing
    today = today or date.today()
    cons_rows, exp_rows = store.approved()
    cat = pricing.catalog()

    # ---- owners, per brand: latest fresh period
    brands = {}
    for r in sorted(cons_rows, key=lambda r: r["period_end"]):
        if _months(r["period_end"], today) <= RA_MAX_AGE_M and (r["evaluated"] is None or r["evaluated"] >= RA_MIN_EVAL):
            brands[r["brand"]] = r
    ra_mean = mean(r["ra_score"] for r in brands.values()) if brands else None
    consumer = {}
    for b, r in brands.items():
        n = r["evaluated"] or 0
        adj = (n * r["ra_score"] + RA_K * ra_mean) / (n + RA_K)
        per_k = (r["complaints"] * 2 / r["units_sold_12m"] * 1000) if r["complaints"] and r["units_sold_12m"] else None
        consumer[b] = {"fonte": store.SOURCES[r["source"]]["name"], "empresa": r["company"], "nota": round(r["ra_score"], 1),
                       "nota_ajustada": round(adj, 2), "reputacao": ra_label(r["ra_score"]), "respondidas_pct": r["answered_pct"],
                       "resolvidas_pct": r["solved_pct"], "voltariam_pct": r["would_return_pct"], "nota_consumidor": r["consumer_score"],
                       "reclamacoes": r["complaints"], "avaliadas": r["evaluated"], "tempo_resposta": r["avg_response"],
                       "reclamacoes_por_mil_vendidos_ano": round(per_k, 1) if per_k else None,
                       "periodo": [r["period_start"], r["period_end"]], "link": r["source_url"], "confianca": min(1.0, n / 200),
                       "sintetico": bool(r["synthetic"])}

    # ---- experts, per catalog id
    per_car = {}
    for r in exp_rows:
        age = _months(r["published_on"], today)
        if age > MAX_AGE_M:
            continue
        w = 0.5 ** (age / HALF_LIFE_M) * TYPE_W.get(r["review_type"], 1.0) * (1.0 if r["version_match"] else MODEL_LEVEL_W)
        for cid in r["model_ids"]:
            per_car.setdefault(cid, []).append((w, expert_score_0_10(r), r))
    raw = {}
    for cid, items in per_car.items():
        outlets = {}
        for w, s, r in items:
            o = outlets.setdefault(r["source"], [0.0, 0.0])
            o[0] += w
            o[1] += w * s
        tot = sum(min(OUTLET_CAP, w) for w, _ in outlets.values())
        avg = sum(min(OUTLET_CAP, w) * (ws / w) for w, ws in outlets.values()) / tot
        raw[cid] = (avg, tot, items)
    by_id = {c["id"]: c for c in cat}
    group_avg = {}
    for cid, (avg, tot, _) in raw.items():
        g = PEER_GROUP.get(by_id[cid]["body"], by_id[cid]["body"])
        group_avg.setdefault(g, []).append(avg)
    overall = mean(a for a, _, _ in raw.values()) if raw else None
    group_avg = {g: mean(v) for g, v in group_avg.items()}

    index = {}
    for c in cat:
        e = None
        if c["id"] in raw:
            avg, tot, items = raw[c["id"]]
            prior = group_avg.get(PEER_GROUP.get(c["body"], c["body"]), overall)
            adj = (tot * avg + EXPERT_K * prior) / (tot + EXPERT_K)
            items = sorted(items, key=lambda t: t[2]["published_on"], reverse=True)
            e = {"nota": round(avg, 1), "nota_ajustada": round(adj, 2), "avaliacoes": len(items),
                 "fontes": sorted({store.SOURCES[t[2]["source"]]["name"] for t in items}), "confianca": min(1.0, tot / 2),
                 "itens": [{"fonte": store.SOURCES[r["source"]]["name"], "tipo": r["review_type"], "data": r["published_on"],
                            "nota_0_10": round(s, 1), "nota_original": (f"{_fmt(r['score_raw'], 1)}/{r['score_scale']:g}" if r["score_raw"] is not None
                                                                         else f"{r['position']}º de {r['n_compared']}"),
                            "sobre": "esta versão" if r["version_match"] else f"o {r['model']} em geral",
                            "veredito": r["verdict"], "pros": r["pros"], "contras": r["cons"], "link": r["url"], "sintetico": bool(r["synthetic"])}
                           for _, s, r in items]}
        cr = consumer.get(c["brand"])
        we = W_EXPERT * e["confianca"] if e else 0
        wc = W_CONSUMER * cr["confianca"] if cr else 0
        if we + wc == 0:
            continue
        rep = 10 * ((we * e["nota_ajustada"] if e else 0) + (wc * cr["nota_ajustada"] if cr else 0)) / (we + wc)
        conf = we + wc  # 0..1
        index[c["id"]] = {"reputacao": round(rep), "confianca": "alta" if conf >= .7 else "média" if conf >= .35 else "baixa",
                          "especialistas": e, "consumidores": cr}
    return {"cars": index, "brands": consumer}


def describe(rep):
    """One plain-language line for the score card, e.g. 'especialistas 8,4/10 (Quatro Rodas, Autoesporte); Reclame Aqui da marca 7,9 (Bom)'."""
    parts = []
    if rep["especialistas"]:
        e = rep["especialistas"]
        parts.append(f"especialistas {_fmt(e['nota'])}/10 ({', '.join(e['fontes'])}, {e['avaliacoes']} "
                     f"{'avaliação' if e['avaliacoes'] == 1 else 'avaliações'})")
    if rep["consumidores"]:
        cr = rep["consumidores"]
        parts.append(f"{cr['fonte']} da marca {_fmt(cr['nota'])} ({cr['reputacao']})")
    return "; ".join(parts) + f"; confiança {rep['confianca']}"


def ranking(body=None, brand=None, max_price=None, origin=None, ids=None, limit=20, today=None):
    """Catalog versions ranked by reputation. Versions without any review are counted, not ranked."""
    from .. import pricing
    idx = build(today)
    rows, missing = [], 0
    for c in pricing.catalog():
        if body and c["body"] != body or brand and c["brand"].lower() != brand.lower() or max_price and c["price"] > max_price \
                or origin and c["brand_origin"] != origin or ids and c["id"] not in ids:
            continue
        rep = idx["cars"].get(c["id"])
        if not rep:
            missing += 1
            continue
        rows.append({"car_id": c["id"], "carro": f"{c['brand']} {c['model']} {c['version']}", "tipo": pricing.BODY[c["body"]],
                     "preco_tabela": c["price"], **rep, "resumo": describe(rep)})
    conf_rank = {"alta": 2, "média": 1, "baixa": 0}
    rows.sort(key=lambda r: (-r["reputacao"], -conf_rank[r["confianca"]], r["preco_tabela"]))
    for i, r in enumerate(rows, 1):
        r["posicao"] = i
    brands = sorted(idx["brands"].items(), key=lambda kv: -kv[1]["nota_ajustada"])
    return {"ranking": rows[:limit], "total_ranqueados": len(rows), "sem_avaliacao": missing,
            "marcas_reclame_aqui": [{"marca": b, **v} for b, v in brands if not brand or b.lower() == brand.lower()],
            "metodo": ("Nota 0-100: 60% especialistas (avaliações recentes pesam mais; o peso de cada publicação é limitado para nenhuma dominar) e 40% "
                       "Reclame Aqui da marca (pós-venda da montadora, não o carro). Poucas avaliações puxam a nota para a média.")}
