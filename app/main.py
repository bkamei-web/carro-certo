"""Carro Certo API."""
from __future__ import annotations
import functools
import json
import copy
import math
import os
import threading
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal
from fastapi import FastAPI, HTTPException, Header, Query, Request, Response, UploadFile, Form
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from urllib.parse import quote
from pydantic import BaseModel, Field, field_validator
from . import db, pricing, rates, rental, insights
from .config import ROOT, AS_OF, IPVA, ADMIN_TOKEN, DEFAULT_PRICES, REF_YEAR, CONDITION_ADJ, DATA_DIR
from .valuation import engine, ingest
from . import buy, energy, orders, subscribe


DEFAULT_STATE = {
    "p": {"comprador": "pf", "regime": "simples", "vd": 0, "cidade": "", "uf": "SP", "reg": "capital", "uso": "misto", "kmMes": 1200, "pessoas": 4, "sete_lugares": False, "pcd": False, "corp": ["suv", "hatch"], "cambio": "auto",
          "comb": "indif", "recarga": False, "pr": {"economia": 4, "seguranca": 4, "espaco": 3, "tecnologia": 2, "desempenho": 1, "revenda": 3,
                                                       "avaliacoes": 3},
          "orc": 150000, "parcMax": 3000, "renda": 15000, "cash": 30000, "idade": 38, "garagem": True, "app": False, "bonus": None,
          "bom_motorista_anos": None, "nfg_notas": None, "preferencia": None},
    "car": None,
    # Round 22: the car whose plan the buyer is LOOKING at, without having
    # chosen it. "Ver o X" sends planoCar; only the top-level "car" (a
    # deliberate "Escolher" tap) feeds _anchor's "Você escolheu este carro.".
    "planoCar": None,
    "u": {"tem": True, "family_id": "hy-hb20", "ano": 2020, "km": 65000, "estado": "bom", "dono": False, "rev": False,
          "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None},
    # None = use live data (Banco Central averages, active automaker campaign or captive bank rate); see rates.py
    "f": {"desc": None, "descVista": 0, "taxa": None, "prazo": 48, "promo": None, "promoPrazo": None, "promoEnt": None,
          "cdi": None, "tarifas": 1200, "escolha": None},
    "c": {**DEFAULT_PRICES, "emplac": 950, "anos": 4, "ipva": None, "seg": 0, "assinatura": 0},
    "q": None,
}


def _merge(base, over):
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(base.get(k), dict):
            _merge(base[k], v)
        else:
            base[k] = v
    return base


def startup():
    n = db.init_db()
    # Dev/test bootstrap only. In production CARROCERTO_SYNTHETIC=0 (Railway variable) and the
    # database starts empty until the first daily collection (scripts/collect_listings.py, run
    # by the separate Railway Cron) fills it with real Webmotors ads; the valuation then
    # reports "sem dados suficientes" instead of inventing a number.
    if n == 0 and os.environ.get("CARROCERTO_SYNTHETIC", "1") == "1":  # dev bootstrap; production loads real feeds via /api/admin/ingest
        from .valuation import synthetic
        synthetic.generate()
    pricing.catalog.cache_clear()
    threading.Thread(target=lambda: engine.channel_ratios("hy-hb20"), daemon=True).start()  # warm caches
    threading.Thread(target=rates.snapshot, daemon=True).start()  # refresh Banco Central rates if stale
    from .offers import run as offers_run
    offers_run.start_scheduler()  # weekly crawl of automaker/bank sites when CARROCERTO_OFFER_CRAWL=weekly
    from .reviews import youtube
    youtube.start_scheduler()
    orders.ensure_schema()
    _seed_reference()
    orders.start_scheduler()  # moves unanswered orders to the next dealer when the deadline passes  # weekly review-video refresh when YOUTUBE_API_KEY is set


OLD_FUEL_DEFAULTS = {"gas": 6.25, "eta": 4.19, "die": 6.05}  # saved sessions from before the ANP prices


def _seed_reference():
    """Data researched with sources that ships with the code: Latin NCAP results (official PDF) when none were imported yet,
    and published subscription prices while they are less than 60 days old."""
    import csv
    from datetime import timedelta
    from .reviews import importers
    try:
        importers.init()
        with db.session() as con:
            has = con.execute("SELECT COUNT(*) FROM safety_ratings WHERE source='latin_ncap'").fetchone()[0]
        if not has and (ROOT / "data" / "latin_ncap.csv").exists():
            rows = []
            for r in csv.DictReader(open(ROOT / "data" / "latin_ncap.csv", encoding="utf-8")):
                try:
                    rows.append({"name": r["modelo"].replace("*", "").strip(), "airbags": int(r.get("airbags") or 0),
                                 "adult_pct": float(r["adulto_pct"]), "child_pct": float(r["crianca_pct"]),
                                 "vru_pct": float(r["usuarios_vulneraveis_pct"]), "assist_pct": float(r["assistencia_seguranca_pct"]),
                                 "stars": int(r["estrelas"]) if (r.get("estrelas") or "").isdigit() else None,
                                 "note": (("patrocinado pela montadora " if r.get("teste_voluntario") == "1" else "") + (r.get("nota") or "")).strip()})
                except (ValueError, KeyError):
                    continue
            importers.import_latin_ncap(rows)
        from .reviews import store as rstore
        for kind, fn in (("consumer", "reviews_consumer.csv"), ("expert", "reviews_expert.csv")):
            f = ROOT / "data" / fn
            if f.exists():
                rstore.seed_curated(kind, f.read_text(encoding="utf-8"))
        sp = ROOT / "data" / "subscription_prices.csv"
        if sp.exists():
            rows = [r for r in csv.DictReader(open(sp, encoding="utf-8"))
                    if r.get("data") and date.fromisoformat(r["data"]) >= date.today() - timedelta(days=60)]
            if rows:
                subscribe.import_quotes(rows)
        pricing.catalog.cache_clear()
    except Exception as e:  # reference data must never stop the app from starting
        import logging
        logging.getLogger(__name__).warning("seed reference data: %s", e)


@asynccontextmanager
async def lifespan(_app):
    startup()
    yield


app = FastAPI(title="Carro Certo API", version="0.2.0", lifespan=lifespan,
              description="Compra de carro 0 km no Brasil: recomendação, avaliação de usado por mercado, crédito, seguro e custo total.")


# ---------------- reference data ----------------
from .whatsapp import router as whatsapp_router  # noqa: E402
app.include_router(whatsapp_router)


@app.get("/api/health")
def health():
    with db.session() as con:
        n_l = con.execute("SELECT COUNT(*), AVG(synthetic) FROM listings").fetchone()
        n_t = con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    return {"ok": True, "as_of": AS_OF, "catalog_versions": len(pricing.catalog()), "listings": n_l[0], "transactions": n_t,
            "synthetic_share": round(n_l[1] or 0, 2)}


# Catalog brand -> make as CarImagesAPI knows it. Caoa Chery is sold in Brazil
# under the Caoa Chery name, but the provider only knows the make "Chery":
# make=Caoa Chery returns its covered-car placeholder for every model.
CAR_IMAGE_BRAND_ALIASES = {"caoa chery": "Chery"}


@functools.lru_cache(maxsize=1)
def _car_image_overrides():
    """Per-model photo overrides for the renders CarImagesAPI gets wrong (data/car_image_overrides.csv):
    a Wikimedia Commons photo, checked before the API call. brand/model match is case-insensitive."""
    import csv
    out = {}
    p = ROOT / "data" / "car_image_overrides.csv"
    if p.exists():
        for r in csv.DictReader(open(p, encoding="utf-8")):
            if (r.get("image_url") or "").strip():
                out[(r["brand"].strip().lower(), r["model"].strip().lower())] = r["image_url"].strip()
    return out


@functools.lru_cache(maxsize=1)
def _municipios() -> dict:
    """Official IBGE municipality list, bundled in data/municipios.json (fetched once with
    scripts/fetch_municipios.py; the app never calls IBGE at runtime)."""
    p = ROOT / "data" / "municipios.json"
    if not p.exists():
        return {}
    return json.loads(p.read_text(encoding="utf-8"))["ufs"]


def _city_in_uf(cidade: str, uf: str) -> bool:
    """Accent/case-insensitive membership of a city in the IBGE list of a UF
    ("São paulo" matches "São Paulo"; "São paul" does not)."""
    from . import extras
    names = _municipios().get((uf or "").upper())
    if not names:
        return False
    return extras._plain(cidade) in {extras._plain(n) for n in names}


@app.get("/api/municipios")
def municipios(uf: str = Query("", pattern="^([A-Za-z]{2})?$")):
    """Municipalities of one UF, from the bundled IBGE list (data/municipios.json)."""
    names = _municipios().get(uf.upper())
    if not names:
        raise HTTPException(404, f"UF desconhecida: {uf}")
    return {"uf": uf.upper(), "municipios": names}


# ---------------- round 32, Fase A: funnel events ----------------
def _contar_evento(evento, dimensao=""):
    """Count-only funnel hook for the two events that are server facts
    (pedido_enviado, alerta_criado). Never raises and never changes the
    caller's behavior or payload: a counting failure must not break an
    order or an alert subscription."""
    try:
        from . import eventos
        with db.session() as con:
            eventos.registrar(con, evento, dimensao)
    except Exception:
        pass


@app.post("/api/eventos")
async def registrar_evento(request: Request):
    """Funnel beacon (audit Seção 4.1): accepts ONLY {evento, dimensao}
    from the closed list in app/eventos.py and aggregates by day on the
    server. Anything else — unknown event, wrong dimension, malformed
    body — is silently discarded: the response is always 204 and leaks
    nothing about what was or was not accepted."""
    try:
        body = await request.json()
    except Exception:
        body = None
    if isinstance(body, dict):
        from . import eventos
        with db.session() as con:
            eventos.registrar(con, body.get("evento"), body.get("dimensao"))
    return Response(status_code=204)


@app.get("/api/catalogo")
def catalogo():
    """The catalog versions for the profile's declared-preference picker
    (round 19, item 4): the wizard's "Tem algum modelo em mente?" select is
    fed from here, so the preference the buyer declares is always a real
    catalog version id (p.preferencia)."""
    return [{"id": c["id"], "brand": c["brand"], "model": c["model"], "version": c["version"]}
            for c in pricing.catalog()]


@app.get("/api/car-image")
def car_image(brand: str, model: str):
    """Photo of one catalog model: a Wikimedia Commons override when the CarImagesAPI render is wrong
    (Haval H6/H9, Citroën C3, GWM Ora 5, Geely EX2, BYD Dolphin Mini — see data/car_image_overrides.csv),
    else via CarImagesAPI (studio render), with the catalog brand mapped to the make the provider
    knows (Caoa Chery -> Chery — the provider returns a placeholder for the Caoa Chery make).
    The key lives only in the environment (Railway variable CARIMAGES_API_KEY) and
    is never written to a file. The browser is 302-redirected to the image URL (front34 angle, 800 px
    for the API renders); the frontend hides the <img> on error, so a missing render never breaks the card.
    Overrides do not need the API key, so the fixed photos work even when it is unset.
    """
    override = _car_image_overrides().get((brand.strip().lower(), model.strip().lower()))
    if override:
        return RedirectResponse(override, status_code=302)
    key = os.environ.get("CARIMAGES_API_KEY", "").strip()
    if not key:
        raise HTTPException(503, "Imagens de carros não configuradas (CARIMAGES_API_KEY)")
    api_brand = CAR_IMAGE_BRAND_ALIASES.get(brand.strip().lower(), brand)
    url = ("https://carimagesapi.com/image?make=" + quote(api_brand)
           + "&model=" + quote(model)
           + f"&year={REF_YEAR}&view=front34&width=800&key=" + quote(key))
    return RedirectResponse(url, status_code=302)


@app.get("/api/catalog")
def catalog(body: str | None = None, fuel: str | None = None, brand: str | None = None, max_price: float | None = None,
            origin: str | None = None, q: str | None = None):
    out = []
    for c in pricing.catalog():
        if body and c["body"] != body or fuel and c["fuel"] != fuel or brand and c["brand"].lower() != brand.lower() \
                or max_price and c["price"] > max_price or origin and c["brand_origin"] != origin:
            continue
        if q and q.lower() not in f"{c['brand']} {c['model']} {c['version']}".lower():
            continue
        out.append(c)
    return {"as_of": AS_OF, "count": len(out), "items": out}


@app.get("/api/used/families")
def used_families():
    with db.session() as con:
        rows = con.execute("""SELECT f.family_id, f.brand, f.model, f.body, f.first_year, f.last_year, COUNT(l.id) n_listings
                              FROM used_families f LEFT JOIN listings l USING(family_id)
                              GROUP BY f.family_id ORDER BY f.brand, f.model""").fetchall()
    return [dict(r) for r in rows]


_VERSION_LEVELS = ("entrada", "intermediaria", "topo")


def _version_level(informed):
    """The buyer's version text -> the engine's version level (round 35).

    A level name passes through unchanged (the wizard's chips send the level
    itself: "entrada" / "intermediaria" / "topo"); any other text — the exact
    trim the buyer typed, e.g. "Drive 1.0" — goes through classify_version.
    None when nothing usable was informed, and the valuation then runs
    exactly as it did before this field existed."""
    if not informed:
        return None
    v = str(informed).strip()
    if not v:
        return None
    if v.lower() in _VERSION_LEVELS:
        return v.lower()
    from .valuation.ingest import classify_version
    return classify_version(v)


def _version_declaration(informed, level, out):
    """Round 35: declare, next to the valuation, which sample priced the car.

    basis "version" only when the median really ran on the version-filtered
    sample (median mode, version_mixed False, real-ads source); every other
    case — filtered sample below the floor, unclassifiable trim text, the
    regression path, an informed dealer offer — is basis "family", and the
    wizard says so to the buyer. Returns None when no version was informed
    (blank text counts as not informed): the response then carries no
    version block at all (byte-identical)."""
    if not informed or not str(informed).strip():
        return None
    model = out.get("model") or {}
    basis = "version" if (level and model.get("version_mixed") is False
                          and out.get("valuation_source") == "anuncios_reais") else "family"
    n = out.get("n_ads")
    if n is None:
        n = model.get("n_listings")
    return {"informed": str(informed).strip(), "level": level, "basis": basis, "n_sample": n}


class UsedIn(BaseModel):
    family_id: str
    model_year: int = Field(ge=1990, le=REF_YEAR + 1)
    km: int = Field(ge=0, le=600000)
    uf: str = "SP"

    @field_validator("uf")
    @classmethod
    def _uf_valida(cls, v: str) -> str:
        # Round 23 (F11): an unknown UF used to fall back silently to the
        # Southeast (REGION.get(uf, "SE") in the median engine) and return a
        # 200 priced from the wrong region, while /api/simulate 422s and
        # /api/municipios 404s on the same input. Validate like simulate.
        u = str(v).upper()
        if u not in IPVA:
            raise ValueError("UF inválida")
        return u
    condition: Literal["excelente", "bom", "regular", "ruim"] = "bom"
    single_owner: bool = False
    dealer_service: bool = False
    history: Literal["nenhum", "sinistro", "leilao"] = "nenhum"
    outstanding_loan: float = 0
    dealer_offer: float = 0
    debts: float = 0
    history_verified: bool = False
    # Round 35: the exact trim, free text ("1.8 HGT", "Drive 1.0"). Optional;
    # absent/empty keeps the response byte-identical to before.
    version: str | None = None


@app.post("/api/used/valuation")
def used_valuation(x: UsedIn):
    kwargs = x.model_dump()
    informed = kwargs.pop("version", None)
    level = _version_level(informed)
    if level:
        kwargs["version_level"] = level
    try:
        out = engine.value_used(**kwargs)
    except KeyError:
        raise HTTPException(404, "Modelo não encontrado")
    except LookupError as e:
        raise HTTPException(422, str(e))
    decl = _version_declaration(informed, level, out)
    if decl:
        out["version"] = decl
    # FIPE is display only and only in median mode: a reference the buyer knows, never an
    # input to the valuation. If the lookup fails, the line is simply not shown.
    from .config import VALUATION_MODE
    if VALUATION_MODE == "median":
        from .valuation import fipe_ref
        # Round 36: with a declared version, the reference is that version's
        # own FIPE model (or the base one, declared) — never a silent mix.
        out["fipe_reference"] = fipe_ref.reference_for_family(x.family_id, x.model_year, informed)
    return out


@app.get("/api/used/fipe/{family_id}/{model_year}")
def used_fipe(family_id: str, model_year: int, version: str | None = None):
    """FIPE reference for a used car the ads cannot value (display only, never a valuation)."""
    from .config import VALUATION_MODE
    if VALUATION_MODE != "median":
        return None
    from .valuation import fipe_ref
    return fipe_ref.reference_for_family(family_id, model_year, version)


@app.get("/api/used/market/{family_id}")
def used_market(family_id: str):
    try:
        return engine.market_stats(family_id)
    except KeyError:
        raise HTTPException(404, "Modelo não encontrado")


class DealReport(BaseModel):
    channel: Literal["private_sale", "dealer_tradein", "instant_buyer", "auction"]
    family_id: str
    model_year: int
    km: int | None = None
    uf: str | None = None
    price: float = Field(gt=5000)
    closed_on: date | None = None


class PlateIn(BaseModel):
    plate: str = Field(min_length=7, max_length=8)
    consent: bool
    subject: str = Field(default="web", max_length=64, description="Pseudonymous id for the consent log (never a CPF)")


@app.post("/api/vehicle/lookup")
def vehicle_lookup(x: PlateIn):
    """Vehicle history by plate (auction, accident, theft, lien, debts). Requires the buyer's explicit consent."""
    from dataclasses import asdict
    from .integrations import privacy, vehicle
    if not x.consent:
        raise HTTPException(400, "Consulta exige autorização explícita do cliente")
    try:
        rep = vehicle.lookup(x.plate)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except vehicle.ProviderNotConfigured as e:
        # a RuntimeError subclass: it must come before the generic handler,
        # or it is unreachable and every provider failure becomes a 500.
        raise HTTPException(503, str(e))
    except Exception as e:  # never a bare 500: say what failed so it can be fixed
        import logging
        logging.getLogger("carrocerto.vehicle").exception("vehicle lookup failed")
        raise HTTPException(500, f"Falha na consulta veicular ({type(e).__name__}: {e})")
    privacy.record_consent(x.subject, "consulta_veicular")
    fid = vehicle.resolve_family(rep)
    fam = None
    if fid:
        with db.session() as con:
            row = con.execute("SELECT brand, model FROM used_families WHERE family_id=?", (fid,)).fetchone()
            fam = dict(row) if row else None
    return {**asdict(rep), "debts_total": rep.debts_total, "history_code": rep.history_code(), "family_id": fid, "family": fam}


class PreAnalysisIn(BaseModel):
    consent: bool
    cpf: str = Field(min_length=11, max_length=14)
    monthly_income: float = Field(gt=0)
    car_id: str
    negotiated_price: float | None = None
    down_payment: float = Field(ge=0)
    term_months: int = Field(ge=6, le=72)
    uf: str = "SP"


@app.post("/api/credit/pre-analysis")
def credit_pre_analysis(x: PreAnalysisIn):
    """Multi-bank pre-analysis as correspondente bancário. The CPF is used for this call only and never stored."""
    from .integrations import credit, privacy
    if not x.consent:
        raise HTTPException(400, "Pré-análise exige autorização explícita do cliente")
    if not privacy.cpf_valid(x.cpf):
        raise HTTPException(422, "CPF inválido")
    car = pricing.car_by_id(x.car_id)
    if not car:
        raise HTTPException(404, "Carro não encontrado")
    price = x.negotiated_price or car["price"]
    prop = credit.Proposal(cpf="".join(ch for ch in x.cpf if ch.isdigit()), monthly_income=x.monthly_income, vehicle_price=price,
                           down_payment=x.down_payment, term_months=x.term_months, brand=car["brand"], uf=x.uf)
    try:
        results = credit.get_provider().submit(prop)
    except credit.ProviderNotConfigured as e:
        raise HTTPException(503, str(e))
    consent = privacy.record_consent(privacy.digest(prop.cpf), "pre_analise_credito")
    b = credit.best(results)
    return {"cpf": privacy.mask_cpf(prop.cpf), "financed": prop.financed, "results": credit.as_dicts(results),
            "best": {"bank": b.bank, "rate_month_pct": b.rate_month_pct, "valid_until": b.valid_until} if b else None,
            "notice": "Pré-análise não é aprovação: o banco confirma após análise final e documentos.",
            "demo": isinstance(credit.get_provider(), credit.MockCreditProvider), "consent": consent}


@app.post("/api/deals/report")
def report_deal(d: DealReport):
    """Buyers report real offers/sales. This crowdsourced closing data feeds the channel ratios."""
    row = d.model_dump()
    row.update(source="user_report", closed_on=(d.closed_on or date.today()).isoformat())
    return ingest.ingest_transactions([row])


# ---------------- simulation ----------------
ESTADO_ALIAS = {"otimo": "excelente", "ótimo": "excelente", "novo": "excelente", "pessimo": "ruim", "péssimo": "ruim", "medio": "regular",
                "médio": "regular"}


def _used_from_state(st):
    u = st["u"]
    if not u.get("tem") or not u.get("family_id") or u.get("roubo"):
        return None
    estado = ESTADO_ALIAS.get(str(u.get("estado") or "bom").strip().lower(), str(u.get("estado") or "bom").strip().lower())
    if estado not in CONDITION_ADJ:
        raise HTTPException(422, f"Estado do usado inválido: use {', '.join(CONDITION_ADJ)}")
    u["estado"] = estado
    if not u.get("hist"):  # the screen leaves "Histórico" unpicked until the buyer taps it: no answer means no known history
        u["hist"] = "nenhum"
    # Round 35: the exact trim (u.versao_texto, free text) wins over the level
    # chips (u.versao); both go through the same classification as the
    # valuation endpoint, and the level names pass through unchanged, so the
    # wizard's chips behave exactly as before.
    informed = u.get("versao_texto") or u.get("versao")
    level = _version_level(informed)
    try:
        out = engine.value_used(u["family_id"], int(u["ano"]), int(u["km"]), st["p"]["uf"], estado, bool(u["dono"]),
                                bool(u["rev"]), u["hist"], float(u["saldo"] or 0), float(u["oferta"] or 0),
                                debts=float(u.get("debitos") or 0), history_verified=bool(u.get("verificado")),
                                version_level=level)
        decl = _version_declaration(informed, level, out)
        if decl:
            out["version"] = decl
        return out
    except (KeyError, ValueError, TypeError) as e:
        # KeyError is a LookupError subclass, so this must come first: an
        # unknown family or history, or a non-numeric ano/km/saldo, is bad
        # saved input (422), not "no data" (LookupError -> None below).
        raise HTTPException(422, f"Dados do usado inválidos: {e}")
    except LookupError:
        # No valuation, but never silence: say why, and attach the FIPE
        # reference (display only) so the buyer still has a number to compare
        # with — instead of a null and R$ 0 dealer offers downstream.
        from .valuation import fipe_ref
        with db.session() as con:
            row = con.execute("SELECT brand, model FROM used_families WHERE family_id=?",
                              (u["family_id"],)).fetchone()
        label = f"{row['brand']} {row['model']}" if row else "seu carro"
        return {"unvalued": True, "family_id": u["family_id"], "model_year": int(u["ano"]),
                "label": f"{label} {u['ano']}",
                "mensagem": f"Não há anúncios suficientes do {label} {u['ano']} na sua região para avaliar.",
                "fipe_reference": fipe_ref.reference_for_family(u["family_id"], int(u["ano"]), informed)}


def _trade_channel(used, st):
    """The trade-in channel the plan is anchored on: the one the buyer
    deliberately chose when they chose one ("Usar no plano" in the used-car
    step), else the dealer trade-in. Round 41 (Breno's decision,
    2026-12-23): the default anchor is the value the store transaction
    actually puts on the table — before, the default was the valuation's
    recommended channel, which is the private-sale net whenever the gap is
    wide, so the plan silently assumed the buyer would sell the used car
    privately. The private-sale number now travels as an always-shown
    alternative scenario (finance.cenario_particular), never as a silent
    premise. A stale saved channel must not 500."""
    if not used or used.get("unvalued"):
        return None
    canal = st["u"].get("canal") or "dealer_tradein"
    return canal if canal in used["channels"] else used["recommended"]


def _seed_quotes(car, st, used):
    valued = bool(used and not used.get("unvalued"))
    m = used["market_value"] if valued else 0
    L = car["price"]
    rd = lambda x: round(x / 100) * 100
    aval = lambda f: rd(m * f) if valued else None  # no valuation: no R$ 0 appraisal, the screen says so
    return [{"loja": "Concessionária A", "preco": rd(L * .97), "aval": aval(.90), "ent": st["p"]["cash"], "taxa": round(st["f"]["taxa"], 2), "prazo": 48, "emplac": True, "brinde": 0, "ex": True},
            {"loja": "Concessionária B", "preco": rd(L * .94), "aval": aval(.84), "ent": st["p"]["cash"], "taxa": round(st["f"]["taxa"] + .1, 2), "prazo": 48, "emplac": False, "brinde": 1500, "ex": True},
            {"loja": "Feirão da montadora", "preco": L, "aval": aval(.88), "ent": st["p"]["cash"],
             "taxa": round(st["f"]["promo"] if st["f"].get("promo") is not None else st["f"]["taxa"] - .5, 2), "prazo": 36, "emplac": True, "brinde": 0, "ex": True}]


def _clean(o):
    return {k: v for k, v in o.items() if not k.startswith("_") and k != "loan"}


# Round 16, item 11 — the preferred-product anchor ("o carro que você veio buscar").
# The ranking must stop fighting the buyer's declared preference: the anchor is the rec
# that best matches what the buyer said they want, shown first with its full numbers,
# with 2-3 rational alternatives below it ("vale olhar também"). The ranking itself
# (recs) is never reordered or rescored here — this only reads the already-ranked
# recs, so when there is no anchor the response is unchanged (ancora null,
# alternativas [], recs byte-identical).
#
# Match points, from the simulate payload only (p, u, f, c) + rec fields:
#   +40  same model as the trade-in (brand+model from data/used_families.csv) — but
#        only when the trade-in's size class is the biggest the buyer marked: a buyer
#        who also marked a bigger class than the car they own is trading up, so the
#        same model is not the anchor (Irene: Strada -> Toro; the Strada itself is out).
#        Round 17, item 1: and only when the rec's fuel matches the declared p.comb —
#        a buyer who declared switching fuel must never anchor the car they want to
#        leave (Marcos: comb "eletrificado", Tucson ice). Round 17, item 2: the model
#        match is normalised, so a body variant of the family counts (City -> City
#        Sedan / City Hatchback); a different model that only shares the name prefix
#        does not (Yaris hatch is not the Yaris Cross, Corolla sedan is not the
#        Corolla Cross) — see _same_model. Round 18, item 1: never for an app driver
#        (p.app) — the trade-in is the work tool being replaced, not the car they came
#        back for; the work car anchors instead (see +40 below).
#   +40  the car the buyer explicitly named in the request (state["car"]).
#   +40  the best-ranked car on the Uber Comfort list (pricing.UBER_COMFORT_IN), for an
#        app driver only (round 18, item 1): the car that solves the declared use. The
#        ranking already judges which work car is best for this buyer, so only the
#        best-ranked Comfort car gets the signal — the others keep whatever points
#        their own signals give them (Anderson: the HB20S Limited, his #1, anchors;
#        the Onix Plus he is leaving does not, although it is also Comfort-eligible).
#   +25  fuel matches the declared preference (diesel -> diesel; flex -> flex
#        combustion; eletrificado -> hev/phev/ev — the same mapping recommend() cuts on).
#   +25  7 seats needed (p.sete_lugares) and the rec has 7+ seats.
#   +20  a documented direct-sale discount exists for this version and buyer type
#        (the rec's own vd block: documentado_min is not None). For a buyer with a
#        quoted %, this is the car the quoted price actually holds for — the typed %
#        alone is not a match, because round 15 applied it to every model with no
#        published range.
#   +10  body is one of the declared types (p.corp).
#   +5   seats cover the household (seats >= p.pessoas).
#   +5   effective price fits the declared budget (preco_efetivo <= p.orc).
# An anchor needs a specific signal (chosen car, trade-in model, work car, fuel,
# 7 seats or a documented discount) worth >= 20 points and a total >= 30: a buyer who
# only marked a body type, or nothing at all, gets no anchor — the ranking stays
# exactly as is (Breno's fallback rule; never invent a preference). Ties on points are
# broken by the ranking score, then by the lower monthly cost: two cars that match the
# declared preference equally are ordered by the ranking itself. One exception
# (round 18, item 2 — the version rule, Breno's voice note 2026-12-07): when the tied
# cars are versions of the SAME model AND the tie is driven by a model preference
# (the same-model trade-in bonus), the anchor shows the version the buyer would buy —
# the entry (cheapest effective price) version — not the one that happens to score a
# point higher (João: Hilux SRV 68 vs SR 67 live). A named car or a documented
# discount still breaks the tie first, because those change the points themselves; and
# the score tie-break still decides between different models (Renata: Spin vs Tiggo 8
# Pro — her Spin versions tie on 7 seats, not on a model preference, so the ranking
# score still picks the Premier locally).
# p.uso is deliberately not scored: no rec field maps to it cleanly, and scoring it
# (e.g. "terra implies diesel") would invent a preference the buyer did not declare.
# p.app is the one declared use that IS acted on: it gates the same-model bonus and
# carries the work-car signal above — an app driver is buying a work tool, and the
# trade-in is the tool being replaced.
# Known gap, by design: a preference that lives only in the interview notes and never
# reaches the payload cannot anchor anything. Eduardo's hybrid was the case (his
# round-16 payload had comb "indif" and an Onix trade-in, so no anchor) — but the
# wizard already asks about fuel since v0.2 ("Motorização" in step 2, web/index.html:
# Tanto faz / Flex / Híbrido ou elétrico / Diesel, sent as p.comb), so no wizard
# change was needed for round 17, item 3: his payload now sends comb "eletrificado"
# and he anchors the Yaris Cross XRE Hybrid. See docs/rodada16-ancora.md.
_ANCHOR_SPECIFIC_MIN = 20
_ANCHOR_TOTAL_MIN = 30
_ANCHOR_TRADEIN = 40
_ANCHOR_CHOSEN = 40
_ANCHOR_WORK = 40  # round 18, item 1: the best-ranked Uber Comfort car, app drivers only
_ANCHOR_FUEL = 25
_ANCHOR_SEVEN = 25
_ANCHOR_VD_DOCUMENTED = 20
_ANCHOR_BODY = 10
_ANCHOR_SEATS = 5
_ANCHOR_BUDGET = 5


def _tradein_family(st):
    """(brand, model, body) of the trade-in, from data/used_families.csv — the same
    source recommend() reads. None when there is no trade-in or no row."""
    u = st.get("u") or {}
    if not u.get("tem") or not u.get("family_id"):
        return None
    import csv as _csv
    with open(DATA_DIR / "used_families.csv", encoding="utf-8") as fh:
        for row in _csv.DictReader(fh):
            if row["family_id"] == u["family_id"]:
                return row["brand"], row["model"], row["body"]
    return None


def _same_model(rec, tradein):
    """Whether a rec is the same model as the trade-in (brand, model, body).

    Exact brand+model match first; otherwise the catalog model may be a body
    variant of the family name — "City Sedan" / "City Hatchback" are the City
    (round-17 item 2: Fernanda's trade-in family is `City`, so the +40 never
    fired and the Kicks Sense anchored on its documented discount alone). A
    body variant only counts when the bodies agree: a Yaris hatch is not the
    Yaris Cross SUV and a Corolla sedan is not the Corolla Cross, so the name
    prefix alone is not a match. Audited 2026-12-07 against data/catalog_new.csv:
    City and Yaris are the only families whose name is a prefix of a catalog
    model, and only City matches on body.
    """
    if (rec.get("brand"), rec.get("model")) == (tradein[0], tradein[1]):
        return True
    model = rec.get("model") or ""
    return (model.lower().startswith(tradein[1].lower() + " ")
            and (rec.get("body") or "") == tradein[2])


def _anchor(recs, st, explicit_car=None):
    """The preferred-product anchor, or None (fallback: no identifiable preference).
    Returns a copy of the anchor rec with "motivo" (one line) and "motivos" (all the
    fired reasons) added; recs are only read, never mutated or reordered."""
    if not recs:
        return None
    p = st.get("p") or {}
    corp = list(p.get("corp") or [])
    tradein = _tradein_family(st)
    # trading up: the same model only counts when the trade-in's class is the biggest
    # the buyer marked (pricing.body_rank: hatch 1, sedan/suv/picape 2, suvm/picapem/
    # minivan 3, suvg 4). João's Hilux is already a picapem; Irene's Strada is not.
    tradein_counts = False
    if tradein:
        top_rank = max((pricing.body_rank(b, 0) for b in corp), default=0)
        tradein_counts = pricing.body_rank(tradein[2], 0) >= top_rank
    # Round 18, item 1 — the use check: an app driver is replacing the work tool, so
    # the same-model bonus never fires for them (Anderson: the Onix Plus he drives
    # 6.000 km/mês is the car he wants to leave). The anchor is instead the car that
    # solves the use: the best-ranked rec on the Uber Comfort list (recs arrive
    # ranking-ordered, so the first Comfort-eligible rec is the best work car).
    app_use = bool(p.get("app"))
    work_best = None
    if app_use:
        work_best = next((r["id"] for r in recs if (r.get("model") or "") in pricing.UBER_COMFORT_IN), None)
    comb = p.get("comb") or "indif"
    pref = p.get("preferencia") or None  # round 19, item 4: the model declared in the profile
    fuel_ok = {"diesel": lambda r: r.get("fuel") == "diesel",
               "flex": lambda r: r.get("fuel") == "ice" and "flex" in (r.get("fuel_label") or "").lower()
               and "só etanol" not in (r.get("version") or "").lower(),
               "eletrificado": lambda r: r.get("fuel") in ("hev", "phev", "ev")}.get(comb)
    need_seven = bool(p.get("sete_lugares"))
    pessoas = p.get("pessoas") or 0
    orc = p.get("orc") or 0
    scored = []
    for r in recs:
        specific, total, motivos = 0, 0, []
        same_model_pref = False
        if explicit_car and r["id"] == explicit_car:
            specific += _ANCHOR_CHOSEN
            total += _ANCHOR_CHOSEN
            motivos.append("Você escolheu este carro.")
        # Round 19, item 4 — the declared preference as a profile field: the
        # buyer named a model in the wizard ("Tem algum modelo em mente?"),
        # which reaches simulate as p.preferencia and carries the same weight
        # as the chosen car (+40): a declared preference is a declared
        # preference, whichever field carried it. Renata's Spin only anchored
        # via the chosen-car field until now; her profile payload alone
        # anchored the Tiggo 8 Pro. When both fields name the SAME car, the
        # chosen-car motivo above already fired, so this block skips it (no
        # double count); when they name different cars, each competes with
        # its own +40 and the usual tie-break decides.
        if pref and r["id"] == pref and r["id"] != explicit_car:
            specific += _ANCHOR_CHOSEN
            total += _ANCHOR_CHOSEN
            motivos.append("É o carro que você tem em mente — você o declarou no seu perfil.")
        # Round 17, item 1: the same-model bonus only fires when the rec's fuel
        # matches the declared p.comb — a buyer who declared switching fuel
        # (Marcos: "eletrificado", Tucson ice) must never anchor the car they
        # want to leave. fuel_ok is None when comb is "indif" (no declared
        # fuel), so the gate passes there. Round 18, item 1: it never fires for
        # an app driver either — the trade-in is the work tool being replaced.
        if (tradein_counts and tradein and _same_model(r, tradein)
                and (fuel_ok is None or fuel_ok(r)) and not app_use):
            specific += _ANCHOR_TRADEIN
            total += _ANCHOR_TRADEIN
            same_model_pref = True
            motivos.append(f"É o mesmo modelo do carro que você tem hoje ({tradein[0]} {tradein[1]}) — a troca natural dele.")
        # Round 18, item 1: the work car — only the best-ranked Comfort car gets the
        # signal, so the anchor is the car that solves the use, not every car on the list.
        if work_best and r["id"] == work_best:
            specific += _ANCHOR_WORK
            total += _ANCHOR_WORK
            motivos.append("É o melhor carro para rodar no aplicativo — está na lista do Uber Comfort.")
        if fuel_ok and fuel_ok(r):
            specific += _ANCHOR_FUEL
            total += _ANCHOR_FUEL
            motivos.append({"diesel": "É a diesel, como você pediu.",
                            "flex": "É flex, como você pediu.",
                            "eletrificado": "É híbrido ou elétrico, como você pediu."}[comb])
        if need_seven and (r.get("seats") or 0) >= 7:
            specific += _ANCHOR_SEVEN
            total += _ANCHOR_SEVEN
            motivos.append("Tem 7 lugares, como você precisa.")
        vd = r.get("vd") or {}
        if vd.get("documentado_min") is not None:
            specific += _ANCHOR_VD_DOCUMENTED
            total += _ANCHOR_VD_DOCUMENTED
            _pct = vd.get("pct")
            motivos.append(f"O desconto de venda direta dele é publicado"
                           + (f" ({('%g' % _pct).replace('.', ',')}%)" if _pct else "")
                           + " — o preço com desconto é um preço real, não só o % que você informou.")
        if corp and r.get("body") in corp:
            total += _ANCHOR_BODY
        if pessoas and (r.get("seats") or 0) >= pessoas:
            total += _ANCHOR_SEATS
        if orc and (r.get("preco_efetivo") or 0) <= orc:
            total += _ANCHOR_BUDGET
            if (r.get("preco_efetivo") or 0) < (r.get("price") or 0):
                motivos.append(f"Sai por {pricing._brl(r['preco_efetivo'])} com o desconto — dentro do seu teto de {pricing._brl(orc)}.")
            else:
                motivos.append(f"Custa {pricing._brl(r['preco_efetivo'])} — dentro do seu teto de {pricing._brl(orc)}.")
        scored.append((total, specific, r["score"], -(r.get("own_month") or 0), r, motivos, same_model_pref))
    scored.sort(key=lambda t: (t[0], t[2], t[3]), reverse=True)
    # Round 18, item 2 — the version rule (Breno, voice note 2026-12-07): when the winner
    # is anchored by a model preference (the same-model trade-in bonus) and other
    # versions of the SAME model tie it on points, the anchor shows the version the
    # buyer would buy — the entry (cheapest effective price) version — not the one that
    # happens to score a point higher (João: Hilux SRV 68 vs SR 67 live). The rule only
    # fires on a model preference: versions tied on an attribute signal (Renata's Spin
    # LTZ/Premier, tied on 7 seats with no model bonus) still tie-break on ranking
    # score. And it never overrides a car the buyer explicitly named — the
    # chosen car (state["car"]) or, since round 19 item 4, the model declared
    # in the profile (p.preferencia): a named version is the buyer's version.
    _top = scored[0]
    _versao_explicacao = None
    if _top[6] and not ((explicit_car and _top[4]["id"] == explicit_car)
                        or (pref and _top[4]["id"] == pref)):
        _tied_same = [t for t in scored if t[0] == _top[0] and t[6]
                      and (t[4]["brand"], t[4]["model"]) == (_top[4]["brand"], _top[4]["model"])]
        if len(_tied_same) > 1:
            _picked = min(_tied_same, key=lambda t: (t[4].get("preco_efetivo") or t[4].get("price") or 0))
            scored[0] = _picked
            # Round 19, item 5 — say WHY the entry version anchors when a tied
            # sibling scores the same or more (João: Hilux SR 67 against the
            # SRV's 68 live — the anchor card read as if his car were "worse").
            # When the entry version is strictly the best-scoring of the tied
            # versions it would anchor anyway and there is nothing to explain.
            _others_best = max(t[2] for t in _tied_same if t[4]["id"] != _picked[4]["id"])
            if _others_best >= _picked[2]:
                _versao_explicacao = (f"Mostramos a versão de entrada ({_picked[4]['version']}): é a versão "
                                      f"que você compraria na troca. As outras versões do mesmo modelo estão "
                                      f"no ranking, cada uma com a sua nota — a âncora é a sua versão, "
                                      f"não a de maior nota.")
    total, specific, _score, _own, best, motivos, _same_pref = scored[0]
    if specific < _ANCHOR_SPECIFIC_MIN or total < _ANCHOR_TOTAL_MIN:
        return None
    anchor = dict(best)
    anchor["motivo"] = motivos[0] if motivos else ""
    anchor["motivos"] = motivos
    if _versao_explicacao:
        anchor["versao_explicacao"] = _versao_explicacao
    return anchor


def _anchor_alternatives(recs, anchor, st):
    """2-3 rational alternatives to the anchor: the best-ranked rec of each other
    model (the same best-per-model rule the compare list uses), each with the signed
    R$/month difference vs the anchor's own_month and a short line on what it
    loses/gains vs the anchor, built only from rec fields (seats, fuel, body,
    trunk/bed). The anchor itself and other versions of its model are excluded.
    Alternatives of a body type the buyer marked come first — a hatch is not a
    rational alternative to the work pickup the buyer asked about; other bodies
    only fill the list up to 3 when fewer marked-body alternatives exist."""
    if not anchor:
        return []
    corp = list((st.get("p") or {}).get("corp") or [])
    seen = {(anchor["brand"], anchor["model"])}
    out = []
    for pool in ([r for r in recs if not corp or r.get("body") in corp],
                 [r for r in recs if corp and r.get("body") not in corp]):
        for r in pool:
            if len(out) >= 3:
                break
            if (r["brand"], r["model"]) in seen:
                continue
            seen.add((r["brand"], r["model"]))
            out.append(_anchor_alternative(r, anchor))
        if len(out) >= 3:
            break
    return out


def _anchor_alternative(r, anchor):
    """One alternative entry: the signed R$/month difference vs the anchor's
    own_month and a short what-it-loses/gains line from rec fields only."""
    diff = round((r.get("own_month") or 0) - (anchor.get("own_month") or 0))
    if diff < -50:
        head = f"Economiza {pricing._brl(-diff)}/mês para ter"
    elif diff > 50:
        head = f"Custa {pricing._brl(diff)}/mês a mais para ter"
    else:
        head = "Custa quase o mesmo por mês para ter"
    diffs = []
    if (r.get("seats") or 0) != (anchor.get("seats") or 0):
        diffs.append(f"tem {r.get('seats')} lugares, contra {anchor.get('seats')} da âncora")
    if (r.get("fuel_label") or "") != (anchor.get("fuel_label") or ""):
        diffs.append(f"é {r.get('fuel_label')} em vez de {anchor.get('fuel_label')}")
    if (r.get("body_label") or "") != (anchor.get("body_label") or ""):
        diffs.append(f"é {r.get('body_label')} em vez de {anchor.get('body_label')}")
    if r.get("body") in ("picape", "picapem") and anchor.get("body") in ("picape", "picapem"):
        if r.get("carga_kg") is not None and anchor.get("carga_kg") is not None \
                and r["carga_kg"] != anchor["carga_kg"]:
            diffs.append(f"carrega {r['carga_kg']} kg, contra {anchor['carga_kg']} kg da âncora")
    else:
        t7 = (r.get("trunk7"), anchor.get("trunk7"))
        if t7[0] is not None and t7[1] is not None and t7[0] != t7[1]:
            diffs.append(f"com 7 lugares, porta-malas de {t7[0]} L, contra {t7[1]} L da âncora")
        elif (r.get("trunk_l") or 0) != (anchor.get("trunk_l") or 0):
            diffs.append(f"porta-malas de {r.get('trunk_l')} L, contra {anchor.get('trunk_l')} L da âncora")
    texto = head + (" — " + "; ".join(diffs) + "." if diffs else ".")
    return {"id": r["id"], "nome": f"{r['brand']} {r['model']}", "versao": r.get("version"),
            "preco": r.get("price"), "preco_efetivo": r.get("preco_efetivo"),
            "parc_est": r.get("parc_est"), "own_month": r.get("own_month"),
            "diferenca_mes": diff, "economia_mes": -diff, "texto": texto}


def _tier_promote(recs, st, raw_state):
    """Round 19, item 6 — the tier rule (Breno's decision, 2026-12-07: "podemos
    deixar o mais próximo de 240 mil como #1 e dar destaque para 'Super oferta'
    se 140 mil"). When the top-ranked car is FAR below the buyer's declared
    budget tier, the best car near the budget leads instead, and the cheap
    top-scorer stays visible as the "Super oferta" value pick with its monthly
    saving — Dr. Paulo declares R$ 240 mil and was led by a R$ 139.990 Tiggo 7
    Sport (58% of his tier) while the cars of his tier sat buried.

    Calibration (the guard Breno asked for — round 16's Hilux lift flipped 12
    of 18 #1s and was rejected, so this rule must fire ONLY on large gaps):
    * fires only when the #1's LIST price is at most 65% of the declared
      budget (Paulo: 58%; the next persona, Ricardo, is at 75% — R$ 223.790
      against R$ 300 mil — and must NOT fire; the other 15 are at 72%+);
    * the budget must be DECLARED in the raw request — simulate() fills the
      neutral R$ 150 mil default for an unanswered field, and a default is
      not a tier the buyer chose;
    * the #1 is never demoted when it is the buyer's own anchor (Marcos: his
      #1, the BYD King GL at 57% of R$ 260 mil, IS his declared-preference
      anchor — promoting another car over it would fight the preference the
      anchor exists to honour);
    * the promoted car is the best score inside the band [80%, 105%] of the
      budget among cars dentro_do_perfil (ties: closest price to the budget,
      then ranking order) — best score in the band, not raw price proximity.
    Mutates recs in place (the promotion) and the two cars' display fields;
    returns the firing record for the response, or None. Runs before the
    chosen car is picked, so the whole response treats the promoted car as #1.
    """
    if len(recs) < 2:
        return None
    orc_raw = ((raw_state or {}).get("p") or {}).get("orc")
    if not orc_raw:
        return None
    try:
        orc = float(orc_raw)
    except (TypeError, ValueError):
        return None
    top = recs[0]
    if (top.get("price") or 0) > 0.65 * orc:
        return None
    pre = _anchor(recs, st, (raw_state or {}).get("car"))
    if pre and pre["id"] == top["id"]:
        return None
    band = [r for r in recs[1:] if 0.80 * orc <= (r.get("price") or 0) <= 1.05 * orc
            and r.get("dentro_do_perfil")]
    if not band:
        return None
    win = max(band, key=lambda r: (r["score"], -abs((r.get("price") or 0) - orc)))
    recs.remove(win)
    recs.insert(0, win)
    # Round 20, item 2 — texts written while the demoted car LED the ranking
    # cannot survive the promotion: its explain still said "Fica em 1º por
    # 1 ponto sobre o Tiggo 5X…" in 2nd place (round-19 report), and its
    # orc_contexto (round 19, item 1b) speaks as the #1 card. Rewrite the
    # positional claim truthfully and drop the #1-only context. Every other
    # positional text is generated AFTER this function runs, from the final
    # order — destravar ("O primeiro da lista…"), prazo_primeiro and
    # melhor_assinatura ("(Nº lugar)") all read recs[0] post-promotion, and
    # the anchor alternatives carry no position claim — so this suffix is
    # the only stale one.
    _summ = ((top.get("explain") or {}).get("summary") or "")
    if " Fica em 1º " in _summ:
        top["explain"]["summary"] = _summ.split(" Fica em 1º ")[0] + (
            f" Tem a maior nota da lista ({top['score']}), mas custa {pricing._brl(top.get('price'))}, "
            f"bem abaixo da faixa do seu orçamento de {pricing._brl(orc)} — por isso aparece como "
            f"Super oferta, atrás de quem está na faixa.")
    top.pop("orc_contexto", None)
    # Round 20, item 2 (cont.) — the promotion can itself CREATE a tie at
    # the top (in the local fixture Paulo's promoted Corolla Cross XRE
    # ties the Kardian at 85): the winner's card then needs the tie-break
    # line the round-20 item-6 pass gives ordinary ties — here the
    # tie-break IS the promotion.
    if len(recs) >= 2 and recs[1]["score"] == win["score"] and (win.get("explain") or {}).get("summary") is not None:
        _s2 = recs[1]
        win["explain"]["summary"] += (
            f" Empata em {win['score']} com o {_s2['brand']} {_s2['model']} {_s2['version']}: "
            f"lidera por estar na faixa do seu orçamento.")
    win.setdefault("selos", []).insert(0, "Na faixa do seu orçamento")
    eco = round((win.get("own_month") or 0) - (top.get("own_month") or 0))
    top["super_oferta"] = {
        "economia_mes": eco,
        "texto": (f"Super oferta: a maior nota da lista ({top['score']}) por {pricing._brl(top.get('price'))}"
                  + (f" — {pricing._brl(eco)} por mês a menos para ter que o primeiro da lista." if eco > 0 else ".")),
    }
    return {"promovido": win["id"], "super_oferta": top["id"], "orc": orc,
            "texto": (f"O carro de maior nota, o {top['brand']} {top['model']} {top['version']} "
                      f"({pricing._brl(top.get('price'))}), está bem abaixo do seu teto de {pricing._brl(orc)}; "
                      f"quem lidera é o {win['brand']} {win['model']} {win['version']} "
                      f"({pricing._brl(win.get('price'))}), o melhor da faixa do seu orçamento. "
                      f"O {top['model']} {top['version']} segue na lista como Super oferta.")}


def _fit_sem_tipo(r):
    """A rec's score WITHOUT the body-type cut ("É sedã, fora dos tipos que
    você pediu (...)") — the adequacy measure the "Cabe no bolso" floor
    uses: being of another type is the section's premise, not a flaw of
    the suggestion, so that one penalty is waived for the floor and every
    other cut counts. Fabricated recs without an explain count as-is."""
    adj = (r.get("explain") or {}).get("adjustments") or []
    return r["score"] - sum(a["pontos"] for a in adj
                            if "fora dos tipos que você pediu" in (a.get("motivo") or ""))


def _cabe_no_bolso(recs, st):
    """Round 19, item 3 — the "Cabe no bolso" button (Breno's idea, design
    approved by him). When the buyer's shortlist barely fits his installment
    limit, suggest cars from OTHER body types that DO fit.

    Trigger: among the first 3 distinct models of the ranking (the shortlist
    the page shows first), fewer than 3 are of a body type the buyer asked
    for AND fit the limit at some term (prazo_cabe set). Calibrated on the
    round-18 live responses: Rafael counts 2 (Onix Turbo AT fits at 72x,
    Tracker fits nothing, HB20 Limited fits at 72x) and fires; Lucas counts
    3 (HB20 Comfort, Polo Track, Onix — all fit with slack) and does not.
    Counting the whole list instead would fire for nobody (19-28 cars fit
    somewhere in it for both), which is why the window is the shortlist.

    Suggestions keep the ranking order and their normal scores/cards; the
    main ranking and the anchor never change. Hard requirements are never
    violated: seat count (and 7 seats when asked), PcD eligibility on the
    PcD path, the declared fuel, the automatic gearbox when asked, and —
    for a work buyer (direct sale or dirt-road use) who asked for a pickup —
    pickup bodies only. Retail buyers never get fleet/PcD versions (the
    round-16 Sense rule); a PcD buyer only gets PcD-eligible cars.
    """
    p = st["p"]
    parc_max = p.get("parcMax") or 0
    corp = list(p.get("corp") or [])
    if not parc_max or not corp or not recs:
        return None
    seen, podium = set(), []
    for r in recs:
        k = (r["brand"], r["model"])
        if k in seen:
            continue
        seen.add(k)
        podium.append(r)
        if len(podium) == 3:
            break
    if sum(1 for r in podium if r["body"] in corp and r.get("prazo_cabe") is not None) >= 3:
        return None
    comb = p.get("comb") or "indif"
    fuel_ok = {"diesel": lambda r: r.get("fuel") == "diesel",
               "flex": lambda r: r.get("fuel") == "ice" and "flex" in (r.get("fuel_label") or "").lower()
               and "só etanol" not in (r.get("version") or "").lower(),
               "eletrificado": lambda r: r.get("fuel") in ("hev", "phev", "ev")}.get(comb)
    pessoas = p.get("pessoas") or 0
    work_pickup = (pricing.venda_direta(st) or p.get("uso") == "terra") \
        and any(b in ("picape", "picapem") for b in corp)
    sugs, seen_m = [], set()
    for r in recs:
        if r["body"] in corp:
            continue
        if r.get("prazo_cabe") is None:
            continue
        if (r.get("seats") or 0) < pessoas:
            continue
        if p.get("sete_lugares") and (r.get("seats") or 0) < 7:
            continue
        if fuel_ok and not fuel_ok(r):
            continue
        if p.get("pcd") and not (r.get("pcd") or {}).get("elegivel"):
            continue
        # Round 20, item 1 — the gearbox filter compared trans against "MT",
        # a value no rec ever carries: the catalog's vocabulary is
        # "manual"/"auto" and pricing.recommend copies it verbatim into the
        # rec ("trans": c["trans"]) — the same words recommend's own cut
        # uses ("Câmbio manual, e você quer automático", −30 for Rafael's
        # HB20S). So the filter NEVER fired. The manual Onix Plus was
        # excluded only by accident — the automatic Onix Plus LT of the
        # same model came first and the model dedupe below swallowed the
        # MT — while the manual HB20S Comfort, the first HB20S in the list,
        # was suggested to a buyer who declared cambio auto. (The round-19
        # unit tests agreed with the bug: their fabricated recs used
        # trans="MT" too.) A declared manual excludes automatics
        # symmetrically.
        if p.get("cambio") == "auto" and r.get("trans") == "manual":
            continue
        if p.get("cambio") == "manual" and r.get("trans") == "auto":
            continue
        if work_pickup and r["body"] not in ("picape", "picapem"):
            continue
        if not p.get("pcd") and pricing._is_fleet_version(pricing.car_by_id(r["id"])):
            continue
        # Round 20, item 1 — adequacy floor: apart from the body-type cut
        # (waived by _fit_sem_tipo — other types are the premise), a
        # suggestion must still reach 50, fit_label's own boundary for
        # "Pouco indicado para você": the section must never recommend a
        # car it labels little-indicated. Rafael's live suggestions scored
        # 35 and 15 WITH the body cut; without it, 58 and 44 — the Onix
        # Plus LT stands on fit, the HB20S fails on fit too (and on the
        # gearbox above).
        if _fit_sem_tipo(r) < 50:
            continue
        k = (r["brand"], r["model"])
        if k in seen_m:
            continue
        seen_m.add(k)
        s = dict(r)
        s["cabe_texto"] = ("Com a sua entrada, ele sai à vista — sem parcela." if r["prazo_cabe"] == 0
                           else f"Cabe no seu limite: {r['prazo_cabe']}x de {pricing._brl(r.get('parc_prazo_cabe'))}.")
        # Round 21, item B — the card must display the fit the ADMISSION
        # used. Admission waives the body-type cut (_fit_sem_tipo >= 50)
        # because being of another type is this section's premise; the card,
        # though, displayed the raw score WITH that cut (Rafael's Onix Plus
        # LT: 35, "Pouco indicado para você") while the section said the car
        # combines with his profile — the two contradicted each other on the
        # same screen. Display-only fields: the rec's score, fit_label,
        # admission and the ranking are untouched.
        s["nota_exibida"] = _fit_sem_tipo(r)
        s["fit_exibido"] = pricing.fit_label(s["nota_exibida"])
        sugs.append(s)
        if len(sugs) == 3:
            break
    if not sugs:
        return None
    return {"texto": (f"Poucos carros do tipo que você pediu cabem na sua parcela de {pricing._brl(parc_max)}. "
                      f"Estes são de outros tipos, mas cabem no seu bolso — a nota deles já desconsidera "
                      f"o tipo diferente do que você pediu (é por isso que estão aqui); no resto, "
                      f"combinam com o seu perfil:"),
            "sugestoes": sugs}


# ---------- round 24: qualified dealer offers (display only) ----------
#
# The offers block reads the precomputed registry (app/dealer_ads/
# qualify.py) and renders it three ways: a badge per car (B1), the plan
# car's offer detail (B2) and the "pode te fazer mudar" suggestions
# (B3). INTEGRITY RULE (Breno's spec): an advertised price is publicity,
# not a guaranteed price — this block is computed AFTER the ranking,
# the anchor and the plan, reads none of their inputs back, and changes
# no score, order, anchor or valuation. When the newest sweep is older
# than 21 days (C3) or nothing qualified, the block is None.

# Round 31 — reference value of a free-registration (emplacamento)
# condition, for display only: Detran-MG's first-registration fee
# (R$ 141.85 after the Jun/2026 50% cut) plus a Mercosul plate pair
# (R$ 100–350 in the government's Jun/2026 survey of MG stampers).
# A dealer's own "documentação" line often runs higher; R$ 400 is the
# conservative official-cost reference, labelled as such in the UI.
EMPLAC_VALOR_REF = 400


# Round 34 (BCG B3 step i + B5 display) — official first-registration
# fees by UF, from data/emplacamento_uf.csv. ONLY the 13 UFs fully
# verified against official sources in pesquisa-emplacamento-uf.md
# (2026-12-15) carry a value; every other UF keeps valor=None and the
# generic R$ 400 MG reference applies, labelled as a reference. No
# plate price is added anywhere: the plate is free-market except where
# the official total itself already includes a Detran plate charge
# (RJ, per the research). Display data only — this table feeds no
# score, order, anchor, qualification or valuation.
@functools.lru_cache(maxsize=1)
def _emplacamento_uf() -> dict:
    import csv
    out = {}
    try:
        with open(ROOT / "data" / "emplacamento_uf.csv", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                out[r["uf"].strip().upper()] = {
                    "valor": float(r["valor"]),
                    "componentes": r["componentes"],
                    "fonte": r["fonte"],
                    "validade": r["validade"],
                    "inclui_licenciamento": r["inclui_licenciamento"].strip().lower() == "sim",
                }
    except Exception:
        return {}
    return out


def _documentacao(uf) -> dict:
    """The documentation block of the simulate response (round 34):
    the buyer's UF official first-registration total when the UF is
    verified, otherwise valor=None with the generic-reference flag —
    the page then falls back to EMPLAC_VALOR_REF, labelled as a
    reference estimate. One new display key; nothing else changes."""
    uf = (uf or "").upper()
    row = _emplacamento_uf().get(uf)
    if row:
        return {"uf": uf, "valor": row["valor"],
                "componentes": row["componentes"], "fonte": row["fonte"],
                "validade": row["validade"],
                "inclui_licenciamento": row["inclui_licenciamento"],
                "verificada": True}
    return {"uf": uf, "valor": None, "componentes": None, "fonte": None,
            "validade": None, "inclui_licenciamento": None,
            "verificada": False, "valor_referencia": EMPLAC_VALOR_REF,
            "referencia": "referência genérica (MG)"}


def _oferta_condicoes(e, ipva_ano=None, uf=None) -> dict:
    """The displayable conditions of one registry row: each condition
    needs its own >= 2 advertisers (A6/B5). Bonus is shown as the value
    it is; IPVA/registration are perks, never converted into price. A
    bonus under R$ 500 is a parsing artifact (a truncated "R$ 45 mil"),
    never a real trade-in bonus — it stays in the registry for audit
    and out of the display.

    Round 31 attaches a display-only reference value (valor_ref) to
    the IPVA and registration perks so the block can state what each
    announced condition is worth: free IPVA is worth the plan car's
    own estimated annual IPVA under this buyer's UF/rules — the same
    number the plan's monthly costs use — and free registration is
    worth EMPLAC_VALOR_REF. When no IPVA is due (e.g. a PcD
    exemption), there is no value to claim and the field stays out
    (the round-26/27 doctrine: an empty/zero field produces no
    claim). These values never enter the announced price, the score
    or any trigger."""
    from .dealer_ads import qualify
    c = {}
    if (e["taxa_zero_lojas"] or 0) >= qualify.COND_MIN:
        c["taxa_zero"] = {"lojas": e["taxa_zero_lojas"]}
    if (e["bonus_lojas"] or 0) >= qualify.COND_MIN and (e["bonus_rs"] or 0) >= 500:
        c["bonus"] = {"valor": e["bonus_rs"], "lojas": e["bonus_lojas"]}
    if (e["ipva_gratis_lojas"] or 0) >= qualify.COND_MIN:
        ent = {"lojas": e["ipva_gratis_lojas"]}
        if ipva_ano and ipva_ano > 0:
            ent["valor_ref"] = round(ipva_ano)
        c["ipva_gratis"] = ent
    if (e["emplac_gratis_lojas"] or 0) >= qualify.COND_MIN:
        # Round 34: a verified UF values free registration at its own
        # official total; any other UF keeps the R$ 400 MG reference.
        # Display only — qualification, scores and triggers untouched.
        doc = _documentacao(uf) if uf else None
        c["emplac_gratis"] = {"lojas": e["emplac_gratis_lojas"],
                              "valor_ref": (round(doc["valor"])
                                            if doc and doc["valor"] is not None
                                            else EMPLAC_VALOR_REF)}
    return c


def _anunciante_proxima(e, st):
    """The closest announcing advertiser of the plan car's model, when
    its inferred city supports the distance math (B2): both the buyer's
    city and the advertiser's inferred 'Cidade/UF' must geocode in
    data/municipios_coord.csv (the nearest-dealership base). Otherwise
    None and the block shows only the UFs — an inferred location is
    never stretched into a distance it cannot support."""
    from . import extras
    p = st["p"]
    cidade, uf = p.get("cidade"), (p.get("uf") or "").upper()
    if not cidade or not uf:
        return None
    coords = extras._municipios_coord()
    origin = coords.get((uf, extras._plain(cidade)))
    if not origin:
        return None
    best = None
    for a in e["anunciantes"]:
        local = a.get("local") or ""
        if "/" not in local:
            continue
        city, auf = local.rsplit("/", 1)
        dest = coords.get((auf.strip().upper(), extras._plain(city)))
        if not dest:
            continue
        km = extras._km(origin, dest)
        if best is None or km < best["km"]:
            best = {"pagina": a.get("pagina"), "local": local, "km": round(km)}
    return best


def _ofertas_display(recs, ancora, car, st, fo, chosen, ipva_ano=None):
    from .dealer_ads import qualify
    try:
        with db.session() as con:
            fresh, sweep_iso = qualify.sweep_freshness(con)
            reg = qualify.load_registry(con) if fresh else {}
    except Exception:
        return None
    if not reg:
        return None
    p = st["p"]
    coletado = (sweep_iso or "")[:10]

    # B1 — badge data per car id (ranking cards + anchor card), only for
    # a qualified price at least 2% BELOW the model's cheapest list
    # price. Round 25: a token discount is not an offer worth a badge
    # (the review's Basalt case: -0,6%, R$ 600, badged) — the plan
    # block below still shows a sub-2% qualified price as the chosen
    # car's own detail; only the badge has the floor.
    por_carro = {}
    for r in list(recs) + ([ancora] if ancora else []):
        e = reg.get((r["brand"], r["model"]))
        if not e or not e["preco_oferta"] or (e["desconto_pct"] or 0) < 2:
            continue
        pct = f"{e['desconto_pct']:g}".replace(".", ",")
        por_carro[r["id"]] = {
            "preco": e["preco_oferta"], "tabela": e["tabela_min"],
            "desconto_pct": e["desconto_pct"],
            "n_concessionarias": e["n_anunciantes"],
            "selo": (f"Anunciado a partir de {pricing._brl(e['preco_oferta'])} "
                     f"(−{pct}% da tabela) · {e['n_anunciantes']} concessionárias")}

    # B2 — the plan car's offer detail (strengthen the choice). A
    # registry price at or above the model's cheapest list price is not
    # an offer (the cluster then prices a dearer version than the
    # cheapest one): only a below-list price is displayed or compared;
    # the conditions stand on their own either way.
    plano = None
    e = reg.get((car["brand"], car["model"]))
    preco_ok = e["preco_oferta"] if e and (e["desconto_pct"] or 0) > 0 else None
    if e and (preco_ok or _oferta_condicoes(e)):
        plano = {"preco": preco_ok, "tabela": e["tabela_min"],
                 "desconto_pct": e["desconto_pct"] if preco_ok else None,
                 "n_concessionarias": e["n_anunciantes"], "ufs": e["ufs"],
                 "condicoes": _oferta_condicoes(e, ipva_ano, (p.get("uf") or "").upper()),
                 "anuncio": {"url": e["anuncio_url"], "pagina": e["anuncio_pagina"],
                             "local": e["anuncio_local"]},
                 "coletado_em": coletado}
        if "taxa_zero" in plano["condicoes"]:
            # The plan car's own CDC loan, repriced at 0%: same financed
            # base, same term, same fees — only the rate changes.
            cdc = next((o for o in fo["options"] if o["id"] == "cdc" and o.get("loan")), None)
            if cdc:
                l0 = pricing.loan(cdc["loan"]["base"], 0.0, cdc["loan"]["n"],
                                  st["f"]["tarifas"])
                if l0 and l0["parc"] < cdc["parc"] - 1:
                    plano["parcela_taxa_zero"] = {
                        "de": round(cdc["parc"]), "para": round(l0["parc"]),
                        "prazo": cdc["loan"]["n"],
                        "lojas": plano["condicoes"]["taxa_zero"]["lojas"]}
                    # Round 31: the interest the buyer would not pay
                    # over the whole term — a display-only value of the
                    # taxa-zero condition, summed into beneficios_total.
                    plano["condicoes"]["taxa_zero"]["economia_juros"] = \
                        (round(cdc["parc"]) - round(l0["parc"])) * cdc["loan"]["n"]
        # Round 31 — the announced benefits, summed for display only
        # ("economia anunciada"): the bonus as announced, free IPVA at
        # the plan car's own estimated IPVA, free registration at the
        # R$ 400 reference and, when the plan car's loan reprices at
        # 0%, the interest not paid over the term. The sum feeds NO
        # trigger: B3 below keeps firing on the installment alone
        # (>= R$ 150/month or >= 8%), exactly as before.
        _ben = 0.0
        _cd = plano["condicoes"]
        if "bonus" in _cd:
            _ben += _cd["bonus"]["valor"] or 0
        if (_cd.get("ipva_gratis") or {}).get("valor_ref"):
            _ben += _cd["ipva_gratis"]["valor_ref"]
        if (_cd.get("emplac_gratis") or {}).get("valor_ref"):
            _ben += _cd["emplac_gratis"]["valor_ref"]
        if (_cd.get("taxa_zero") or {}).get("economia_juros"):
            _ben += _cd["taxa_zero"]["economia_juros"]
        if _ben > 0:
            plano["beneficios_total"] = round(_ben)
        prox = _anunciante_proxima(e, st)
        # Round 25: an advertiser hundreds of km away is not "a
        # anunciante mais perto de você" in any useful sense (the
        # review found 1.591 km and 1.253 km cases). Past 300 km the
        # field stays out and the block shows only the announced UFs,
        # the same fallback used when no inferred city geocodes.
        if prox and prox["km"] <= 300:
            plano["anunciante_proxima"] = prox

    # B3 — "Oferta que pode te fazer mudar": at most 2 cars already in
    # the buyer's result set whose qualified offer (price, or taxa zero)
    # cuts the installment by >= R$ 150/month or >= 8% vs the plan car's
    # current installment. Hard requirements are the buyer's own, held
    # exactly as in _cabe_no_bolso (seats, 7 seats, fuel, PcD, gearbox,
    # work-pickup, no fleet versions for retail) — checked on the
    # cheapest version of each model, the one the "a partir de" price
    # buys. The representative is display data; ranking is untouched.
    # Round 25 adds the body-type discipline on top: pickups declared
    # => pickups only (hard), any other cross-category firing carries
    # an explicit "outra categoria" notice, and a zero financed base
    # reads as "cabe à vista com a sua entrada", never "parcela R$ 0".
    troca = []
    baseline = chosen["parc"] if chosen.get("n") else 0
    if baseline > 0:
        f = st["f"]
        n = int(f["prazo"] or 48)
        taxa = (f["taxa"] or 0) / 100
        E, emp, fees = fo["E"], fo["emplacamento"], f["tarifas"]
        comb = p.get("comb") or "indif"
        fuel_ok = {"diesel": lambda r: r.get("fuel") == "diesel",
                   "flex": lambda r: r.get("fuel") == "ice" and "flex" in (r.get("fuel_label") or "").lower()
                   and "só etanol" not in (r.get("version") or "").lower(),
                   "eletrificado": lambda r: r.get("fuel") in ("hev", "phev", "ev")}.get(comb)
        pessoas = p.get("pessoas") or 0
        work_pickup = (pricing.venda_direta(st) or p.get("uso") == "terra") \
            and any(b in ("picape", "picapem") for b in (p.get("corp") or []))
        # Round 25, fix 1 — body-type discipline. (a) A buyer who
        # declared pickup(s) gets pickups only: for them body type is
        # a HARD requirement, work use or not (the review's João case:
        # compact+midsize pickups declared, an electric SUV and a
        # hybrid SUV suggested). (b) Any other cross-category firing
        # must SAY it is another category — the honesty "Cabe no bolso"
        # has in its section text — via aviso_categoria; same-category
        # firings carry no notice, and a buyer who declared no body
        # type is under neither rule.
        corp = p.get("corp") or []
        pickup_declared = any(b in ("picape", "picapem") for b in corp)
        _CAT_LABEL = {"hatch": "hatch", "sedan": "sedã", "suv": "SUV compacto",
                      "suvm": "SUV médio", "suvg": "SUV grande",
                      "picape": "picape compacta", "picapem": "picape média",
                      "minivan": "minivan"}
        by_model: dict[tuple[str, str], list] = {}
        for r in recs:
            by_model.setdefault((r["brand"], r["model"]), []).append(r)
        items = []
        for (brand, model), rs in by_model.items():
            if (brand, model) == (car["brand"], car["model"]):
                continue
            e = reg.get((brand, model))
            if not e:
                continue
            tz = "taxa_zero" in _oferta_condicoes(e)
            preco_ok = e["preco_oferta"] if (e["desconto_pct"] or 0) > 0 else None
            if not preco_ok and not tz:
                continue
            rep = min(rs, key=lambda r: r["price"])
            if (rep.get("seats") or 0) < pessoas:
                continue
            if p.get("sete_lugares") and (rep.get("seats") or 0) < 7:
                continue
            if fuel_ok and not fuel_ok(rep):
                continue
            if p.get("pcd") and not (rep.get("pcd") or {}).get("elegivel"):
                continue
            if p.get("cambio") == "auto" and rep.get("trans") == "manual":
                continue
            if p.get("cambio") == "manual" and rep.get("trans") == "auto":
                continue
            if work_pickup and rep["body"] not in ("picape", "picapem"):
                continue
            if pickup_declared and rep["body"] not in ("picape", "picapem"):
                continue
            aviso_categoria = None
            if corp and rep["body"] not in corp:
                declarados = "/".join(_CAT_LABEL.get(b, b) for b in corp)
                aviso_categoria = (f"É de outra categoria — você declarou "
                                   f"{declarados}.")
            if not p.get("pcd") and pricing._is_fleet_version(pricing.car_by_id(rep["id"])):
                continue
            base = (preco_ok or rep["price"]) + emp - E
            # Round 25, fix 2 — a financed base of zero means the down
            # payment already covers the price: the truthful display
            # is "cabe à vista com a sua entrada", never a parcela that
            # "cai para R$ 0" (the review's Camila/Fernanda cases).
            # Math unchanged — text only, driven by base <= 0.
            a_vista = base <= 0
            if a_vista:
                parc = 0.0
            else:
                l = pricing.loan(base, 0.0 if tz else taxa, n, fees)
                if not l:
                    continue
                parc = l["parc"]
            economia = baseline - parc
            if not (economia >= 150 or (parc > 0 and parc <= baseline * 0.92)):
                continue
            na_regiao = (p.get("uf") or "").upper() in (e["ufs"] or [])
            onde = (f"em {', '.join(e['ufs'])}" if e["ufs"] else "no país")
            if a_vista and preco_ok:
                texto = (f"Anunciado a partir de {pricing._brl(preco_ok)} "
                         f"({onde}); a sua entrada de {pricing._brl(E)} cobre "
                         f"esse preço — ele cabe à vista, sem parcela.")
            elif a_vista:
                texto = (f"Taxa zero anunciada em {e['taxa_zero_lojas']} lojas "
                         f"({onde}); e a sua entrada de {pricing._brl(E)} já cobre "
                         f"o preço dele — cabe à vista, sem parcela.")
            elif preco_ok:
                texto = (f"Anunciado a partir de {pricing._brl(preco_ok)} "
                         f"({onde}); com a sua entrada em {n}x, a parcela cai de "
                         f"{pricing._brl(baseline)} para {pricing._brl(parc)}.")
            else:
                texto = (f"Taxa zero anunciada em {e['taxa_zero_lojas']} lojas "
                         f"({onde}); com a sua entrada em {n}x, a parcela cai de "
                         f"{pricing._brl(baseline)} para {pricing._brl(parc)}.")
            items.append({
                "id": rep["id"], "brand": brand, "model": model,
                "version": rep["version"], "preco_oferta": preco_ok,
                "taxa_zero": tz, "parcela_oferta": round(parc),
                "parcela_atual": round(baseline), "economia_mes": round(economia),
                "na_sua_regiao": na_regiao, "ufs": e["ufs"],
                "n_concessionarias": e["n_anunciantes"],
                "a_vista": a_vista, "aviso_categoria": aviso_categoria,
                "anuncio_url": e["anuncio_url"], "texto": texto})
        items.sort(key=lambda t: (not t["na_sua_regiao"], -t["economia_mes"]))
        troca = items[:2]

    if not por_carro and plano is None and not troca:
        return None
    return {"coletado_em": coletado, "por_carro": por_carro,
            "plano": plano, "troca": troca}


# Round 23 (F1): /api/simulate validated only the "u" block (via
# _used_from_state); p/f/c were merged raw, so a numeric string ("15000"),
# an explicit null in a defaulted field, an off-catalog body type or a
# malformed block reached the pricing code and surfaced as a 500. The
# checks below mirror exactly what the page sends (web/index.html
# payloadState): a field the API defaults is ABSENT when unanswered, so an
# explicit null there is an error (422 naming the field), while the fields
# that are null BY DESIGN (live-rate fields, "not informed" fuel prices,
# the insurance bonus...) keep accepting null. Unknown extra keys are
# ignored, as before.
_P_NUM = ("kmMes", "pessoas", "orc", "parcMax", "renda", "cash", "idade", "vd",
          "bonus", "bom_motorista_anos", "nfg_notas")
_P_STR = ("comprador", "regime", "cidade", "uf", "reg", "uso", "cambio", "comb", "preferencia")
_P_BOOL = ("sete_lugares", "pcd", "recarga", "garagem", "app")
_F_NUM = ("prazo", "tarifas", "descVista")
_F_NUM_NULL = ("desc", "taxa", "promo", "promoPrazo", "promoEnt", "cdi")
_C_NUM = ("kwh", "kwh_pub", "emplac", "anos", "seg", "assinatura")
_C_NUM_NULL = ("gas", "eta", "die", "ipva")


def _is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _check_num(block: dict, field: str, keys, allow_null: bool) -> None:
    for k in keys:
        if k not in block:
            continue
        v = block[k]
        if v is None and allow_null:
            continue
        if not _is_number(v):
            raise HTTPException(422, f"Campo inválido: {field}.{k} — esperado um número")


def _validate_simulate_state(state: dict) -> None:
    for block_name in ("p", "f", "c"):
        if block_name in state and not isinstance(state[block_name], dict):
            raise HTTPException(422, f"Campo inválido: {block_name} — esperado um objeto")
    p = state.get("p") or {}
    _check_num(p, "p", _P_NUM, allow_null=True)
    for k in _P_STR:
        if k in p and p[k] is not None and not isinstance(p[k], str):
            raise HTTPException(422, f"Campo inválido: p.{k} — esperado um texto")
    for k in _P_BOOL:
        if k in p and p[k] is not None and not isinstance(p[k], bool) and p[k] not in (0, 1):
            raise HTTPException(422, f"Campo inválido: p.{k} — esperado verdadeiro ou falso")
    if "pr" in p and p["pr"] is not None:
        if not isinstance(p["pr"], dict):
            raise HTTPException(422, "Campo inválido: p.pr — esperado um objeto")
        _check_num(p["pr"], "p.pr", tuple(p["pr"]), allow_null=True)
    if "corp" in p and p["corp"] is not None:
        if not isinstance(p["corp"], list) or any(not isinstance(x, str) or x not in pricing.BODY for x in p["corp"]):
            raise HTTPException(422, "Campo inválido: p.corp — tipos de carroceria fora do catálogo")
    f = state.get("f") or {}
    _check_num(f, "f", _F_NUM, allow_null=False)
    _check_num(f, "f", _F_NUM_NULL, allow_null=True)
    if "escolha" in f and f["escolha"] is not None and not isinstance(f["escolha"], str):
        raise HTTPException(422, "Campo inválido: f.escolha — esperado um texto")
    c = state.get("c") or {}
    _check_num(c, "c", _C_NUM, allow_null=False)
    _check_num(c, "c", _C_NUM_NULL, allow_null=True)


def _fuel_informed(v) -> bool:
    """A fuel price counts as informed only when it is a positive number;
    zero or less is the buyer not answering (round 23, F2)."""
    return _is_number(v) and v > 0


@app.post("/api/simulate")
def simulate(state: dict):
    _validate_simulate_state(state)
    st = _merge(copy.deepcopy(DEFAULT_STATE), state)
    p = st["p"]
    # Empty means "not answered yet": use the neutral default for computation only.
    # The form itself opens empty (web/index.html DEF); the ready-made example fills it.
    for k, default in (("uso", "misto"), ("cambio", "indif"), ("comb", "indif"),
                       ("comprador", "pf"), ("reg", "capital"), ("pessoas", 4),
                       ("kmMes", 1200), ("orc", 150000), ("cash", 0), ("idade", 38)):
        if not p.get(k):
            p[k] = default
    if st["p"]["uf"] not in IPVA:
        raise HTTPException(422, "UF inválida")
    fuel_uf = _fuel_uf().get("ufs", {}).get(st["p"]["uf"])
    precos_uf = None
    if fuel_uf:  # fuel prices the buyer did not change follow the state's ANP weekly average
        for k in ("gas", "eta", "die"):
            # Round 23 (F2): a price of zero or less counts as "not
            # informed", exactly like an empty field — a typed 0 used to
            # survive this far and divide by zero in pricing.fuel_cost.
            if not _fuel_informed(st["c"].get(k)) or st["c"][k] in (DEFAULT_PRICES[k], OLD_FUEL_DEFAULTS[k]):
                st["c"][k] = fuel_uf[k]
                ini, fim = fuel_uf["semana"].split(" a ")
                precos_uf = f"ANP, semana de {ini[8:10]}/{ini[5:7]} a {fim[8:10]}/{fim[5:7]}/{fim[:4]}"
    for k in ("gas", "eta", "die"):
        if not _fuel_informed(st["c"].get(k)):
            st["c"][k] = DEFAULT_PRICES[k]
    if st["p"].get("bonus") is None:  # no insurance history given: someone trading a car in usually has one, a first buyer does not;
        # a policy in a company's name starts without bonus: insurers seldom move an individual's bonus to a CNPJ
        st["p"]["bonus"] = 0 if pricing.is_pj(st) else 3 if st["u"].get("tem") else 0
    pre_used = _used_from_state(st)  # the used car's value goes into the down payment that every car's installment is estimated with
    _canal = _trade_channel(pre_used, st)
    st["_trade_net"] = pre_used["channels"][_canal]["net"] if pre_used and _canal else 0.0
    recs = pricing.recommend({**st, "_vd_all": True, "f": {**st["f"], "taxa": rates.base_rate(st)}})
    # Round 19, item 6 — the tier rule runs before anything reads recs[0], so
    # the chosen car, the finance block and every note treat the promoted car
    # as #1 consistently. It fires only on a large tier gap (see _tier_promote).
    faixa_orcamento = _tier_promote(recs, st, state)
    # Round 22: the plan is detailed for the car the buyer is viewing
    # (planoCar, set by "Ver o X") when there is one, else the deliberately
    # chosen car ("car"), else the ranking's #1. Only "car" anchors (see
    # _anchor below, which reads the raw request): viewing a car must never
    # present it as chosen. With no planoCar in the request this line is
    # exactly the pre-round-22 behavior.
    car = pricing.car_by_id(st.get("planoCar")) or pricing.car_by_id(st["car"]) or pricing.car_by_id(recs[0]["id"])
    st["car"] = car["id"]
    st["_vd_car"] = car["id"]  # a direct-sale discount the company was quoted applies to this version only, never to the ranking
    f_user = copy.deepcopy(st["f"])
    rate_info = rates.apply_effective(st, car)
    used = _used_from_state(st)
    _canal = _trade_channel(used, st)
    trade_net = used["channels"][_canal]["net"] if used and _canal else 0.0
    if used and _canal:
        used["chosen"] = _canal
    fo = pricing.fin_options(car, st, trade_net)
    chosen = fo.pop("_chosen")
    # Round 41 (Breno's decision, 2026-12-23): with the plan anchored on the
    # trade-in, the private-sale scenario is ALWAYS computed alongside when
    # there is a valued trade-in whose plan is not already the private-sale
    # one — transparency, not a second plan: the private net (already net of
    # the round-41 realization factor, sale costs, outstanding loan and
    # debts) and its consequence for THIS plan's chosen payment option, at
    # the same modality and term. When the private money would close the
    # plan cash, the consequence is the cash outcome instead of an
    # installment. No scenario when the private channel is not applicable
    # (offer-only valuation): never an invented number.
    cenario_particular = None
    if used and _canal and _canal != "private_sale" and not used.get("unvalued"):
        _priv = (used.get("channels") or {}).get("private_sale") or {}
        if _priv and not _priv.get("na"):
            _fo_priv = pricing.fin_options(car, st, float(_priv["net"]))
            _same = next((o for o in _fo_priv["options"] if o["id"] == chosen["id"]), None)
            _financed = bool(chosen["n"]) and bool(_same and _same.get("n"))
            cenario_particular = {
                "liquido": round(float(_priv["net"])),
                "diferenca_vs_troca": round(float(_priv["net"]) - trade_net),
                "modalidade": chosen["id"], "prazo": chosen["n"],
                "parcela": round(_same["parc"]) if _financed else None,
                "fecha_a_vista": not _financed,
                "sobra_a_vista": (round(_fo_priv["E"] - _fo_priv["P"] - _fo_priv["emplacamento"])
                                  if not _financed else None),
            }
    a = pricing.annual_costs(car, st)
    P = fo["P"]
    ins = pricing.insurance(car, pricing.market_price(car, st), st["p"])  # insurers price on FIPE, not on the invoice
    monthly = {"parc": chosen["parc"] if chosen["n"] else 0, "ins": a["ins"] / 12, "ipva": a["ipva"] / 12,
               "fuel": a["fuel"] / 12, "service": a["service"] / 12}
    monthly["total"] = sum(monthly.values())
    t = pricing.tco(car, st, trade_net)
    pick = [x for x in (st.get("comparar") or []) if pricing.car_by_id(x) and x != car["id"]][:3]
    seen_m = {(car["brand"], car["model"])}
    best_per_model = []
    for r in recs:  # the best version of each other model, like the list of cars
        if (r["brand"], r["model"]) not in seen_m and (not st["p"].get("corp") or r["body"] in st["p"]["corp"]):
            seen_m.add((r["brand"], r["model"]))
            best_per_model.append(r["id"])
    compare = [car["id"]] + (pick or best_per_model[:3])
    tco_cmp = [_tco_for(pricing.car_by_id(cid), st, f_user, trade_net) for cid in compare]
    quotes = st["q"] or _seed_quotes(car, st, used)
    rec_car = next(r for r in recs if r["id"] == car["id"])
    # the chosen car's card shows the plan's own numbers (the payment the buyer picked)
    rec_car.update(parc_est=monthly["parc"], bolso_mes=monthly["total"])
    # the chosen car's card always carries its discount warning (round 15, item 1):
    # the ranking is computed before the car is chosen, so vd_card could not know it yet.
    rec_car["vd"] = pricing.vd_card(car, {**st, "car": car["id"]})
    sub = subscribe.options(car, st, trade_net, P)
    if st["p"].get("app"):  # subscription contracts usually forbid paid passenger transport: rental for drivers is the path
        sub["aviso_app"] = ("Contratos de carro por assinatura costumam proibir uso em aplicativo. Para rodar no app, "
                            "compare com o aluguel para motorista logo abaixo.")
    limits = {r["id"]: _sub_limit(pricing.car_by_id(r["id"]), st, f_user, trade_net) for r in recs[:6]}
    limits[car["id"]] = sub["limite_mensal"]
    # the buy-vs-subscribe comparison belongs on the main screen, not only after tapping
    # the car: each of the top 6 cards carries its official fee (when one is published)
    # and the break-even limit, so the verdict is visible in the list itself.
    km_user = float(st["p"].get("kmMes") or 0)
    for r in recs[:6]:
        fees = subscribe.official_fees(pricing.car_by_id(r["id"]))
        fee = fees[0] if fees else None
        mensalidade = None
        if fee:
            mensalidade = fee["mensalidade"]
            if fee.get("km_mes") and km_user > fee["km_mes"]:  # same allowance math as options()
                mensalidade += (km_user - fee["km_mes"]) * (fee.get("km_excedente") or 0.6)
        lim = limits.get(r["id"])
        r["assinatura"] = {"mensalidade": mensalidade, "programa": fee["programa"] if fee else None,
                           "franquia_km": fee.get("km_mes") if fee else None,
                           "limite": lim, "oficial": bool(fee),
                           # Round 19, item 2 — without an official fee the card
                           # shows the ESTIMATE (national price x ESTIMATE_RATE,
                           # the same formula subscribe.options() uses), labelled
                           # as an estimate with no official quote — never as a
                           # price. Lucas's Peugeot 208 has no official quote in
                           # either published source (Unidas Livre / VW Sign&Drive).
                           "estimativa_mensalidade": (None if fee else round(
                               buy.national_price(pricing.car_by_id(r["id"]))["preco"] * subscribe.ESTIMATE_RATE)),
                           "veredito": ("assinar" if fee and lim and mensalidade <= lim else
                                        "comprar" if fee and lim else None)}
    # Round 15, item 7 (option b) — surface the best subscription in the ranking instead of
    # boosting the score: the buyer asked about a car, not about reordering the list, and the
    # `interesses` signal never reaches simulate (it is only sent on the order), so a boost
    # keyed on it would be dead code. Among the top 6 with an official fee and an "assinar"
    # verdict, the biggest (limit − fee) saving wins; None when no official fee exists.
    melhor_assinatura = None
    _cands = [(i, r) for i, r in enumerate(recs[:6])
              if (r.get("assinatura") or {}).get("oficial") and (r.get("assinatura") or {}).get("veredito") == "assinar"]
    if _cands:
        _i, _r = max(_cands, key=lambda t: ((t[1]["assinatura"]["limite"] or 0) - (t[1]["assinatura"]["mensalidade"] or 0)))
        _a = _r["assinatura"]
        _eco = (_a["limite"] or 0) - (_a["mensalidade"] or 0)
        melhor_assinatura = {
            "carro": {"id": _r["id"], "nome": f"{_r['brand']} {_r['model']} {_r['version']}", "posicao": _i + 1},
            "programa": _a["programa"], "mensalidade": _a["mensalidade"], "limite_mensal": _a["limite"],
            "economia_mes": _eco, "veredito": "assinar",
            "texto": (f"A melhor assinatura da sua lista é o {_r['brand']} {_r['model']} {_r['version']} "
                      f"({_i + 1}º lugar): {_a['programa']} por {pricing._brl(_a['mensalidade'])}/mês, "
                      f"{pricing._brl(_eco)} por mês abaixo do que comprar esse carro custaria.")}
    # Round 15, item 6b — the #1 rule, stated in the response: when the top car only fits the
    # installment limit on a longer term, say which term it needs, and name the best car that does
    # fit the chosen term (within 10 points of the top — beyond that, promoting it would mean
    # recommending a much worse match just for the term). Round 18, item 9 removed the .90 cut
    # that used to let a near-tie 48x-fitting car pass the top car on score, so the top car now
    # keeps its score and this note also covers the cases where a near-tie car fits 48x
    # (Anderson, Rafael) — the note names it instead of promoting it.
    prazo_primeiro = None
    _cur_n = int(st["f"].get("prazo") or 48)
    _lim = st["p"].get("parcMax") or 0
    _top = recs[0] if recs else None
    if _top and _lim and (_top.get("parc_est") or 0) > _lim:
        _pc = _top.get("prazo_cabe")
        if _pc is None or _pc > _cur_n:  # no term fits, or only a longer one does
            _best48 = next((r for r in recs if (r.get("prazo_cabe") or 99) <= _cur_n
                            and r["score"] >= _top["score"] - 10), None)
            if _pc is None:
                _termo = (f"não cabe no seu limite de {pricing._brl(_lim)} nem em 72x "
                          f"({pricing._brl(_top.get('parc_72x') or 0)})")
            else:
                _termo = (f"só cabe no seu limite de {pricing._brl(_lim)} em {_pc}x "
                          f"({pricing._brl(_top.get('parc_prazo_cabe') or 0)})")
            prazo_primeiro = {
                "prazo": _pc, "parcela": _top.get("parc_prazo_cabe"),
                "parcela_prazo_atual": _top.get("parc_est"), "prazo_atual": _cur_n,
                "melhor_48x": ({"id": _best48["id"], "nome": f"{_best48['brand']} {_best48['model']} {_best48['version']}",
                                "nota": _best48["score"]} if _best48 else None),
                "texto": (f"O primeiro da lista, o {_top['brand']} {_top['model']} {_top['version']}, {_termo}; "
                          f"em {_cur_n}x a parcela é {pricing._brl(_top.get('parc_est') or 0)}. "
                          + (f"O melhor que cabe em {_cur_n}x é o {_best48['brand']} {_best48['model']} "
                             f"{_best48['version']} (nota {_best48['score']})." if _best48 else
                             f"Nenhum carro próximo do topo cabe em {_cur_n}x: por isso o primeiro da lista é o "
                             f"que cabe em {(_pc or 72)}x." if _pc else
                             f"Nenhum carro próximo do topo cabe em {_cur_n}x."))}
    # Round 15, item 6a — the Comfort gain, for the best Comfort-eligible car in the ranking
    # (the chosen car is often not Comfort-eligible: Anderson's #1 HB20 Platinum is not).
    _comfort_rec = next((r for r in recs if any("Aceito no Uber Comfort" in s for s in (r.get("selos") or []))), None)
    comfort = rental.comfort_gain(pricing.car_by_id(_comfort_rec["id"]), st) if _comfort_rec else None
    # Round 19, item 3 — "Cabe no bolso": read-only over the final ranking
    # (after the tier promotion), computed before the anchor so the response
    # carries both; it never reorders or rescores anything.
    cabe_no_bolso = _cabe_no_bolso(recs, st)
    # Round 16, item 11 — the preferred-product anchor: read-only over the ranked
    # recs (never reorders or rescores them). state["car"] is the car the buyer
    # explicitly named in this request, if any (None in the persona runs).
    ancora = _anchor(recs, st, state.get("car"))
    alternativas = _anchor_alternatives(recs, ancora, st)
    # Round 20, item 3 — the rede block is built after the ranking and the
    # anchor so the Google Places fallback for the nearest dealer is bounded
    # to the brands in this buyer's result set (the shortlist, the chosen
    # car, the anchor) — the same bound pricing.recommend applied to the
    # score, and its places_cache answers are reused here.
    _places_brands = {r["brand"] for r in recs[:15]} | {car["brand"]}
    if ancora:
        _places_brands.add(ancora["brand"])
    rede = _rede(st, _places_brands)
    # Round 24 — qualified dealer offers: computed last, from the
    # precomputed registry only; display data that changes nothing above.
    ofertas = _ofertas_display(recs, ancora, car, st, fo, chosen, a["ipva"])
    return {
        "as_of": AS_OF, "state": {"car": car["id"], "q": quotes},
        "recs": recs, "car": {**car, **{k: rec_car[k] for k in ("score", "why", "warn", "consumption", "fuel_label", "body_label", "own_month", "pcd")}},
        "ancora": ancora, "alternativas": alternativas,
        "ofertas": ofertas,
        "documentacao": _documentacao(st["p"]["uf"]),
        "faixa_orcamento": faixa_orcamento, "cabe_no_bolso": cabe_no_bolso,
        "prazo_primeiro": prazo_primeiro, "comfort": comfort,
        "frete": pricing.freight_estimate(car, st),
        "alternativa": pricing.cheaper_alike(recs, car["id"], (st.get("u") or {}).get("family_id") if (st.get("u") or {}).get("tem") else None),
        "destravar": insights.unlock(recs, st, st["_trade_net"]),
        "prazos": insights.terms(car, st, trade_net, chosen),
        "seminovo": insights.used_instead(car, {**st, "_trade_net": trade_net}),
        "cambio_dica": insights.gearbox_hint(car, st, recs),
        "referencias": _refs(car, st),
        "rede": rede,
        "comprar_sp": _comprar_sp(car, st, rede, recs),
        "melhor_assinatura": melhor_assinatura,
        "versoes": insights.versions(car, st, recs),
        "viagem": insights.trip(car, st),
        "avaliacoes_na_base": sum(1 for r in recs if r.get("reputation")),
        "limite_assinatura": limits,
        "cnpj": _pj_summary(car, st, sub, trade_net),
        "ipva_rs": pricing.ipva_rs_info(st, car),
        "pcd_guia": _pcd_guia(st),
        "aluguel_app": rental.compare(car, st),
        "used": used,
        "finance": {**fo, "options": [_clean(o) for o in fo["options"]], "installment_share_income": monthly["parc"] / st["p"]["renda"] if st["p"]["renda"] else None,
                    "cenario_particular": cenario_particular},
        "costs": {"monthly": monthly, "insurance": {**ins, "quote": st["c"]["seg"] or None}, "fuel": pricing.fuel_cost(car, st["p"], st["c"]),
                  "precos_uf": precos_uf, "precos": {k: st["c"][k] for k in ("gas", "eta", "die")},
                  "ipva_rate": pricing.ipva_rate(st, car), "ipva_regra": pricing.ipva_info(st, car)["regra"], "ipva_depois": pricing.ipva_year(st, car, 2) if pricing.ipva_year(st, car, 2) != pricing.ipva_year(st, car, 1) else None, "tco": t, "tco_compare": tco_cmp, "subscription_monthly": sub["mensalidade"]},
        "quotes": pricing.rank_quotes(quotes, st, used),
        "rates": {**rate_info, "effective": {k: st["f"][k] for k in ("taxa", "cdi", "promo", "promoEnt", "promoPrazo")}},
        "buy": buy.options(car),
        "subscribe": sub,
        "energy": energy.charging_options(car, st),
    }


DOCS_VD = {
    "cnpj": ["Cartão CNPJ (situação ativa)", "Contrato social ou última alteração consolidada", "RG/CNH e CPF do sócio que assina",
             "Comprovante de endereço da empresa", "Algumas montadoras pedem CNPJ aberto há 6 a 12 meses e atividade (CNAE) compatível",
             "A nota fiscal sai da montadora em nome da empresa; o pagamento vai para a montadora, não para a loja"],
    "mei": ["Certificado do MEI (CCMEI) e cartão CNPJ ativos", "RG/CNH e CPF do titular", "Comprovante de endereço",
            "Muitas montadoras pedem MEI aberto há pelo menos 12 meses", "No financiamento, o banco olha o faturamento do MEI e costuma pedir o CPF como garantia",
            "O carro vira patrimônio do MEI, que responde pelas dívidas do negócio"],
    "rural": ["Inscrição estadual de produtor rural ativa (ou cadastro de produtor do seu estado)", "Notas fiscais de produtor recentes",
              "RG/CNH e CPF", "Comprovante de endereço da propriedade",
              "CCIR ou ITR do imóvel (ou contrato de arrendamento/parceria, se a terra não for sua)",
              "No Paraná, o cadastro de produtor (CAD/PRO) em dia"],
}


@functools.lru_cache(maxsize=1)
def _fuel_uf():
    try:
        return json.loads((ROOT / "data" / "fuel_prices_uf.json").read_text())
    except Exception:
        return {}


def _scenario(car, st, trade_net):
    fo = pricing.fin_options(car, st, trade_net)
    o = fo["_chosen"]
    a = pricing.annual_costs(car, st)
    bolso = (o["parc"] if o["n"] else 0) + (a["ins"] + a["ipva"] + a["fuel"] + a["service"]) / 12
    return {"preco": fo["P"], "pagamento": o["name"], "parcela": o["parc"] if o["n"] else 0, "n": o["n"], "bolso_mes": bolso,
            "seguro_ano": a["ins"], "ipva_ano": a["ipva"], "custo_mes": pricing.own_cost_month(car, st)}


def _vs_cpf(car, st, trade_net):
    """The same car bought in the buyer's own name: no direct-sale discount, individual insurance bonus, individual taxes."""
    pf = copy.deepcopy(st)
    pf["p"].update(comprador="pf", vd=0, bonus=3 if st["u"].get("tem") else 0)
    pf.pop("_vd_car", None)
    pf["_cdi_tax"] = pricing.cdi_tax(st)  # the same money earns the same: only price, insurance and taxes change
    me = _scenario(car, st, trade_net)
    pf["f"] = {**pf["f"], "escolha": pricing.fin_options(car, st, trade_net)["chosen"]}  # and it is paid the same way
    other = _scenario(car, pf, trade_net)
    return {"cnpj": me, "cpf": other, "economia_mes": other["custo_mes"] - me["custo_mes"],
            "disponivel": float(trade_net or 0) + float(st["p"].get("cash") or 0), "emplac": float(st["c"].get("emplac") or 0),
            "economia_total": (other["custo_mes"] - me["custo_mes"]) * 12 * int(st["c"].get("anos") or 4)}


def _pcd_guia(st):
    """The PcD process guide in the /api/simulate payload (round 15, item 2): the same steps
    web/index.html renders (oPcdGuia) — pricing.PCD_GUIA_PASSOS is the single source of truth
    for the texts. The MG step only applies in MG. None when the buyer is not PcD."""
    if not (st.get("p") or {}).get("pcd"):
        return None
    uf = (st.get("p") or {}).get("uf")
    return {"passos": [s for s in pricing.PCD_GUIA_PASSOS if not s.get("so_uf") or s["so_uf"] == uf],
            "nota": pricing.PCD_GUIA_NOTA}


def _rede(st, places_brands=()):
    """Dealer network of every brand in the catalog, for the buyer's state and city.
    places_brands (round 20, item 3): the brands in this buyer's result set —
    only they may fall back to Google Places for the nearest dealer."""
    from . import extras
    return extras.network_all(sorted({c["brand"] for c in pricing.catalog()}), st["p"].get("uf"), st["p"].get("cidade"),
                              places_brands=places_brands)


def _comprar_sp(car, st, rede, recs):
    """Buy in SP and bring it home (round 15, item 4): the catalog price is a national list
    price, so there is no price saving in SP — the SP total is the same price plus the freight
    to the buyer's state. Worth it only for stock/availability (or a dealer discount there,
    not priced here). None in SP itself, or when the freight to the buyer's state is unknown."""
    from .buy import national_price
    uf = (st.get("p") or {}).get("uf") or ""
    if uf.upper() == "SP":
        return None
    frete = pricing.freight_estimate(car, st)
    if not frete:
        return None
    base = national_price(car)["preco"]
    marcas = []
    for r in recs[:6]:  # the brands the buyer is actually choosing among
        if any(m["marca"] == r["brand"] for m in marcas):
            continue
        n = (rede or {}).get(r["brand"]) or {}
        uf_n = n.get("uf") or {}
        marcas.append({"marca": r["brand"], "pontos_uf": uf_n.get("pontos"), "na_cidade": uf_n.get("na_cidade"),
                       "cidades": uf_n.get("cidades")})
    cidade = st["p"].get("cidade") or uf.upper()
    return {"uf": uf.upper(), "cidade": cidade, "preco_tabela": base, "frete_sp": frete["valor"],
            "regiao": frete["regiao"], "total_sp": base + frete["valor"], "diferenca": frete["valor"],
            "local": marcas, "estimativa": True,
            "texto": (f"Comprar em SP não sai mais barato no preço: o preço de tabela é nacional "
                      f"({pricing._brl(base)}). Comprando em SP e trazendo para {cidade}, soma o frete "
                      f"estimado de {pricing._brl(frete['valor'])}: total {pricing._brl(base + frete['valor'])}, "
                      f"{pricing._brl(frete['valor'])} a mais que comprar na sua região."),
            "nota": ((frete.get("nota") or "") + " Vale a pena só se não houver estoque ou a versão na sua "
                     "região — ou se a loja de SP der um desconto, que não está nesta conta. Confirme o frete "
                     "e a disponibilidade com a concessionária antes de fechar.")}


def _refs(car, st):
    from . import extras
    buyer = st["p"].get("comprador")
    buyer = "produtor" if buyer == "rural" else ("mei" if st["p"].get("regime") == "mei" else buyer)
    rm = extras.resale(car)
    st_ = car.get("dep_study")
    if st_:  # show the study the resale math actually uses
        rm = {"retencao_pct": st_["ret"] * 100, "meses": int(st_["months"]), "sobre_novo": True, "fonte": st_["fonte"], "data": None,
              "ano_modelo": None, "nota": st_["nome"], "na_conta": True}
    elif not rm:
        rm = extras.brand_resale(car)
    return {"garantia": extras.warranty(car), "revisoes": extras.revisions(car), "revenda_medida": rm,
            "carga": extras.payload(car), "seguranca_gemeo": extras.safety_twin(car),
            "desconto_vd": extras.vd_range(car, buyer) if buyer in ("cnpj", "mei", "produtor") else None}


def _pj_summary(car, st, sub, trade_net=0.0):
    """What buying through the company changes, in plain terms. None for an individual buyer."""
    if not pricing.venda_direta(st):
        return None
    rural = st["p"].get("comprador") == "rural"
    reg = "rural" if rural else (pricing.norm_regime(st) or "simples")
    vd = pricing.vd_pct(car, st)  # the % actually applied to this car (typed, capped at the documented max, or documented when blank)
    from .buy import national_price
    base = national_price(car)["preco"]
    tax = sub["comparacao"].get("impostos")
    avisos = ["Venda direta: o carro fica no nome do comprador por pelo menos 12 meses; vender antes pode gerar cobrança de ICMS (Convênio ICMS 64/2006).",
              "O carro precisa ser usado na atividade; algumas montadoras reduzem a garantia na venda direta.",
              "Seguro e IPVA no nome da empresa podem custar diferente; cote no CNPJ." if not rural else
              "Produtor rural: a montadora pede inscrição estadual de produtor e comprovante da atividade; algumas exigem a inscrição ativa há um tempo mínimo (muitas vezes 12 meses). Confirme antes de pedir."]
    if reg == "presumido":
        avisos.insert(0, "No Lucro Presumido o imposto é calculado sobre o faturamento: o carro não abate IRPJ nem CSLL. "
                         "Na venda do carro há imposto sobre o ganho: preço de venda menos o custo já depreciado (20% ao ano), "
                         "com IRPJ de 15% e CSLL de 9% (mais 10% de adicional se o lucro do trimestre passar de R$ 60 mil)"
                         + (f". Para este carro, cerca de {pricing._brl(sub['comparacao']['imposto_venda_presumido'])} na revenda, já contados no custo para ter"
                            if (sub.get("comparacao") or {}).get("imposto_venda_presumido") else "")
                         + ". Confirme com o contador.")
    if reg == "real":
        avisos.insert(0, "Carro usado por sócio ou diretor só abate imposto se tiver relação com a atividade da empresa; "
                         "fora disso a despesa é indedutível e pode ser tratada como remuneração do sócio (Lei 9.249/1995, art. 13). Confirme com o contador.")
        if tax:  # the quantified benefit: depreciation (20%/year) + running costs + interest, minus the tax on the sale gain
            anos = int(st["c"].get("anos") or 4)
            avisos.insert(1, f"Com este carro a empresa deixa de pagar cerca de {pricing._brl(tax['economia_compra'])} de IR/CSLL "
                             f"em {anos} anos ({pricing._brl(tax['economia_compra'] / (12 * anos))}/mês, estimativa): depreciação de 20% ao ano "
                             "mais IPVA, seguro, revisões, energia e juros, menos o imposto sobre o ganho na venda. O valor já está "
                             "descontado no custo para ter e na comparação com o CPF.")
    if not rural:
        avisos.append("Financiamento no CNPJ: o IOF é o mesmo da pessoa física desde o Decreto 12.499/2025 (0,0082% ao dia + 0,38%). "
                      "No leasing não há IOF" + (", e no Lucro Real as parcelas abatem do lucro (mas a empresa não deprecia o carro)" if reg == "real" else "") + "; peça as duas cotações ao banco.")
    if rural:
        avisos.append("Na pessoa física, o produtor pode lançar o veículo usado na atividade no livro-caixa da atividade rural; o app não calcula esse efeito.")
    if not rural:
        avisos.append("Uso pessoal: o carro " + ("do MEI pode ser usado pelo titular" if reg == "mei" else "da empresa pode ser usado pelo sócio") + " fora do expediente, mas o que for pessoal não abate "
                      "imposto e multas vão para o CNPJ, que indica quem dirigia. Combine as regras com o contador.")
        if reg != "mei":
            avisos.append("Se o seu carro atual está no seu CPF, o dinheiro da venda entra na empresa como aporte do sócio; registre na contabilidade.")
        else:
            avisos.append("MEI: o carro fica no CNPJ, mas o MEI não abate depreciação nem despesas do imposto (que é fixo no DAS); "
                          "a vantagem é o desconto de venda direta. O teto de faturamento é R$ 81 mil em 2026 e sobe para R$ 110 mil em 2027 "
                          "e R$ 140 mil a partir de 2028 (Lei Complementar 238/2026).")
            renda = float(st["p"].get("renda") or 0)
            if renda * 12 > 110000:
                avisos.append(f"Atenção: a renda informada ({pricing._brl(renda)}/mês) dá {pricing._brl(renda * 12)} por ano, acima do teto do MEI "
                              "de 2027 (R$ 110 mil; R$ 140 mil a partir de 2028). Se o faturamento bruto passar do teto, a empresa sai do MEI; confira com o contador.")
            f_parc = pricing.fin_options(car, st, trade_net)
            o = next((x for x in f_parc["options"] if x["id"] == f_parc["chosen"]), None)
            if o and o.get("n"):
                avisos.append(f"O banco analisa o crédito pelo faturamento do MEI: a parcela de {pricing._brl(o['parc'])} é "
                              f"{o['parc'] / (110000 / 12):.0%} do teto mensal do MEI em 2027 (cerca de R$ 9.170). Na venda direta, o financiamento é feito no CNPJ, "
                              "e o banco costuma pedir o seu CPF como garantia.".replace(".", ",", 0))
        avisos.append("Leasing na venda direta: a nota sai em nome do banco (arrendador). Confirme com a concessionária e o banco que o desconto "
                      "de venda direta vale nessa modalidade antes de assinar.")
    frota = None
    limite = (sub or {}).get("limite_mensal")
    if limite:  # round 15, item 8 — no published per-model fleet-rental rate exists (locadoras
        # only quote by CNPJ, term and km), so the block is the break-even fee: the same limit
        # as the subscription comparison, on the same assumptions (contract, no down payment,
        # no resale at the end). Renting beats buying when the fleet fee stays below it.
        frota = {"limite_mensal": limite, "prazo_contrato_meses": (sub or {}).get("prazo_contrato"),
                 "estimativa": True,
                 "texto": (f"Alugar este carro para a frota sai mais barato que comprar se a mensalidade ficar abaixo de "
                           f"{pricing._brl(limite)}/mês — mesmo teto da comparação com assinatura, nas mesmas premissas "
                           f"(contrato de {(sub or {}).get('prazo_contrato') or 24} meses, sem entrada, sem revenda no fim)."),
                 "nota": ("Estimativa: nenhum preço publicado de locação de frota por modelo foi encontrado — locadoras e "
                          "frotistas só cotam por CNPJ, prazo e km. Use este teto para pedir a cotação (Localiza, Unidas, "
                          "Movida e a frota da montadora) e compare com a mensalidade ofertada. A mensalidade de locação, "
                          "como a de assinatura, é despesa operacional da empresa.")}
    return {"regime": reg, "regime_nome": "Produtor rural" if rural else pricing.PJ_REGIMES.get(reg, reg), "rural": rural,
            "rotulo": "Venda direta ao produtor rural" if rural else ("Venda direta ao MEI" if reg == "mei" else "Venda direta ao CNPJ"),
            "documentos": DOCS_VD["rural" if rural else ("mei" if reg == "mei" else "cnpj")],
            "vs_cpf": _vs_cpf(car, st, trade_net),
            "credito_rural": ("Produtor rural pode ter crédito mais barato que o CDC: cooperativas de crédito (Sicredi, Cresol), linhas rurais "
                              "dos bancos e o Pronaf Mais Alimentos para quem tem CAF, às vezes com parcela anual na safra. "
                              "Se tiver uma proposta, informe a taxa em Pagamento > Ajustar taxas.") if rural else None, "desconto_pct": vd,
            "desconto_valor": base * vd / 100, "preco_base": base, "lucro_real": reg == "real", "impostos": tax,
            "economia_imposto_mes": (tax["economia_compra"] / (12 * int(st["c"].get("anos") or 4))) if tax else None,
            "desconto_aplicado": pricing.vd_detail(car, st),
            "frota": frota,
            "avisos": avisos}


def _sub_limit(c, st, f_user, trade_net):
    """Break-even subscription fee for another car, financed on its own brand's conditions."""
    s = copy.deepcopy(st)
    s["car"], s["f"], s["_vd_all"] = c["id"], copy.deepcopy(f_user), True
    rates.apply_effective(s, c)
    return pricing.subscribe_break_even(c, s, trade_net)


def _tco_for(c, st, f_user, trade_net):
    """Each compared car is financed on its own brand's conditions (campaign or captive bank), with the same direct-sale
    discount as the chosen one, so a company compares like with like."""
    s = copy.deepcopy(st)
    s["car"], s["f"], s["_vd_all"] = c["id"], copy.deepcopy(f_user), True
    rates.apply_effective(s, c)
    return {"id": c["id"], "name": f"{c['brand']} {c['model']}", "version": c["version"], **pricing.tco(c, s, trade_net),
            "custo_ter_mes": pricing.own_cost_month(c, s), "preco": pricing.neg_price(c, s)}


@app.get("/api/entrada-sugerida")
def entrada_sugerida(preco: float | None = None, parcela: float | None = None,
                     prazo: int | None = Query(None, ge=1, le=96)):
    """Round 22, item 4 — input-time down-payment suggestion for the wizard's
    Orçamento step: the buyer typed the monthly amount (parcela máxima) but
    not the entrada. The rate is the app's reference financing rate — the
    same chain base_rate follows without a session (published 0 km retail
    reference, else the Banco Central market average) — and the term is the
    buyer's picked term or the standard 48. entrada is null when there is
    no reference price or no monthly amount to work from: the page shows
    no suggestion rather than inventing one."""
    n = prazo if prazo and prazo > 0 else 48
    taxa = rates.base_rate({"f": {}})
    ent = pricing.entrada_sugerida(preco, parcela, n, taxa)
    if ent is None:
        # Round 23 (F8): a non-finite preco/parcela (inf/nan in the query
        # string) yields no suggestion — and must not be echoed back either,
        # or the non-finite value breaks the JSON response itself.
        preco = preco if preco is not None and math.isfinite(preco) else None
        parcela = parcela if parcela is not None and math.isfinite(parcela) else None
    return {"entrada": ent, "preco": preco, "parcela": parcela, "prazo": n, "taxa": taxa}


@app.get("/api/rates")
def market_rates(brand: str | None = None):
    """Live financing conditions: Banco Central weekly averages by bank, market average, Selic, active campaigns."""
    snap = rates.snapshot()
    banks = snap["banks"] if not brand else [b for b in snap["banks"] if brand in b["brands"] or b["kind"] == "varejo"]
    return {**snap, "banks": banks, "campaigns": [p for p in rates.promotions() if not brand or p["brand"] == brand]}


# ---------------- admin ingestion ----------------
def _auth(token):
    if not ADMIN_TOKEN or token != ADMIN_TOKEN:
        raise HTTPException(403, "Admin desativado ou token inválido")


# ---------------- background jobs ----------------
_JOB_LOCKS: dict[str, threading.Lock] = {}


def _run_background(job: str, target, *args, **kwargs) -> bool:
    """Start a background job unless it is already running. Returns False
    (and starts nothing) when the job is in flight: a double-click or a
    manual trigger overlapping the scheduled Cron must not double-pay API
    costs or contend for the SQLite writer."""
    lock = _JOB_LOCKS.setdefault(job, threading.Lock())
    if not lock.acquire(blocking=False):
        return False

    def _wrapped():
        try:
            target(*args, **kwargs)
        finally:
            lock.release()

    threading.Thread(target=_wrapped, daemon=True).start()
    return True


@app.get("/api/offers")
def current_offers(brand: str | None = None):
    """Approved, unexpired offers from automaker and bank sites (weekly crawl) plus manual campaigns."""
    from .offers import store as offers_store
    return {"offers": offers_store.live_offers(brand=brand), "financing_campaigns": [p for p in rates.promotions() if not brand or p["brand"] == brand],
            "retail_0km_reference": offers_store.retail_0km_reference()}


@app.get("/api/admin/offers")
def admin_offers(status: str = "needs_review", x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from .offers import store as offers_store
    offers_store.init()
    with db.session() as con:
        offers = [dict(r) for r in con.execute("SELECT * FROM offers WHERE status=? ORDER BY brand, last_seen DESC", (status,))]
        bank = [dict(r) for r in con.execute("SELECT * FROM bank_rates WHERE status=? ORDER BY bank", (status,))]
        runs = [dict(r) for r in con.execute("SELECT * FROM crawl_runs ORDER BY id DESC LIMIT 60")]
    return {"offers": offers, "bank_rates": bank, "recent_runs": runs}


class Review(BaseModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(default="admin", max_length=60)


@app.post("/api/admin/offers/{kind}/{item_id}/review")
def admin_review(kind: Literal["offer", "bank_rate"], item_id: int, x: Review, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    table = "offers" if kind == "offer" else "bank_rates"
    with db.session() as con:
        extra = ", reviewed_by=?" if table == "offers" else ""
        args = (x.decision, x.reviewer, item_id) if extra else (x.decision, item_id)
        n = con.execute(f"UPDATE {table} SET status=?{extra} WHERE id=?", args).rowcount
    if not n:
        raise HTTPException(404, "Item não encontrado")
    return {"id": item_id, "status": x.decision}


@app.post("/api/admin/listings/collect")
def admin_listings_collect(families: str | None = None, condition: str | None = None,
                           year_min: int | None = None, year_max: int | None = None,
                           x_admin_token: str = Header("")):
    """Starts the daily listings collection in the background (same job the Railway Cron runs
    with `python -m scripts.collect_listings`). The scheduled job itself is the Cron, not a
    thread in this service, so it never runs twice on scaled replicas.

    `families` is an optional comma-separated list of family ids for a targeted
    re-run (e.g. just the families a fix touched, instead of paying for a full
    collection); without it the run covers every family.

    `condition=new` runs the 0 km mode instead: only new-car ads, years 2026-2027
    by default (override with year_min/year_max), stored with condition='new'
    under source 'webmotors-0km'. It never mixes with the used-car medians and
    never purges the synthetic used-car bootstrap.

    A used run searches each family in two year bands (2016-2020 + 2021-2026,
    from data/market_scope.json) so the thin old-year cells deepen; pass
    year_min/year_max to collapse to a single band. A full banded used sweep
    costs ~1,400 ReefAPI credits.
    """
    _auth(x_admin_token)
    from .valuation import collect as listings_collect
    wanted = [f.strip() for f in families.split(",") if f.strip()] if families else None
    if condition is not None and condition not in ("new", "used"):
        raise HTTPException(400, "condition deve ser 'new' ou 'used'")
    if not _run_background("listings-collect", listings_collect.collect_once,
                           families=wanted, condition=condition,
                           year_min=year_min, year_max=year_max):
        raise HTTPException(409, "Coleta de anúncios já em andamento")
    return {"started": True, "job": "scripts/collect_listings.py", "families": wanted,
            "condition": condition or "used"}


@app.post("/api/admin/listings/reattribute")
def admin_listings_reattribute(x_admin_token: str = Header("")):
    """One-time fix for rows collected under a shared model spelling (run 3,
    before the trim split existed): ONIX rows sitting in gm-onix and CITY rows
    sitting in honda-city move to the sibling family their trim text names
    (PLUS -> gm-onixplus, HATCH -> auto-honda-city-hatchback, other CITY trims
    -> auto-honda-city-sedan). No API calls, real rows only, idempotent.
    Returns how many rows were examined, how many moved per family, and how
    many were left untouched.
    """
    _auth(x_admin_token)
    from .valuation import collect as listings_collect
    with db.session() as con:
        return listings_collect.reattribute_listings(con)


@app.post("/api/admin/offers/crawl")
def admin_crawl(sources: str | None = None, x_admin_token: str = Header("")):
    """Starts a crawl in the background (all sources, or a comma-separated list of source ids)."""
    _auth(x_admin_token)
    from .offers import run as offers_run
    ids = [s.strip() for s in sources.split(",")] if sources else None
    if not _run_background("offers-crawl", offers_run.crawl_all, ids):
        raise HTTPException(409, "Varredura de ofertas já em andamento")
    return {"started": True, "sources": ids or "all"}


@app.post("/api/admin/rates/refresh")
def admin_rates_refresh(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    try:
        snap = rates.refresh()
    except Exception as e:
        raise HTTPException(502, f"Banco Central indisponível: {e}")
    return {"week": snap["week"], "banks": len(snap["banks"]), "market_avg": snap["market_avg"], "selic_pct": snap["selic_pct"]}


@app.post("/api/admin/ingest/{kind}")
async def admin_ingest(kind: Literal["listings", "transactions"], file: UploadFile, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    rows = ingest.read_csv((await file.read()).decode("utf-8-sig"))
    # a partner feed replaces the simulated rows of every family it covers
    out = (ingest.ingest_listings if kind == "listings" else ingest.ingest_transactions)(rows, replace_synthetic=True)
    pricing.catalog.cache_clear()  # resale measured from the new listings enters the ranking and costs
    return out


@app.post("/api/admin/subscriptions/import")
async def admin_subscriptions_import(file: UploadFile, x_admin_token: str = Header("")):
    """Real subscription prices (Localiza, Webmotors, automaker programs) with the monthly km allowance."""
    _auth(x_admin_token)
    from . import subscribe
    return subscribe.import_quotes(ingest.read_csv((await file.read()).decode("utf-8-sig")))


@app.get("/api/dealers/near")
def dealers_near(brand: str, cidade: str, uf: str):
    """Authorised dealers of a brand near the buyer, with Google rating and distance (needs GOOGLE_PLACES_API_KEY)."""
    from .integrations import google_places
    if not google_places.enabled():
        return {"ativo": False}
    return {"ativo": True, **(google_places.dealers_near(brand, cidade.strip(), uf.upper()) or {})}


@app.get("/api/buy/{car_id}")
def buy_options(car_id: str):
    """Official channels to buy this version online, without haggling, with the official promotional price if any."""
    car = pricing.car_by_id(car_id)
    if not car:
        raise HTTPException(404, "Versão não encontrada")
    return {"car_id": car_id, **buy.options(car)}


@app.get("/api/admin/market")
def admin_market(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    return ingest.market_coverage()


@app.get("/api/admin/dealer-ads")
def admin_dealer_ads(brand: str | None = None, model: str | None = None,
                     limit: int = 50, x_admin_token: str = Header("")):
    """Review snapshot of the Instagram dealer-ads monitoring: counts by model,
    recent ads, and the last sweep. Read-only; needs CARROCERTO_ADMIN_TOKEN."""
    _auth(x_admin_token)
    from .dealer_ads import collect as dealer_collect
    with db.session() as con:
        return dealer_collect.summary(con, brand=brand, model=model, limit=limit)


@app.post("/api/admin/dealer-ads/extract")
def admin_dealer_ads_extract(x_admin_token: str = Header("")):
    """(Re)runs the offer extraction (price + conditions read from each
    ad's text, app/dealer_ads/offers.py) over every stored dealer ad and
    returns the counts. Idempotent; this is the backfill that gives the
    pre-extraction sweeps their offer fields. Needs CARROCERTO_ADMIN_TOKEN."""
    _auth(x_admin_token)
    from .dealer_ads import collect as dealer_collect
    with db.session() as con:
        return dealer_collect.reextract_all(con)


# ---------------- round 28, item 2: price / offer alerts ----------------

class AlertIn(BaseModel):
    email: str
    family_id: str
    version_id: str | None = None
    cidade: str | None = None
    uf: str | None = None


@app.post("/api/alerts")
def create_alert(body: AlertIn):
    """One-click price/offer alert: e-mail + model, no account. The
    brand/model are read from the family server-side (never trusted
    from the client), and the snapshot starts at today's facts, so
    subscribing never fires for what already exists."""
    from . import alerts, notify
    email = (body.email or "").strip()
    if not notify.is_email(email):
        raise HTTPException(422, "Informe um e-mail válido para receber o aviso.")
    uf = (body.uf or "").strip().upper()
    if uf and uf not in IPVA:
        raise HTTPException(422, "UF inválida")
    with db.session() as con:
        row = alerts.subscribe(con, email, body.family_id.strip(),
                               version_id=body.version_id,
                               cidade=body.cidade, uf=uf or None)
    if row is None:
        raise HTTPException(404, "Modelo não encontrado")
    _contar_evento("alerta_criado")  # round 32 Fase A: count only, payload unchanged
    return {"ok": True, "family_id": row["family_id"],
            "modelo": f"{row['brand']} {row['model']}"}


@app.get("/api/admin/eventos")
def admin_eventos(x_admin_token: str = Header("")):
    """Round 32, Fase A: the daily funnel counters (evento × dimensão ×
    dia). Admin-token only, like the other review endpoints. The table
    holds aggregates only — there is no raw event, IP, user-agent or
    identifier to expose."""
    _auth(x_admin_token)
    from . import eventos
    with db.session() as con:
        rows = eventos.contadores(con)
    return {"eventos": rows}


@app.get("/api/admin/alerts")
def admin_alerts(x_admin_token: str = Header("")):
    """The price/offer alert subscribers (round 28 audit surface):
    who is waiting on which model, the snapshot they were last told,
    and whether the alert is active. Admin-token only, like the other
    review endpoints — the listing carries the unsubscribe tokens
    because this surface is already behind the admin token (the same
    one that can trigger collections), and support needs them to
    cancel an alert on a subscriber's behalf."""
    _auth(x_admin_token)
    from . import alerts
    with db.session() as con:
        alerts.ensure_schema(con)
        rows = [dict(r) for r in con.execute(
            "SELECT id, email, family_id, version_id, brand, model, cidade, uf,"
            " token, active, created_at, last_sent_at, last_offer_price,"
            " last_list_price FROM price_alerts ORDER BY id DESC LIMIT 200")]
    return {"alertas": rows, "ativos": sum(1 for r in rows if r["active"])}


@app.get("/api/alerts/unsubscribe")
def alert_unsubscribe(token: str = ""):
    """One-click unsubscribe from an alert e-mail: token-scoped, no
    login. Deactivating is idempotent — an old link just re-confirms."""
    from . import alerts
    with db.session() as con:
        row = alerts.unsubscribe(con, token.strip())
    if row is None:
        raise HTTPException(404, "Link de cancelamento não reconhecido")
    nome = f"{row['brand']} {row['model']}".strip()
    return HTMLResponse(
        "<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\">"
        "<title>Carro Certo — alerta cancelado</title>"
        "<body style=\"font-family:system-ui;max-width:34rem;margin:3rem auto;padding:0 1rem\">"
        f"<h1>Alerta cancelado</h1><p>Você não recebe mais avisos do "
        f"<b>{nome}</b> neste e-mail. Para voltar a receber, crie o alerta "
        "de novo na página do carro.</p>"
        "<p><a href=\"/\">Voltar ao Carro Certo</a></p></body></html>")


@app.post("/api/admin/dealer-ads/collect")
def admin_dealer_ads_collect(x_admin_token: str = Header("")):
    """Starts an Instagram dealer-ads sweep in the background (same job the
    Railway Cron runs with `python -m scripts/collect_dealer_ads`). The
    scheduled job itself is the Cron, not a thread in this service, so it
    never runs twice on scaled replicas. Needs APIFY_TOKEN in the env."""
    _auth(x_admin_token)
    from .dealer_ads import collect as dealer_collect
    if not _run_background("dealer-ads-collect", dealer_collect.collect_once):
        raise HTTPException(409, "Varredura de anúncios de concessionárias já em andamento")
    return {"started": True, "job": "scripts/collect_dealer_ads.py"}


# ---------------- reviews: experts (Autoesporte, Quatro Rodas) and owners (Reclame Aqui) ----------------
@app.get("/api/reviews/ranking")
def reviews_ranking(body: str | None = None, brand: str | None = None, max_price: float | None = None, origin: str | None = None,
                    limit: int = 20):
    """Catalog versions ranked by reputation 0-100 (60% expert reviews, 40% the brand's Reclame Aqui reputation)."""
    from .reviews import ranking
    return ranking.ranking(body=body, brand=brand, max_price=max_price, origin=origin, limit=max(1, min(limit, 200)))


@app.get("/api/reviews/{car_id}")
def reviews_for_car(car_id: str):
    from .reviews import ranking
    if not pricing.car_by_id(car_id):
        raise HTTPException(404, "Versão não encontrada")
    from .reviews import importers, youtube
    car = pricing.car_by_id(car_id)
    rep = ranking.build()["cars"].get(car_id)
    return {"car_id": car_id, "reputation": rep, "summary": ranking.describe(rep) if rep else "Sem avaliações aprovadas para esta versão.",
            "safety_test": importers.safety_for_all().get(car_id), "recalls_36m": importers.recalls_for(car),
            "consumption_source": car.get("consumption_source"), "videos": youtube.videos_for(car)}


@app.post("/api/admin/reviews/ingest/{kind}")
async def admin_reviews_ingest(kind: Literal["consumer", "expert"], file: UploadFile, x_admin_token: str = Header("")):
    """Curated feed (see data/feed_templates/consumer_reputation.csv and expert_reviews.csv). Clean rows are approved."""
    _auth(x_admin_token)
    from .reviews import store as reviews_store
    return reviews_store.ingest_csv(kind, (await file.read()).decode("utf-8-sig"))


@app.get("/api/admin/reviews")
def admin_reviews(status: str = "needs_review", x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from .reviews import store as reviews_store, importers
    return {**reviews_store.queue(status), **importers.queue(status)}


@app.post("/api/admin/reviews/{kind}/{item_id}/review")
def admin_reviews_review(kind: Literal["consumer", "expert", "safety", "recall", "pbev"], item_id: int, x: Review, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from .reviews import store as reviews_store, importers
    fn = reviews_store.review if kind in ("consumer", "expert") else importers.review
    if not fn(kind, item_id, x.decision == "approved", x.reviewer):
        raise HTTPException(404, "Item não encontrado")
    return {"id": item_id, "status": x.decision}


@app.post("/api/admin/reviews/import/{kind}")
async def admin_reviews_import(kind: Literal["consumidor_gov", "latin_ncap", "pbev", "recalls"], file: UploadFile, x_admin_token: str = Header("")):
    """Open-data files downloaded by a person: Consumidor.gov.br monthly CSV, Latin NCAP results PDF, Inmetro PBEV PDF,
    recall campaigns CSV. See app/reviews/importers.py."""
    _auth(x_admin_token)
    from .reviews import importers
    raw = await file.read()
    try:
        if kind in ("latin_ncap", "pbev"):
            text, tables = importers.read_pdf(raw)
            return (importers.import_latin_ncap(importers.parse_latin_ncap_text(text)) if kind == "latin_ncap"
                    else importers.import_pbev(importers.parse_pbev_tables(tables), file.filename or "pbev.pdf"))
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:  # the government CSVs are often Latin-1
            text = raw.decode("latin-1")
        return importers.import_consumidor_gov(text) if kind == "consumidor_gov" else importers.import_recalls(text)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:  # never a bare 500: say what failed so it can be fixed
        import logging
        logging.getLogger("carrocerto.admin").exception("import %s failed", kind)
        raise HTTPException(500, f"Falha ao processar o arquivo ({type(e).__name__}: {e}). Confira se é o arquivo certo para este cartão.")


@app.post("/api/admin/reviews/resolve")
def admin_reviews_resolve(x_admin_token: str = Header("")):
    """Applies the automatic rules to everything already imported: most recent Latin NCAP result per model, and per
    catalog version the Inmetro row with the same powertrain, engine size and turbo, newest model year first."""
    _auth(x_admin_token)
    from .reviews import importers, store as review_store
    out = importers.resolve_latest()
    auto = review_store.auto_approve_pending()
    out.update(avaliacoes_aprovadas=auto["expert"], reclame_aqui_aprovados=auto["consumer"], avaliacoes_na_fila=auto["ficaram_na_fila"])
    return out


# ---------------- official spec sheets (fichas técnicas) ----------------
@app.get("/api/specs/{car_id}")
def spec_sheet(car_id: str):
    """Official spec sheet values for a catalog version, with label, unit and source of each value."""
    from .specs.fields import FIELDS
    car = pricing.car_by_id(car_id)
    if not car:
        raise HTTPException(404, "Versão não encontrada")
    sp = car.get("spec") or {}
    return {"car_id": car_id, "carro": f"{car['brand']} {car['model']} {car['version']}",
            "ficha": [{"campo": k, "nome": FIELDS[k][0], "valor": v["value"], "unidade": FIELDS[k][1], "fonte": v["source"],
                       "versao_na_ficha": v["sheet_version"], "conferido_no": v["verified"]} for k, v in sp.items()],
            "sem_ficha_oficial": not sp}


@app.get("/api/admin/specs/coverage")
def admin_specs_coverage(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from .specs import store as spec_store
    return {"modelos": spec_store.coverage()}


@app.post("/api/admin/specs/upload")
async def admin_specs_upload(file: UploadFile, brand: str = Form(...), model: str = Form(...), source_url: str | None = Form(None),
                             x_admin_token: str = Header("")):
    """A spec sheet PDF downloaded by a person (for sites that refuse automated downloads). Read with Claude, values
    checked against the PDF text; needs ANTHROPIC_API_KEY."""
    _auth(x_admin_token)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(400, "ANTHROPIC_API_KEY não está configurada no servidor: é ela que lê a ficha.")
    raw = await file.read()
    if not raw.startswith(b"%PDF"):
        raise HTTPException(422, "O arquivo não é um PDF.")
    from .specs import collect as spec_collect
    try:
        # the official link the person downloaded it from (a site that refuses robots), so that link counts as read
        src = source_url if source_url and source_url.startswith(("https://", "http://")) else f"upload:{file.filename}"
        res = spec_collect.process(brand, model, src, "pdf", raw)
    except Exception as e:
        raise HTTPException(500, f"Falha ao ler a ficha ({type(e).__name__}: {e}).")
    return res


@app.post("/api/admin/specs/collect")
def admin_specs_collect(brand: str | None = None, x_admin_token: str = Header("")):
    """Searches the automakers' sites for official spec sheets in the background (all catalog models, or one brand)."""
    _auth(x_admin_token)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(400, "ANTHROPIC_API_KEY não está configurada no servidor.")
    from .specs import collect as spec_collect
    if not _run_background("specs-collect", spec_collect.main, ["--brand", brand] if brand else []):
        raise HTTPException(409, "Coleta de fichas técnicas já em andamento")
    return {"started": True, "brand": brand or "all"}


@app.post("/api/admin/specs/links")
def admin_specs_links(x_admin_token: str = Header("")):
    """Downloads and reads, in the background, every sheet listed in data/spec_links.json (skips what was already read)."""
    _auth(x_admin_token)
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise HTTPException(400, "ANTHROPIC_API_KEY não está configurada no servidor.")
    from .specs import collect as spec_collect
    if not _run_background("specs-links", spec_collect.main, ["--links"]):
        raise HTTPException(409, "Leitura de fichas por link já em andamento")
    return {"started": True, "links": len(spec_collect.links())}


@app.post("/api/admin/reviews/youtube")
def admin_reviews_youtube(x_admin_token: str = Header("")):
    """Refreshes review-video links from curated channels (YouTube Data API, YOUTUBE_API_KEY). Links only, never scored."""
    _auth(x_admin_token)
    if not os.environ.get("YOUTUBE_API_KEY"):
        raise HTTPException(400, "YOUTUBE_API_KEY não está configurada no servidor.")
    from .reviews import youtube
    if not _run_background("reviews-youtube", youtube.main, []):
        raise HTTPException(409, "Atualização de vídeos já em andamento")
    return {"started": True}


@app.post("/api/admin/reviews/collect")
def admin_reviews_collect(kind: Literal["consumer", "expert"], brand: str | None = None, x_admin_token: str = Header("")):
    """Web-search collection in the background; every result waits in the review queue."""
    _auth(x_admin_token)
    from .reviews import collect
    args = [kind] + (["--brand", brand] if brand else [])
    if not _run_background("reviews-collect", collect.main, args):
        raise HTTPException(409, "Coleta de avaliações já em andamento")
    return {"started": True, "kind": kind, "brand": brand or "all"}


class ChatIn(BaseModel):
    session_id: str = Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_\-:+.]+$")
    message: str = Field(min_length=1, max_length=4000)


_agent = None


@app.post("/api/chat")
def chat(x: ChatIn):
    """Conversational agent. One session per buyer (e.g. a WhatsApp number). No frontend needed."""
    import anthropic
    from .agent import CarroCertoAgent
    global _agent
    try:
        _agent = _agent or CarroCertoAgent()
        return {"session_id": x.session_id, "reply": _agent.reply(x.session_id, x.message)}
    except anthropic.AuthenticationError:
        raise HTTPException(503, "Credencial da API do Claude ausente ou inválida")
    except anthropic.RateLimitError:
        raise HTTPException(429, "Muitas solicitações; tente novamente")
    except (anthropic.APIConnectionError, anthropic.APIStatusError):
        raise HTTPException(502, "Falha ao falar com a API do Claude")


# ---------------- order: national price, no haggling; the partner dealer only accepts ----------------
class OrderIn(BaseModel):
    state: dict
    nome: str = Field(min_length=2, max_length=80)
    contato: str = Field(min_length=6, max_length=120, description="WhatsApp com DDD ou e-mail")
    telefone: str | None = Field(None, max_length=20, description="WhatsApp com DDD")
    email: str | None = Field(None, max_length=120)
    cpf: str | None = Field(None, max_length=14, description="CPF (pessoa física)")
    endereco: str | None = Field(None, max_length=200)
    cep: str | None = Field(None, max_length=10)
    cidade: str = Field(min_length=2, max_length=80)
    consent: bool
    com_troca: bool = True
    interesses: list[Literal["recarga", "solar", "seguro", "assinatura"]] = []
    documento: str | None = Field(None, max_length=30, description="CNPJ (empresa, MEI) ou inscrição estadual (produtor rural)")
    razao_social: str | None = Field(None, max_length=120)


def cnpj_ok(v: str) -> bool:
    d = [int(ch) for ch in v if ch.isdigit()]
    if len(d) != 14 or len(set(d)) == 1:
        return False
    for n in (12, 13):
        w = list(range(n - 7, 1, -1)) + list(range(9, 1, -1))
        s = sum(a * b for a, b in zip(d[:n], w))
        if d[n] != (0 if s % 11 < 2 else 11 - s % 11):
            return False
    return True


class DealerAnswer(BaseModel):
    aceito: bool
    motivo: str | None = Field(None, max_length=300)


def _contact_ok(c: str) -> bool:
    return "@" in c and "." in c.split("@")[-1] or sum(ch.isdigit() for ch in c) >= 10


@app.post("/api/orders")
def create_order(x: OrderIn):
    """Closes the order at the automaker's national price. Price, trade-in and payment are recomputed here, never
    taken from the client, so what the dealer accepts is what the customer saw."""
    if not x.consent:
        raise HTTPException(400, "O pedido exige autorização para compartilhar seus dados com a concessionária depois do aceite")
    if not _contact_ok(x.contato):
        raise HTTPException(422, "Informe um WhatsApp com DDD ou um e-mail válido")
    uf = ((x.state or {}).get("p") or {}).get("uf", "SP")
    if not _city_in_uf(x.cidade, uf):
        raise HTTPException(422, f"Escolha uma cidade da lista de {uf}: '{x.cidade}' não está nela")
    st = copy.deepcopy(x.state or {})
    st.setdefault("f", {}).update(desc=None, descVista=0)
    if x.com_troca:  # the used car goes to the dealer: down payment and installment are recomputed with the trade-in value
        st.setdefault("u", {})["canal"] = "dealer_tradein"
    r = simulate(st)
    car = pricing.car_by_id(r["car"]["id"])
    preco = dict(buy.national_price(car))
    comprador = None
    if r.get("cnpj"):
        j = r["cnpj"]
        doc = "".join(ch for ch in (x.documento or "") if ch.isdigit())
        if j["rural"]:
            if not 8 <= len(doc) <= 14:
                raise HTTPException(422, "Informe a inscrição estadual de produtor rural (só números)")
        elif not cnpj_ok(doc):
            raise HTTPException(422, "Informe um CNPJ válido para a venda direta")
        if not j["rural"] and not (x.razao_social or "").strip():
            raise HTTPException(422, "Informe a razão social da empresa")
        comprador = {"tipo": j["rotulo"], "regime": j["regime_nome"], "documento": doc, "razao_social": (x.razao_social or "").strip() or None,
                     "documentos": j["documentos"], "desconto_pct": j["desconto_pct"]}
    # Contact and address from the step-7 form: stored encrypted with the buyer (LGPD), like the name and contact.
    from .integrations import privacy
    cpf = "".join(ch for ch in (x.cpf or "") if ch.isdigit())
    if x.cpf and not privacy.cpf_valid(cpf):
        raise HTTPException(422, "Informe um CPF válido")
    if x.email and not _contact_ok(x.email):
        raise HTTPException(422, "Informe um e-mail válido")
    extras = {}
    if (x.email or "").strip():
        extras["email"] = (x.email or "").strip()
    if (x.endereco or "").strip():
        extras["endereco"] = (x.endereco or "").strip()
    cep = "".join(ch for ch in (x.cep or "") if ch.isdigit())
    if cep:
        extras["cep"] = cep
    if comprador is not None:
        comprador.update(extras)
    elif not r.get("cnpj") and (cpf or extras):
        comprador = {"tipo": "Pessoa física", "regime": None, "documento": cpf or None, "razao_social": None,
                     "documentos": [], "desconto_pct": 0, **extras}
    if r.get("cnpj") and r["cnpj"]["desconto_pct"] > 0:  # the discount the customer typed, not an official price
        preco.update(preco=r["finance"]["P"], origem="venda_direta_informada")
    elif (r.get("car") or {}).get("pcd") and (r["car"]["pcd"] or {}).get("elegivel"):
        preco.update(preco=r["finance"]["P"], origem="isencao_pcd")  # the exempt price the buyer saw, not the list price
    u, troca = r["used"], None
    if x.com_troca and u:
        ch = u["channels"]["dealer_tradein"]
        su = (st.get("u") or {})
        troca = {"descricao": u["label"], "km": su.get("km"), "estado": su.get("estado"), "verificado": bool(su.get("verificado")),
                 "valor": ch["value"], "saldo_devedor": float(su.get("saldo") or 0), "debitos": float(su.get("debitos") or 0),
                 "valor_liquido": ch["net"], "condicao": "Sujeito a vistoria; diferenças de estado ajustam o valor por tabela, sem renegociar."}
    F = r["finance"]
    o = next(op for op in F["options"] if op["id"] == F["chosen"])
    pagamento = {"modalidade": o["name"], "entrada": o.get("down"), "parcelas": o.get("n"), "parcela": o.get("parc"), "cet": o.get("cet")}
    emplac = float((st.get("c") or {}).get("emplac") or DEFAULT_STATE["c"]["emplac"])
    criado = orders.create(car, preco, emplac, troca, pagamento, uf, x.cidade, x.nome, x.contato, x.interesses, comprador)
    _contar_evento("pedido_enviado")  # round 32 Fase A: count only, payload unchanged
    return criado


@app.get("/api/orders/{order_id}")
def get_order(order_id: str):
    try:
        return orders.view(order_id)
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str):
    try:
        return orders.cancel(order_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.get("/api/dealer/offers/{token}")
def dealer_offer(token: str):
    try:
        return orders.dealer_view(token)
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.post("/api/dealer/offers/{token}")
def dealer_answer(token: str, a: DealerAnswer):
    try:
        return orders.decide(token, a.aceito, a.motivo)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))


@app.post("/api/dealer/offers/{token}/tasks/{task}")
def dealer_task(token: str, task: str, done: bool = True):
    """After accepting, the dealer marks inspection, plates and delivery as done."""
    v = dealer_offer(token)
    if v["decisao"] != "aceito":
        raise HTTPException(409, "Só depois do aceite")
    with db.session() as con:
        oid = con.execute("SELECT order_id FROM order_offers WHERE token=?", (token,)).fetchone()[0]
    try:
        orders.mark_task(oid, task, done)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return orders.dealer_view(token) | {"tarefas": orders.view(oid)["tarefas"]}


class DealerIn(BaseModel):
    nome: str = Field(min_length=2)
    grupo: str | None = None
    marcas: str = Field(min_length=2, description="Marcas separadas por vírgula")
    uf: str = Field(min_length=2, max_length=2)
    cidade: str = Field(min_length=2)
    whatsapp: str | None = None
    email: str | None = None
    ativo: bool = True
    id: str | None = None


@app.get("/api/admin/dealers")
def admin_dealers(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from .integrations import google_places
    rows = orders.list_dealers()
    if google_places.enabled():  # partner dealers carry their Google rating, so the team sees service quality
        for d in rows:
            d["google"] = google_places.rating_for(d["nome"], d["cidade"], d["uf"])
    return rows


@app.post("/api/admin/dealers")
def admin_add_dealer(d: DealerIn, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    if d.uf.upper() not in IPVA:
        raise HTTPException(422, "UF inválida")
    return orders.add_dealer(d.model_dump())


@app.put("/api/admin/dealers/{dealer_id}")
def admin_edit_dealer(dealer_id: str, d: DealerIn, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    if d.uf.upper() not in IPVA:
        raise HTTPException(422, "UF inválida")
    try:
        return orders.update_dealer(dealer_id, d.model_dump())
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.get("/api/admin/notify")
def admin_notify_status(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from . import notify
    return {**notify.status(), "link_base": orders.public_url() or None}


@app.post("/api/admin/dealers/{dealer_id}/test")
def admin_test_dealer(dealer_id: str, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from . import notify
    try:
        res = orders.test_dealer(dealer_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    return {"resultado": notify.describe(res), "ok": any(ok for _, ok, _ in res)}


@app.post("/api/admin/orders/{order_id}/notify")
def admin_resend(order_id: str, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    from . import notify
    try:
        res = orders.resend(order_id)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"resultado": notify.describe(res), "ok": any(ok for _, ok, _ in res)}


@app.get("/api/admin/orders")
def admin_orders(x_admin_token: str = Header("")):
    _auth(x_admin_token)
    return orders.admin_list()


@app.post("/api/admin/orders/{order_id}/tasks/{task}")
def admin_task(order_id: str, task: str, done: bool = True, x_admin_token: str = Header("")):
    _auth(x_admin_token)
    try:
        return orders.mark_task(order_id, task, done)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/pedido/{order_id}")
def order_page(order_id: str):
    return FileResponse(ROOT / "web" / "pedido.html", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@app.get("/concessionaria/{token}")
def dealer_page(token: str):
    return FileResponse(ROOT / "web" / "concessionaria.html", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})


@app.get("/")
def index():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/admin")
def admin_page():
    """Admin screen: imports and review queues. The page itself is public; every action needs CARROCERTO_ADMIN_TOKEN."""
    return FileResponse(ROOT / "web" / "admin.html", headers={"Cache-Control": "no-store", "X-Robots-Tag": "noindex"})
