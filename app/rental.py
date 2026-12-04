"""Weekly car rental for ride-hailing drivers, compared with owning the chosen car (both without fuel, which the driver pays either way)."""
import json
from functools import lru_cache
from . import pricing
from .config import DATA_DIR

WEEKS_PER_MONTH = 52 / 12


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
            "checklist": ["Seguro com cobertura para uso em aplicativo (o comum costuma excluir)", "CNH com EAR (exerce atividade remunerada)",
                          "Confira se o modelo e o ano são aceitos nas categorias que você quer (Uber, 99)",
                          "Revisões por quilometragem: com muita rodagem a garantia exige revisões mais frequentes"]}
