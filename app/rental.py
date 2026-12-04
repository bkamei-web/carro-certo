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
    if not st["p"].get("app"):
        return None
    d = _data()
    km = float(st["p"].get("kmMes") or 0)
    fuel_m = pricing.annual_costs(car, st)["fuel"] / 12
    own = pricing.own_cost_month(car, st) - fuel_m  # value lost, money tied up, insurance, IPVA, service
    planos = []
    for p in d["planos"]:
        mensal = p["semanal"] * WEEKS_PER_MONTH
        planos.append({**p, "mensal": mensal, "diferenca": own - mensal,
                       "passa_km": bool(p.get("km_mes") and km > p["km_mes"])})
    planos.sort(key=lambda x: x["mensal"])
    best = planos[0]
    return {"carro_mes_sem_combustivel": own, "combustivel_mes": fuel_m, "planos": planos, "mais_barato": best["id"],
            "alugar_compensa": best["mensal"] < own, "aviso": d["aviso"], "atualizado": d["atualizado"]}
