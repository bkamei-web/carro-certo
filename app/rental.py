"""Weekly car rental for ride-hailing drivers, compared with owning the chosen car (both without fuel, which the driver pays either way)."""
import json
from functools import lru_cache
from . import pricing
from .config import DATA_DIR

WEEKS_PER_MONTH = 52 / 12

# Round 15, item 6a — what running as Uber Comfort is worth, as a LABELED ESTIMATE, not a fare card:
# Uber does not publish a per-km Comfort rate for Brazil, and nobody publishes what share of the
# calls a driver gets as Comfort. Sources: Uber itself says a Comfort trip costs 1.3x the same
# UberX trip (uber.com, "Introducing Comfort"); independent guides put Comfort at 20-40% more per
# trip (Gridwise, RideWise 2026). The gross base is Uber's own Rio estimate — about R$ 8.220 a
# month for 50 h a week (Serasa, citing Uber) — scaled by the driver's km against the TST study's
# ~4.400 km a month (8 h a day x 22 days at 25 km/h). The Comfort share (1 in 3 trips) is a
# hypothesis, shown as such: the gain is quoted per 10% of Comfort trips too, so the driver can
# scale it to what he actually gets.
COMFORT_PREMIUM_PCT = 25
COMFORT_PREMIUM_RANGE = (20, 30)
COMFORT_SHARE = 1 / 3
COMFORT_RIO_GROSS_MONTH = 8220
COMFORT_REF_KM_MONTH = 4400


def comfort_status(car):
    """Whether this car runs as Uber Comfort: on the list, leaving it on 11/01/2027, or out."""
    from .pricing import UBER_COMFORT_2027_OUT, UBER_COMFORT_IN
    if car["model"] in UBER_COMFORT_2027_OUT or car["model"].split()[0] in UBER_COMFORT_2027_OUT:
        return "sai_2027"
    return "sim" if car["model"] in UBER_COMFORT_IN else "nao"


def comfort_gain(car: dict, st: dict) -> dict | None:
    """The Comfort gain in R$/month for this driver, from the fare premium on his own gross.
    ganho_mes assumes 1 in 3 trips as Comfort; ganho_por_10pct_mes lets him rescale it. Zero
    when the car itself is not Comfort-eligible (the potential is still shown, for the car it
    would take)."""
    if not st["p"].get("app"):
        return None
    km = float(st["p"].get("kmMes") or 0)
    base = round(COMFORT_RIO_GROSS_MONTH * km / COMFORT_REF_KM_MONTH) if km else COMFORT_RIO_GROSS_MONTH
    per10 = round(base * COMFORT_PREMIUM_PCT / 100 * .10)
    ganho = round(base * COMFORT_PREMIUM_PCT / 100 * COMFORT_SHARE)
    lo = round(base * COMFORT_PREMIUM_RANGE[0] / 100 * COMFORT_SHARE)
    hi = round(base * COMFORT_PREMIUM_RANGE[1] / 100 * COMFORT_SHARE)
    status = comfort_status(car)
    km_txt = f"{km:,.0f}".replace(",", ".")
    texto = (f"Cada viagem Comfort paga ~{COMFORT_PREMIUM_PCT}% a mais que a mesma viagem no UberX "
             f"(a Uber diz que a viagem Comfort custa 1,3x a do UberX; guias falam em 20% a 40%). "
             f"Estimativa, com ~{pricing._brl(base)}/mês de faturamento no X "
             f"(Uber, Rio, 50 h/semana: ~R$ 8.220/mês, via Serasa; ajustado pelos {km_txt} km/mês "
             f"que você roda): cada 10% das suas viagens como Comfort vale ~{pricing._brl(per10)}/mês; "
             f"se 1 em cada 3 viagens for Comfort, ~{pricing._brl(ganho)}/mês "
             f"(faixa {pricing._brl(lo)}–{pricing._brl(hi)}). Só parte dos chamados é Comfort, e a categoria "
             f"exige 100 viagens e avaliação mínima de 4,85 — o ganho real depende de quantos chamados "
             f"Comfort você recebe.")
    if status == "sai_2027":
        texto += " Este modelo sai da lista do Comfort em 11/01/2027: depois, roda só como UberX/99Pop."
    return {"carro": f"{car['brand']} {car['model']} {car['version']}", "elegivel": status in ("sim", "sai_2027"),
            "status": status, "premio_pct": COMFORT_PREMIUM_PCT, "premio_faixa_pct": list(COMFORT_PREMIUM_RANGE),
            "fonte_premio": "Uber: a viagem Comfort custa 1,3x a do UberX (uber.com); guias independentes: 20% a 40% a mais por viagem",
            "faturamento_x_mes": base,
            "fonte_faturamento": ("Uber (via Serasa): ~R$ 8.220/mês no Rio, 50 h/semana; ajustado pelos km/mês "
                                 "do motorista contra ~4.400 km/mês do estudo do TST (8 h/dia x 22 dias a 25 km/h)"),
            "parcela_comfort": "1 em cada 3 viagens (hipótese: não há dado publicado sobre a parcela de chamados Comfort)",
            "ganho_mes": ganho if status in ("sim", "sai_2027") else 0,
            "ganho_potencial_mes": ganho,
            "ganho_faixa_mes": [lo, hi], "ganho_por_10pct_mes": per10,
            "estimativa": True, "texto": texto}


