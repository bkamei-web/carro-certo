"""Multi-bank financing pre-analysis (Credere or similar), sent as correspondente bancário.

The bank analyses and decides; the provider carries the proposal and brings back each bank's conditions.
Pre-analysis is not approval. Provider chosen by CARROCERTO_CREDIT_PROVIDER; only 'mock' is implemented
(the Credere adapter is written from its API documentation once the contract and bank access exist).
"""
from __future__ import annotations
import hashlib
import os
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from .. import rates
from ..pricing import pmt


@dataclass
class Proposal:
    cpf: str                 # plain only in memory, for the duration of the call
    monthly_income: float
    vehicle_price: float
    down_payment: float
    term_months: int
    brand: str
    uf: str

    @property
    def financed(self):
        return max(0.0, self.vehicle_price - self.down_payment)


@dataclass
class BankResult:
    bank: str
    kind: str                # montadora | varejo
    status: str              # pre_aprovado | condicional | recusado
    rate_month_pct: float | None
    term_months: int | None
    installment: float | None
    down_min: float | None
    valid_until: str | None
    reference: str
    note: str


class ProviderNotConfigured(RuntimeError):
    pass


class MockCreditProvider:
    """Demo only. Deterministic per CPF: a pseudo score drives approvals; rates start from each bank's real
    Banco Central weekly average (rates.py). Decisions here mean nothing about the real person."""
    name = "mock"

    def submit(self, p: Proposal) -> list[BankResult]:
        snap = rates.snapshot()
        banks = [b for b in snap["banks"] if b["kind"] == "varejo"][:4]
        cap = rates.captive_for(p.brand, snap)
        if cap:
            banks = [cap] + banks
        if not banks:  # Banco Central unavailable: fall back to the market average
            banks = [{"label": "Banco parceiro", "kind": "varejo", "month_pct": snap["market_avg"]["month_pct"]}]
        seed = int(hashlib.sha256(p.cpf.encode()).hexdigest(), 16)
        score = 300 + seed % 600
        out = []
        for b in banks:
            rnd = random.Random(seed ^ int(hashlib.sha256(b["label"].encode()).hexdigest(), 16))
            spread = 1.25 - (score - 300) / 600 * 0.4 + rnd.uniform(-0.05, 0.05)
            rate = round(max(0.49, b["month_pct"] * spread), 2)
            parc = pmt(rate / 100, p.term_months, p.financed) if p.financed else 0.0
            ref = f"DEMO-{hashlib.sha256((p.cpf + b['label']).encode()).hexdigest()[:8].upper()}"
            share = parc / p.monthly_income if p.monthly_income else 9
            if score < 420 + rnd.randint(0, 60):
                out.append(BankResult(b["label"], b["kind"], "recusado", None, None, None, None, None, ref, "Perfil fora da política do banco nesta pré-análise."))
            elif share > 0.30:
                need = p.vehicle_price - (0.30 * p.monthly_income) / (pmt(rate / 100, p.term_months, 1.0))
                out.append(BankResult(b["label"], b["kind"], "condicional", rate, p.term_months, round(0.30 * p.monthly_income, 2),
                                      round(max(need, p.down_payment), 2), (date.today() + timedelta(days=7)).isoformat(), ref,
                                      "Aprova com entrada maior: a parcela passaria de 30% da renda."))
            else:
                out.append(BankResult(b["label"], b["kind"], "pre_aprovado", rate, p.term_months, round(parc, 2), round(p.down_payment, 2),
                                      (date.today() + timedelta(days=7)).isoformat(), ref, "Pré-aprovado sujeito a análise final e documentação."))
        return out


def get_provider():
    name = os.environ.get("CARROCERTO_CREDIT_PROVIDER", "mock")
    if name == "mock":
        return MockCreditProvider()
    raise ProviderNotConfigured(f"Fornecedor de pré-análise '{name}' ainda não implementado: requer contrato, credenciais de API "
                                "e o acesso do Carro Certo aos bancos como correspondente.")


def best(results: list[BankResult], opp_rate_month: float | None = None):
    ok = [r for r in results if r.status == "pre_aprovado" and r.rate_month_pct is not None]
    return min(ok, key=lambda r: r.rate_month_pct) if ok else None


def as_dicts(results):
    return [asdict(r) for r in results]
