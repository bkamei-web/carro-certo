"""Vehicle history by plate (Serasa Extrato Veicular, Assertiva, Connect, Adaptti and similar distributors).

One interface, provider chosen by CARROCERTO_VEHICLE_PROVIDER. Only the 'mock' provider is implemented:
real adapters are written against the provider's contract documentation once the contract is signed
(endpoints and fields differ by vendor; none are guessed here).
"""
from __future__ import annotations
import hashlib
import json
import os
import random
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from .. import db
from .privacy import digest, mask_plate, normalize_plate

CACHE_DAYS = 30


@dataclass
class VehicleReport:
    plate_masked: str
    provider: str
    brand: str
    model: str
    version: str | None
    model_year: int
    manufacture_year: int | None
    fuel: str | None
    color: str | None
    uf: str | None
    theft_active: bool                      # roubo ou furto sem baixa
    auction: list[dict] = field(default_factory=list)   # [{"date":..., "grade": "A/B/C/D", "source": ...}]
    accident: str = "nenhum"                # nenhum | pequena | media | grande (monta)
    lien: bool = False                      # gravame / alienação fiduciária ativa
    lien_agent: str | None = None
    debts: dict = field(default_factory=dict)  # {"ipva": R$, "licenciamento": R$, "multas": R$}
    recalls_open: list[str] = field(default_factory=list)
    owners: int | None = None
    consulted_at: str = ""
    demo: bool = False

    @property
    def debts_total(self) -> float:
        return float(sum(self.debts.values()))

    def history_code(self) -> str:
        """Maps to the valuation engine's history adjustment."""
        if self.auction:
            return "leilao"
        if self.accident in ("media", "grande"):
            return "sinistro"
        return "nenhum"


class ProviderNotConfigured(RuntimeError):
    pass


class MockVehicleProvider:
    """Deterministic demo data. Fixture plates for demos and tests; any other valid plate gets plausible random data."""
    name = "mock"
    FIXTURES = {
        "CRT2C26": dict(family="hy-hb20", year=2020, auction=[], accident="nenhum", lien=False, debts={}, owners=1),
        "LEI1L00": dict(family="gm-onix", year=2019, auction=[{"date": "2023-05-10", "grade": "B", "source": "leilão de seguradora"}],
                        accident="media", lien=False, debts={"licenciamento": 180.0}, owners=3),
        "ROU8B00": dict(family="vw-gol", year=2018, theft=True, auction=[], accident="nenhum", lien=False, debts={}, owners=2),
        "GRV5A00": dict(family="tyt-corolla", year=2021, auction=[], accident="pequena", lien=True, lien_agent="Banco Toyota",
                        debts={"ipva": 3150.0, "multas": 390.0}, owners=1),
    }

    def lookup(self, plate: str) -> VehicleReport:
        with db.session() as con:
            fams = {r["family_id"]: dict(r) for r in con.execute("SELECT * FROM used_families")}
        fx = self.FIXTURES.get(plate)
        if fx is None:
            rnd = random.Random(int(hashlib.sha256(plate.encode()).hexdigest(), 16))
            fid = rnd.choice(sorted(fams))
            f = fams[fid]
            fx = dict(family=fid, year=rnd.randint(max(f["first_year"], 2012), f["last_year"]), theft=rnd.random() < 0.01,
                      auction=[{"date": "2022-08-01", "grade": "C", "source": "leilão"}] if rnd.random() < 0.05 else [],
                      accident=rnd.choices(["nenhum", "pequena", "media", "grande"], [85, 8, 5, 2])[0], lien=rnd.random() < 0.25,
                      debts={"ipva": round(rnd.uniform(800, 3000), 2)} if rnd.random() < 0.15 else {}, owners=rnd.randint(1, 4))
        f = fams[fx["family"]]
        return VehicleReport(plate_masked=mask_plate(plate), provider=self.name, brand=f["brand"], model=f["model"], version=None,
                             model_year=fx["year"], manufacture_year=fx["year"] - 1, fuel="flex", color=None, uf=None,
                             theft_active=fx.get("theft", False), auction=fx["auction"], accident=fx["accident"], lien=fx["lien"],
                             lien_agent=fx.get("lien_agent"), debts=fx["debts"], owners=fx["owners"],
                             consulted_at=datetime.now().isoformat(timespec="seconds"), demo=True)


def get_provider():
    name = os.environ.get("CARROCERTO_VEHICLE_PROVIDER", "mock")
    if name == "mock":
        return MockVehicleProvider()
    raise ProviderNotConfigured(f"Fornecedor de histórico veicular '{name}' ainda não implementado: "
                                "escrever o adaptador a partir da documentação do contrato.")


SQL = "CREATE TABLE IF NOT EXISTS vehicle_reports (plate_hash TEXT PRIMARY KEY, provider TEXT, report TEXT, consulted_at TEXT)"


def lookup(plate_raw: str, provider=None, use_cache=True) -> VehicleReport:
    plate = normalize_plate(plate_raw)
    if not plate:
        raise ValueError("Placa inválida. Use o formato ABC1D23 (Mercosul) ou ABC1234.")
    provider = provider or get_provider()
    key = digest(plate)
    with db.session() as con:
        con.execute(SQL)
        row = con.execute("SELECT * FROM vehicle_reports WHERE plate_hash=? AND provider=?", (key, provider.name)).fetchone()
    if use_cache and row and datetime.now() - datetime.fromisoformat(row["consulted_at"]) < timedelta(days=CACHE_DAYS):
        return VehicleReport(**json.loads(row["report"]))
    rep = provider.lookup(plate)
    with db.session() as con:
        con.execute("INSERT INTO vehicle_reports VALUES (?,?,?,?) ON CONFLICT(plate_hash) DO UPDATE SET provider=excluded.provider, "
                    "report=excluded.report, consulted_at=excluded.consulted_at", (key, provider.name, json.dumps(asdict(rep), ensure_ascii=False), rep.consulted_at))
    return rep


def resolve_family(rep: VehicleReport) -> str | None:
    from ..valuation.ingest import FamilyResolver
    with db.session() as con:
        return FamilyResolver(con).resolve(rep.brand, rep.model)