@lru_cache(maxsize=1)
def _data():
    return json.loads((DATA_DIR / "app_rental.json").read_text())


def compare(car: dict, st: dict) -> dict | None:
    """Owning against renting a car of the same class, both with what the car burns: the rented car is a flex hatch or
    sedan, so an electric car's energy saving counts. Within 5% the two are a tie."""
    if not st["p"].get("app"):
        return None
    d = _data()
    km = float(st["p"].get("kmMes") or 0)
    s0 = {**st, "_vd_all": True}
    fuel_m = pricing.annual_costs(car, s0)["fuel"] / 12
    own = pricing.own_cost_month(car, s0)  # value lost, money tied up, insurance, IPVA, service by km, energy
    ref = pricing.car_by_id("gm-onix-base") or car
    rent_fuel = pricing.fuel_cost(ref, st["p"], st["c"])["rs_km"] * km
    grupo = "AM" if pricing.market_price(car, st) < 90000 else "B"
    planos = []
    for p in d["planos"]:
        mensal = p["semanal"] * WEEKS_PER_MONTH
        same = p.get("grupo") in (None, grupo)
        planos.append({**p, "mensal": mensal, "total_mes": mensal + rent_fuel, "diferenca": own - (mensal + rent_fuel),
                       "mesma_categoria": same, "passa_km": bool(p.get("km_mes") and km > p["km_mes"])})
    planos.sort(key=lambda x: (not x["mesma_categoria"], x["mensal"]))
    best = next((x for x in planos if x["mesma_categoria"]), planos[0])
    gap = own - best["total_mes"]
    veredito = "empate" if abs(gap) < .05 * own else ("alugar" if gap > 0 else "comprar")
    return {"carro_mes": own, "carro_mes_sem_combustivel": own - fuel_m, "combustivel_mes": fuel_m, "combustivel_alugado_mes": rent_fuel,
            "grupo": grupo, "planos": planos, "mais_barato": best["id"], "veredito": veredito, "diferenca_mes": gap,
            "alugar_compensa": veredito == "alugar", "aviso": d["aviso"], "atualizado": d["atualizado"],
            "comfort": comfort_gain(car, st),
            "checklist": ["Seguro com cobertura para uso em aplicativo (o comum costuma excluir)", "CNH com EAR (exerce atividade remunerada)",
                          "Confira se o modelo e o ano são aceitos nas categorias que você quer (Uber, 99)",
                          "Revisões por quilometragem: com muita rodagem a garantia exige revisões mais frequentes"]}
