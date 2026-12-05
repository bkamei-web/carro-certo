"""What it costs to charge an electric or plug-in hybrid car, by source of energy: the grid at home, public chargers,
rooftop solar, rooftop solar with a home battery, and solar by subscription (shared generation).

Reference values (all can be overridden in data/energy_params.json):
- Solar price: Greener, 1st half of 2026, final price with installation: R$ 3,62/Wp (2 kWp), R$ 2,91/Wp (4 kWp),
  R$ 2,43/Wp (8 kWp). The car's share is priced at the 4 kWp level, as an addition to a home system.
- Yield: about 120 kWh per kWp per month (2 kWp covers ~250 kWh/month in the market tables).
- Fio B (Lei 14.300, systems connected from 2023): share of energy injected into the grid that is no longer
  compensated: 60% in 2026, 75% in 2027, 90% in 2028; from 2029 ANEEL decides, so 100% is assumed (conservative).
  Fio B weight in the residential tariff: ~30% (Cemig 31%, RGE 29%; it varies by distributor).
- Home battery: R$ 1.100 to R$ 1.900 per kWh in the market in 2026; R$ 1.500 used, 10-year life, 90% round trip.
- Solar subscription: average discount of 10% to 15% on the bill (Absolar); 12% used.
Investments are turned into a monthly cost at the after-tax CDI (the money could have stayed invested), so every
option is compared in R$ per month."""
from __future__ import annotations
import json
from datetime import date
from .config import DATA_DIR
from . import pricing

DEFAULTS = {"solar_rs_wp": 2.91, "kwh_per_kwp_month": 120, "solar_life_years": 25, "fio_b_share": .30,
            "fio_b_not_compensated": {"2026": .60, "2027": .75, "2028": .90}, "fio_b_after": 1.0,
            "battery_rs_kwh": 1500, "battery_life_years": 10, "battery_round_trip": .90,
            "subscription_discount": .12, "charging_losses": .10, "daytime_charging": .10}


def params() -> dict:
    p = dict(DEFAULTS)
    f = DATA_DIR / "energy_params.json"
    if f.exists():
        p.update(json.loads(f.read_text(encoding="utf-8")))
    return p


def partners() -> dict:
    f = DATA_DIR / "energy_partners.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}


def _n(x, d=2):
    return f"{x:.{d}f}".replace(".", ",")


def kwh_month(car: dict, p: dict, losses: float) -> float:
    """Energy drawn from the plug per month (with charging losses). PHEV: only the share driven on electricity."""
    if car["fuel"] == "ev":
        km = p["kmMes"]
    elif car["fuel"] == "phev":
        share = min(.85, car["ev_range_km"] * 22 * .8 / max(1, p["kmMes"])) if p["recarga"] else .1
        km = p["kmMes"] * share
    else:
        return 0.0
    return km * car["kwh_100km"] / 100 * (1 + losses)


def _fio_b_avg(P: dict, years: int, start: int) -> float:
    vals = [P["fio_b_not_compensated"].get(str(start + i), P["fio_b_after"]) for i in range(years)]
    return sum(vals) / len(vals)


def charging_options(car: dict, st: dict, today: date | None = None) -> dict | None:
    if car["fuel"] not in ("ev", "phev"):
        return None
    P, prices, prof = params(), st["c"], st["p"]
    years = int(st["c"]["anos"])
    r = pricing.opp_rate(st)
    kwh = kwh_month(car, prof, P["charging_losses"])
    tariff = prices["kwh"]
    monthly_cost = lambda capex, life: pricing.pmt(r, 12 * life, capex) if capex else 0.0  # noqa: E731
    grid = kwh * tariff
    out = [{"id": "rede", "nome": "Tomada de casa, conta de luz", "mensal": grid, "investimento": 0, "casa": True,
            "nota": f"{kwh:.0f} kWh por mês a R$ {_n(tariff)} o kWh."},
           {"id": "publica", "nome": "Recarga pública", "mensal": kwh * prices["kwh_pub"], "investimento": 0, "casa": False,
            "nota": f"Média de R$ {_n(prices['kwh_pub'])} o kWh nos carregadores pagos."}]
    kwp = kwh / P["kwh_per_kwp_month"]
    solar_capex = kwp * 1000 * P["solar_rs_wp"]
    fio_b = _fio_b_avg(P, years, (today or date.today()).year)
    injected = 1 - P["daytime_charging"]
    fio_b_cost = kwh * injected * tariff * P["fio_b_share"] * fio_b
    solar = monthly_cost(solar_capex, P["solar_life_years"]) + fio_b_cost
    out.append({"id": "solar", "nome": "Painéis solares no telhado", "mensal": solar, "investimento": solar_capex, "casa": True,
                "_operacional": fio_b_cost,
                "nota": (f"{_n(kwp, 1)} kWp a mais no telhado. O carro carrega à noite, então a energia do dia vai para a rede e volta "
                         f"como crédito, pagando em média {fio_b:.0%} do Fio B nos próximos {years} anos (Lei 14.300).")})
    batt_kwh = kwh / 30 / P["battery_round_trip"]
    batt_capex = batt_kwh * P["battery_rs_kwh"]
    kwp_b = kwh / P["battery_round_trip"] / P["kwh_per_kwp_month"]
    solar_b_capex = kwp_b * 1000 * P["solar_rs_wp"]
    sb = monthly_cost(solar_b_capex, P["solar_life_years"]) + monthly_cost(batt_capex, P["battery_life_years"])
    out.append({"id": "solar_bateria", "nome": "Solar + bateria em casa", "mensal": sb, "investimento": solar_b_capex + batt_capex, "casa": True,
                "_operacional": 0.0,
                "nota": (f"Bateria de {batt_kwh:.0f} kWh guarda o sol do dia para a recarga da noite: não paga Fio B e segura a casa "
                         f"na falta de luz. A bateria dura cerca de {P['battery_life_years']} anos.")})
    out.append({"id": "assinatura_solar", "nome": "Energia solar por assinatura", "mensal": grid * (1 - P["subscription_discount"]),
                "investimento": 0, "casa": True,  # the credits discount the home electricity bill, so it needs charging at home
                "nota": f"Créditos de uma usina solar descontados na conta de luz de casa (média de {P['subscription_discount']:.0%} de desconto). Serve para apartamento com tomada na vaga; não abate a recarga em carregador público."})
    pt = partners()
    for o in out:
        o["economia_vs_rede"] = grid - o["mensal"]
        saving = grid - o.pop("_operacional", o["mensal"])  # what stops leaving the pocket each month, before the investment
        o["payback_anos"] = o["investimento"] / (12 * saving) if o["investimento"] and saving > 0 else None
        o["disponivel"] = prof["recarga"] or not o["casa"]
        o["parceiros"] = pt.get(o["id"], [])
    best = min((o for o in out if o["disponivel"]), key=lambda o: o["mensal"])
    return {"kwh_mes": kwh, "anos": years, "opcoes": out, "melhor": best["id"],
            "aviso": None if prof["recarga"] else "Você disse que não tem onde carregar em casa: as opções de telhado ficam de fora da escolha.",
            "premissas": ("Painéis a R$ 2,91/Wp instalados (Greener, 1º semestre de 2026), 120 kWh por kWp ao mês, Fio B de ~30% da tarifa, "
                          "bateria a R$ 1.500/kWh, investimento comparado ao CDI líquido. Valores variam por cidade e distribuidora: "
                          "peça o projeto de um instalador.")}
