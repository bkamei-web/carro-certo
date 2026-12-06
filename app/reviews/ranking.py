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

2. Owners (Reclame Aqui and Consumidor.gov.br): each source's 0-10 brand score for its most recent period (RA's own
   formula; for Consumidor.gov.br an index built the same way, see importers.cgov_score). Each is shrunk toward that
   source's average over brands with k = 50 evaluated complaints, then the sources are averaged weighted by evaluations. Periods ending more than 12 months ago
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
# Consumidor.gov.br was dropped (03/12/2026): complaints are loosely structured and not current enough to rank brands.
# Its importer still exists; add "consumidor_gov" here to bring it back.
CONSUMER_SOURCES_IN_SCORE = {"reclame_aqui"}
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
    # a comparison ranks cars, it does not grade them: 1st of n is a good result, not a perfect one
    return 8.5 - 2.5 * (r["position"] - 1) / max(1, r["n_compared"] - 1)


def _fmt(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def _pt(fuel):
    return {"hev": "hev", "phev": "phev", "ev": "ev"}.get(fuel, "comb")


def _review_targets(r, by_id):
    """Catalog ids a review counts for: the versions it tested (full weight) and the other versions of the same model with
    the same kind of powertrain (lower weight). A test of the combustion version never grades the plug-in, and vice versa."""
    exact = set(r["model_ids"]) if r["version_match"] else set()
    ids, _ = store.match_catalog(r["brand"], r["model"])
    ids = [i for i in ids if i in by_id]
    if exact:
        kinds = {_pt(by_id[i]["fuel"]) for i in exact if i in by_id}
    else:
        v = (r.get("version") or "").lower()
        kinds = ({"phev"} if any(k in v for k in ("phev", "dm-i", "plug", "em-i")) else
                 {"hev"} if any(k in v for k in ("hybrid", "híbrido", "hibrido", "hev", "e:hev")) else
                 {"ev"} if any(k in v for k in ("elétrico", "eletrico", " ev", "bev")) else
                 {_pt(by_id[i]["fuel"]) for i in ids} if len({_pt(by_id[i]["fuel"]) for i in ids}) == 1 else {"comb"})
    return [(i, i in exact) for i in ids if _pt(by_id[i]["fuel"]) in kinds]


def build(today: date | None = None):
    """Index of reputation per catalog id, plus the brand table. Computed fresh from approved rows (cheap)."""
    from .. import pricing
    today = today or date.today()
    cons_rows, exp_rows = store.approved()
    cat = pricing.catalog()

    # ---- owners, per brand: latest fresh period of each source (Reclame Aqui, Consumidor.gov.br), then combined
    latest = {}
    for r in sorted(cons_rows, key=lambda r: r["period_end"]):
        if r["source"] not in CONSUMER_SOURCES_IN_SCORE:
            continue
        if _months(r["period_end"], today) <= RA_MAX_AGE_M and (r["evaluated"] is None or r["evaluated"] >= RA_MIN_EVAL):
            latest[(r["source"], r["brand"])] = r
    src_mean = {}
    for (src, _), r in latest.items():
        src_mean.setdefault(src, []).append(r["ra_score"])
    src_mean = {k: mean(v) for k, v in src_mean.items()}  # each source is shrunk toward its own average: scales differ
    consumer = {}
    for (src, b), r in latest.items():
        n = r["evaluated"] or RA_K * 2  # press reports omit the count; brand pages always rest on hundreds of complaints
        adj = (n * r["ra_score"] + RA_K * src_mean[src]) / (n + RA_K)
        per_k = (r["complaints"] * 2 / r["units_sold_12m"] * 1000) if r["complaints"] and r["units_sold_12m"] else None
        c = consumer.setdefault(b, {"fontes": []})
        c["fontes"].append({"fonte": store.SOURCES[src]["name"], "empresa": r["company"], "nota": round(r["ra_score"], 1),
                            "nota_ajustada": round(adj, 2), "reputacao": ra_label(r["ra_score"]), "respondidas_pct": r["answered_pct"],
                            "resolvidas_pct": r["solved_pct"], "voltariam_pct": r["would_return_pct"], "nota_consumidor_0_10": r["consumer_score"],
                            "reclamacoes": r["complaints"], "avaliadas": r["evaluated"], "tempo_resposta": r["avg_response"],
                            "reclamacoes_por_mil_vendidos_ano": round(per_k, 1) if per_k else None,
                            "periodo": [r["period_start"], r["period_end"]], "link": r["source_url"], "sintetico": bool(r["synthetic"]), "_n": n})
    for b, c in consumer.items():
        n = sum(f["_n"] for f in c["fontes"]) or 1
        w = [max(f["_n"], 1) for f in c["fontes"]]
        c["nota"] = round(sum(wi * f["nota"] for wi, f in zip(w, c["fontes"])) / sum(w), 1)
        c["nota_ajustada"] = round(sum(wi * f["nota_ajustada"] for wi, f in zip(w, c["fontes"])) / sum(w), 2)
        c["reputacao"] = ra_label(c["nota"])
        c["confianca"] = min(1.0, n / 200)
        c["fonte"] = " + ".join(f["fonte"] for f in c["fontes"])
        for f in c["fontes"]:
            f.pop("_n")

    # ---- experts, per catalog id
    by_id0 = {c["id"]: c for c in cat}
    per_car = {}
    for r in exp_rows:
        age = _months(r["published_on"], today)
        if age > MAX_AGE_M:
            continue
        w = 0.5 ** (age / HALF_LIFE_M) * TYPE_W.get(r["review_type"], 1.0)
        for cid, vm in _review_targets(r, by_id0):
            per_car.setdefault(cid, []).append((w * (1.0 if vm else MODEL_LEVEL_W),
                                                expert_score_0_10(r), {**r, "version_match": vm}))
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
    """One plain-language line for the score card, e.g. 'Quatro Rodas: 1º de 7 no comparativo (2025); Reclame Aqui da marca 7,9 (Bom)'."""
    parts = []
    if rep["especialistas"]:
        e = rep["especialistas"]
        it = e["itens"][0] if e.get("itens") else None
        if it:
            kind = "no comparativo" if "º de" in it["nota_original"] else "no teste"
            parts.append(f"{it['fonte']}: {it['nota_original']} {kind} ({it['data'][:4]}"
                         + ("" if it["sobre"] == "esta versão" else f", {it['sobre']}") + ")"
                         + (f" e mais {e['avaliacoes'] - 1} {'teste' if e['avaliacoes'] == 2 else 'testes'}" if e["avaliacoes"] > 1 else ""))
    if rep["consumidores"]:
        cr = rep["consumidores"]
        parts.append(f"{cr['fonte']} da marca {_fmt(cr['nota'])} ({cr['reputacao']})")
    if not rep["especialistas"]:
        parts.append("sem teste de imprensa deste modelo: vale só a reputação da marca")
    return "; ".join(parts) + f"; confiança {rep['confianca']}"


def ranking(body=None, brand=None, max_price=None, origin=None, ids=None, limit=20, today=None):
    """Catalog versions ranked by reputation. Versions without any review are counted, not ranked."""
    from .. import pricing
    from . import importers, youtube
    idx = build(today)
    ncap, recalls = importers.safety_for_all(), importers.recalls_index(today=today)
    rows, missing = [], 0
    for c in pricing.catalog():
        if body and c["body"] != body or brand and c["brand"].lower() != brand.lower() or max_price and c["price"] > max_price \
                or origin and c["brand_origin"] != origin or ids and c["id"] not in ids:
            continue
        rep = idx["cars"].get(c["id"])
        if not rep:
            missing += 1
            continue
        sr, rc = ncap.get(c["id"]), recalls.get(c["id"], [])
        rows.append({"car_id": c["id"], "carro": f"{c['brand']} {c['model']} {c['version']}", "tipo": pricing.BODY[c["body"]],
                     "preco_tabela": c["price"], **rep, "resumo": describe(rep),
                     "seguranca_latin_ncap": {"nota_0_100": sr["score"], "adultos_pct": sr["adult_pct"], "criancas_pct": sr["child_pct"],
                                              "pedestres_ciclistas_pct": sr["vru_pct"], "assistencias_pct": sr["assist_pct"],
                                              "observacao": sr["note"] or None, "link": sr["source_url"]} if sr else None,
                     "recalls_3_anos": [{"inicio": r["started_on"], "defeito": r["defect"], "risco": r["risk"], "unidades": r["units"],
                                         "link": r["source_url"]} for r in rc],
                     "videos_youtube": youtube.videos_for(c, 3)})
    conf_rank = {"alta": 2, "média": 1, "baixa": 0}
    rows.sort(key=lambda r: (-r["reputacao"], -conf_rank[r["confianca"]], r["preco_tabela"]))
    for i, r in enumerate(rows, 1):
        r["posicao"] = i
    brands = sorted(idx["brands"].items(), key=lambda kv: -kv[1]["nota_ajustada"])
    return {"ranking": rows[:limit], "total_ranqueados": len(rows), "sem_avaliacao": missing,
            "marcas_reclame_aqui": [{"marca": b, **v} for b, v in brands if not brand or b.lower() == brand.lower()],
            "metodo": ("Nota 0-100: 60% especialistas (avaliações recentes pesam mais; o peso de cada publicação é limitado para nenhuma dominar) e 40% "
                       "Reclame Aqui da marca (pós-venda da montadora, não o carro). Poucas avaliações puxam a nota para a média.")}
