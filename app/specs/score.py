"""Turns an official spec sheet into 0-1 attribute scores and plain-language details for the recommendation.

Each score uses only the items the sheet states; the weights of missing items are left out, and a minimum set must be
known (screen or cluster for tech, airbags for safety), otherwise the catalog estimate is kept.
"""
from __future__ import annotations


def _v(spec, k):
    x = spec.get(k)
    return None if x is None else x["value"]


def _fmt(x, d=2):
    """10.25 -> '10,25', 2.61 -> '2,61', 7.0 -> '7'."""
    if float(x).is_integer():
        return f"{int(x)}"
    return f"{x:.{d}f}".rstrip("0").rstrip(".").replace(".", ",")


def tech(spec):
    """Infotainment and convenience: screen 30%, digital cluster 20%, mirroring 20%, wireless charger, connectivity, 360 camera 10% each."""
    screen, cluster = _v(spec, "screen_in"), _v(spec, "cluster_in")
    if screen is None and cluster is None:
        return None
    parts, names = [], []
    if screen is not None:
        parts.append((.3, 1 if screen >= 12 else .85 if screen >= 10 else .65 if screen >= 8 else .5 if screen >= 7 else .3))
        names.append(f'multimídia de {_fmt(screen)}"')
    if cluster is not None:
        parts.append((.2, 1 if cluster >= 10 else .8 if cluster >= 7 else .6))
        names.append(f'painel digital de {_fmt(cluster)}"')
    wl, wd = _v(spec, "wireless_mirroring"), _v(spec, "wired_mirroring")
    if wl is not None or wd is not None:
        parts.append((.2, 1 if wl else .5 if wd else 0))
        if wl:
            names.append("espelhamento sem fio")
        elif wd:
            names.append("espelhamento com cabo")
    for k, w, label in (("wireless_charger", .1, "carregador por indução"), ("connected", .1, "Wi-Fi/conectividade"), ("cam360", .1, "câmera 360°")):
        x = _v(spec, k)
        if x is not None:
            parts.append((w, 1 if x else 0))
            if x:
                names.append(label)
    tw = sum(w for w, _ in parts)
    return sum(w * s for w, s in parts) / tw, ", ".join(names) + " (ficha oficial)"


def safety(spec):
    """When there is no Latin NCAP result: airbags 45%, automatic emergency braking 25%, lane keeping, blind spot and adaptive cruise 10% each."""
    bags = _v(spec, "airbags")
    if bags is None:
        return None
    parts = [(.45, 1 if bags >= 7 else .85 if bags >= 6 else .5 if bags >= 4 else .2 if bags >= 2 else 0)]
    names = [f"{int(bags)} airbags"]
    for k, w, label in (("aeb", .25, "frenagem automática"), ("lane_keep", .1, "permanência em faixa"),
                        ("blind_spot", .1, "alerta de ponto cego"), ("adaptive_cruise", .1, "piloto adaptativo")):
        x = _v(spec, k)
        if x is not None:
            parts.append((w, 1 if x else 0))
            if x:
                names.append(label)
    tw = sum(w for w, _ in parts)
    return sum(w * s for w, s in parts) / tw, ", ".join(names) + " (ficha oficial; sem teste Latin NCAP)"


def space_extra(spec):
    """(0-1 wheelbase score or None, detail suffix). Wheelbase is the best single proxy for rear legroom."""
    wb, ln = _v(spec, "wheelbase_mm"), _v(spec, "length_mm")
    bits = []
    if wb:
        bits.append(f"entre-eixos de {_fmt(wb / 1000, 2)} m")
    if ln:
        bits.append(f"{_fmt(ln / 1000, 2)} m de comprimento")
    return (min(1, max(0, (wb - 2350) / 650)) if wb else None), (", " + ", ".join(bits) if bits else "")


def performance_extra(spec, hp):
    """(0-1 weight-to-power score or None, detail suffix): 5 kg/cv or less = 1, 16 kg/cv or more = 0."""
    w, acc = _v(spec, "curb_weight_kg"), _v(spec, "accel_0_100_s")
    bits, score = [], None
    if w and hp:
        kgcv = w / hp
        score = min(1, max(0, (16 - kgcv) / 11))
        bits.append(f"{_fmt(kgcv, 1)} kg/cv")
    if acc:
        bits.append(f"0 a 100 km/h em {_fmt(acc)} s")
    return score, (", " + ", ".join(bits) if bits else "")
