"""Offer extraction from dealer-ad text (prices and conditions).

The dealer-ads base stores only the ad's free text (title, body, CTA) —
there is no structured price field in the Meta Ad Library. This module is
the one place that reads an offer out of that text, as a pure function, so
the collector (app/dealer_ads/collect.py) and the backfill endpoint run
exactly the same rules.

What counts as what (Brazilian dealer-ad Portuguese):

- Cash price: "de R$ A por R$ B" (price is B, A is kept as preco_de),
  "a partir de R$ X", "por (apenas) R$ X", "R$ X à vista", or a bare
  R$ value that no other rule claims — always at or above the R$ 10 mil
  floor (_MIN_CASH): below it, the value is a raffle ticket, an
  accessory or a fee, never the car.
- Installment, NOT a price: "parcelas de R$ X", "Nx de R$ X" (the N is
  kept as prazo_parcelas), "R$ X/mês", "R$ X mensais".
- Bônus: an R$ value next to "bônus" — or phrased as a trade-in
  overvaluation ("supervalorização de R$ X no seu usado", "seu usado
  vale R$ X a mais na troca") — goes to bonus_rs.
- Entrada/desconto/brinde values are neither price nor installment —
  they are excluded from the cash candidates (but stay in
  valores_extraidos for audit). Roles are per VALUE, not per occurrence:
  if any occurrence of a value is a discount/entrada/bonus, no other
  occurrence of it becomes a price (title says "R$ 13.000 OFF", body
  says "R$ 13.000 de desconto" — a discount in both places).
- provavel_usado flags ads that most likely sell a used car or an
  auction lot (seminovo, leilão, lance, repasse, model year well behind
  the current one, "única unidade", an odometer reading, "abaixo da
  FIPE", "consórcio contemplado"): their prices are real but are NOT
  new-car prices, and the divergence report keeps them out of the
  list-price comparison.
- canal_direto flags the direct-sale channel (venda direta, frotista,
  produtor rural, CNPJ conditions, a PcD price announced as THE price):
  a legitimate channel, but not a retail-PF offer — round 24 stores it
  and keeps it out of the PF offer display.
- Conditions: taxa_zero ("taxa zero", "taxa 0%", "0% a.m.", "juros
  zero", "sem juros"), ipva_gratis and emplac_gratis (the word IPVA /
  emplacamento near grátis, gratuito, isento, pago, por nossa conta...).

Ambiguity guard — never guess silently:
- More than one distinct cash price that the de/por and a-partir
  patterns cannot resolve -> preco_anunciado stays None,
  preco_confianca="baixa", and every money value found stays in
  valores_extraidos.
- A resolved price whose model attribution is not confirmed by the
  ad's own text (attribution_ok=False, decided by the caller from the
  round-23 F6 attribution) is kept but flagged preco_confianca="baixa"
  — the Zeekr trap: ads filed under "Zeekr X" whose text sells the
  Zeekr 7X carry 7X prices (R$ 378 mil) that must not be read as X
  prices (tabela R$ 298 mil).
- No cash price at all -> preco_confianca=None.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

_MONEY = re.compile(r"r\$\s*(\d[\d.]*(?:,\d{1,2})?)")
_DE_POR = re.compile(
    r"de\s*:?\s*r\$\s*(\d[\d.]*(?:,\d{1,2})?)\s+por\s*:?\s*(?:apenas\s+)?r\$\s*(\d[\d.]*(?:,\d{1,2})?)")
_A_PARTIR = re.compile(r"a\s+partir\s+de\s+r\$\s*(\d[\d.]*(?:,\d{1,2})?)")
_NX_BEFORE = re.compile(r"(\d{1,2})\s*x\s*(?:de\s*)?$")
_EM_ATE_NX = re.compile(r"em\s+ate\s+(\d{1,2})\s*x\b")
_ANY_NX = re.compile(r"\b(\d{1,2})\s*x\b")
# No car in this market is sold for less: a cash-price claim below this
# floor — in ANY pattern, de/por and a partir included — is a raffle
# ticket ("concorra por R$ 4"), an accessory, a fee, never the car.
# (Run-1 evidence: pages like "Doação da sorte" announcing a Kwid at
# "R$ 4".) Sub-floor values stay in valores_extraidos for audit.
_MIN_CASH = 10_000.0

_TAXA_ZERO = [
    re.compile(p) for p in (
        r"taxa\s+zero",
        r"taxa\s+(?:de\s+)?0\s*%",
        r"taxa\s+0(?![\d.,])",
        r"0\s*%\s*a\.?\s*m\.?\b",
        r"0\s*%\s*ao\s+mes",
        r"0\s*%\s*de\s+juros",
        r"juros\s+zero",
        r"sem\s+juros",
    )
]
_FREE_WORDS = ("gratis", "gratuito", "gratuita", "por nossa conta", "isento",
               "isencao", "pago", "paga", "cortesia")


def _fold(s: str) -> str:
    """Lowercase + strip accents + collapse whitespace (money digits and
    punctuation survive; spans are only compared within the folded text)."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


def _parse_money(raw: str) -> float | None:
    """'229.800,00' -> 229800.0; '899' -> 899.0. None when the digit shape
    is not a Brazilian-formatted number ('12.34' is not money)."""
    raw = raw.strip().rstrip(".")
    if not raw:
        return None
    if "," in raw:
        intpart, _, dec = raw.partition(",")
    else:
        intpart, dec = raw, ""
    groups = intpart.split(".")
    if not groups[0].isdigit() or len(groups[0]) > 3:
        return None
    if any(len(g) != 3 or not g.isdigit() for g in groups[1:]):
        return None
    try:
        return float("".join(groups) + ("." + dec if dec else ""))
    except ValueError:
        return None


def _near_free(text: str, word: str) -> bool:
    """True when `word` (e.g. 'ipva') appears with a free-of-charge word
    close by, in either direction."""
    for m in re.finditer(re.escape(word), text):
        window = text[max(0, m.start() - 35):m.end() + 45]
        if any(w in window for w in _FREE_WORDS):
            return True
    return False


def extract_offer(ad_text, title=None, cta_text=None, *, attribution_ok: bool = True) -> dict:
    """Read the offer out of one ad. Pure: no I/O, no guessing.

    attribution_ok is the caller's verdict on the model attribution (the
    round-23 F6 primary-mention check): when False, an extracted price is
    kept but flagged low-confidence instead of being silently trusted.
    """
    text = _fold(" ".join(x for x in (title, ad_text, cta_text) if x))
    out = {
        "preco_anunciado": None,
        "preco_de": None,
        "parcela_anunciada": None,
        "prazo_parcelas": None,
        "taxa_zero": any(p.search(text) for p in _TAXA_ZERO),
        "bonus_rs": None,
        "ipva_gratis": _near_free(text, "ipva"),
        "emplac_gratis": _near_free(text, "emplac"),
        "preco_confianca": None,
        "valores_extraidos": [],
        "provavel_usado": False,
        "canal_direto": False,
    }
    if not text:
        return out

    # Pass 1: the resolving patterns claim their spans first.
    claimed: dict[tuple[int, int], tuple[str, float]] = {}
    for m in _DE_POR.finditer(text):
        a, b = _parse_money(m.group(1)), _parse_money(m.group(2))
        if a is None or b is None or b < _MIN_CASH:
            continue
        claimed[(m.start(1), m.end(1))] = ("de", a)
        claimed[(m.start(2), m.end(2))] = ("por", b)
        out["preco_de"] = a
    a_partir_values: list[float] = []
    for m in _A_PARTIR.finditer(text):
        v = _parse_money(m.group(1))
        if v is None or v < _MIN_CASH:
            continue
        # "Entradas a partir de R$ X" / "a partir de R$ X de entrada" is a
        # down payment, not a price: the word gives it away on either side.
        if "entrada" in text[max(0, m.start() - 22):m.start()] \
                or re.match(r"\s*(de\s+)?entrada\b", text[m.end():m.end() + 16]):
            continue
        span = (m.start(1), m.end(1))
        if any(span[0] >= s and span[0] < e for s, e in claimed):
            continue
        claimed[span] = ("a_partir", v)
        a_partir_values.append(v)

    # Pass 2: classify every money occurrence by its context. A value is
    # a cash candidate only when NO occurrence of that same value carries
    # a non-cash role — the Taos ad whose title says "R$ 13.000 OFF" and
    # whose body says "R$ 13.000 de desconto" is a discount in both
    # places, and the body occurrence vetoes the title one.
    occurrences: list[tuple[float, str]] = []
    for m in _MONEY.finditer(text):
        v = _parse_money(m.group(1))
        if v is None:
            continue
        out["valores_extraidos"].append(v)
        span = (m.start(1), m.end(1))
        if span in claimed:
            occurrences.append(claimed[span][::-1])  # (value, role)
            continue
        before = text[max(0, m.start() - 60):m.start()]
        after = text[m.end():m.end() + 30]
        if ("bonus" in before[-32:] or "bonus" in after[:18]
                or "supervalorizacao" in before[-32:]
                or "valorizacao" in before[-32:]
                or ("vale" in before[-30:] and "troca" in after[:30])):
            # "bônus de R$ X", "supervalorização de R$ X no seu usado",
            # "seu usado vale R$ X a mais na troca": a trade-in bonus.
            occurrences.append((v, "bonus"))
            continue
        nx = _NX_BEFORE.search(before)
        if (nx or "parcela" in before[-28:] or "mensais de" in before[-28:]
                or "mensal de" in before[-28:]
                or re.match(r"\s*(/\s*mes|por\s+mes|mensais|mensal\b)", after)):
            occurrences.append((v, "parcela"))
            if out["parcela_anunciada"] is None:
                out["parcela_anunciada"] = v
                if nx:
                    out["prazo_parcelas"] = int(nx.group(1))
                else:
                    em = re.search(r"em\s+(?:ate\s+)?(\d{1,2})\s*x", after[:35])
                    if em:
                        out["prazo_parcelas"] = int(em.group(1))
            continue
        if ("entrada" in before[-25:] or "desconto" in before[-25:]
                or "brinde" in before[-20:]
                or "desconto" in after[:20] or "entrada" in after[:14]
                or re.match(r"\s*,?\s*off\b", after)
                or ("motor" in before[-60:] and "peca" in text)):
            # entrada / desconto / brinde; "R$ X OFF" is a discount amount
            # (lead-gen teasers); a "motor" price in a parts ad ("garanta
            # uma peça original") is an engine's price, not the car's.
            occurrences.append((v, "excluido"))
            continue
        if re.search(r"por\s+(?:apenas\s+)?$", before[-14:]) or "a vista" in after[:16]:
            occurrences.append((v, "cash" if v >= _MIN_CASH else "outro"))
            continue
        occurrences.append((v, "cash" if v >= _MIN_CASH else "outro"))

    vetoed = {v for v, role in occurrences if role in ("bonus", "excluido")}
    for v, role in occurrences:
        if role == "bonus" and out["bonus_rs"] is None:
            out["bonus_rs"] = v
    cash: list[float] = []          # resolved cash-price candidates
    cash_from_depor: float | None = None
    for v, role in occurrences:
        if v in vetoed:
            continue
        if role == "por":
            cash.append(v)
            cash_from_depor = v
        elif role in ("a_partir", "cash"):
            cash.append(v)
    if cash_from_depor is None and out["preco_de"] is not None \
            and not any(role == "por" and v not in vetoed for v, role in occurrences):
        out["preco_de"] = None  # the de/por pair itself was vetoed

    if out["parcela_anunciada"] is not None and out["prazo_parcelas"] is None:
        em = (_EM_ATE_NX.search(text)
              or re.search(r"(\d{1,2})\s+parcelas", text)
              or _ANY_NX.search(text))
        if em:
            out["prazo_parcelas"] = int(em.group(1))

    distinct = sorted(set(cash))
    if cash_from_depor is not None:
        out["preco_anunciado"] = cash_from_depor
        out["preco_confianca"] = "alta" if distinct == [cash_from_depor] else "baixa"
    elif len(distinct) == 1:
        out["preco_anunciado"] = distinct[0]
        out["preco_confianca"] = "alta"
    elif len(distinct) > 1:
        # Several distinct cash prices and no pattern resolves which one
        # is THE price (two versions in one ad, a sibling model's price):
        # keep them all for audit, commit to none.
        out["preco_confianca"] = "baixa"
    if out["preco_anunciado"] is not None and not attribution_ok:
        out["preco_confianca"] = "baixa"
    out["valores_extraidos"] = sorted(set(out["valores_extraidos"]))
    out["provavel_usado"] = _provavel_usado(text)
    out["canal_direto"] = _canal_direto(text)
    return out


_USED_SIGNALS = ("seminovo", "leilao", "repasse", "unico dono",
                 "km rodados", "km rodado", "periciado", "unica unidade",
                 "abaixo da fipe", "consorcio contemplado")
# An odometer reading in dealer-ad shape: thousands-grouped ("12.000 km")
# or spelled out ("45 mil km"). A bare "450 km" is an EV's range, not an
# odometer, and "0 km"/"zero km" is the new-car claim itself — neither
# matches these patterns.
_KM_READING = re.compile(r"\b\d{1,3}\.\d{3}\s*km\b|\b\d+\s*mil\s*km\b")


def _provavel_usado(text: str) -> bool:
    """True when the ad most likely sells a USED car (or an auction lot),
    not the 0km car the app prices: 'seminovo', 'leilão', 'lance',
    'repasse', 'única unidade', an odometer reading, 'abaixo da FIPE',
    'consórcio contemplado', or a stale model year in the text. The
    price in such an ad is real, but it is not a new-car price and must
    not be compared with the catalog's list prices. 'Peugeot 2008' is a
    model name, not a year — it is masked before the year scan. A plain
    'seu usado' (trade-in talk in new-car ads) is NOT a signal."""
    if any(w in text for w in _USED_SIGNALS):
        return True
    if re.search(r"\blance\b", text) or "carro usado" in text \
            or "veiculo usado" in text:
        return True
    if _KM_READING.search(text):
        return True
    # Stale model year: at least two behind the current one. The cutoff
    # is current-2, not current-1 (round 24, A4): in December a dealer
    # legitimately advertises last-model-year 0km stock ("2025 0km"),
    # so a -1 cutoff would flag the year-end stock the app itself
    # prices; a year two or more behind in a "new car" ad is a used car.
    from datetime import date
    year_max = date.today().year - 2
    masked = text.replace("peugeot 2008", "peugeot")
    return any(int(y) <= year_max
               for y in re.findall(r"\b(19\d{2}|20\d{2})\b", masked))


# ---------- direct-sale channel (canal_direto) ----------
#
# Venda direta is a legitimate channel with its own (lower) prices —
# frotista, produtor rural, CNPJ conditions, PcD prices. Those prices
# are not retail-PF offers: a PF buyer walking into the store does not
# get them, so round 24 tags the ad and the qualification keeps it out
# of the PF display. A plain "temos condições PcD" mention does NOT
# flag: only a PcD price announced as the price ("preço PcD", "com
# isenção de IPI") does — the retail price next to it stays retail.

_DIRETO_SIGNALS = ("venda direta", "frotista", "produtor rural", "cnpj")
_DIRETO_PCD = ("preco pcd", "valor pcd", "com isencao de ipi",
               "isencao de ipi e icms", "pcd a partir de")


def _canal_direto(text: str) -> bool:
    """True when the ad sells through the direct-sale channel (see the
    note above), not retail PF."""
    if any(w in text for w in _DIRETO_SIGNALS):
        return True
    return any(w in text for w in _DIRETO_PCD)


# ---------- location inference (local_inferido) ----------
#
# Prices and conditions vary by dealer and by region, so each ad also
# carries an INFERRED location: the city/UF read from the advertiser's
# page name ("Zeekr Center Goiânia", "Fiat Sinal BH") or, failing that,
# from the ad text. It is an inference, never a verified fact — the
# column and the reports label it as such, and ads with nothing readable
# keep NULL ("sem local identificado").
#
# Sources, in order: a small alias table (BH, BSB, POA...), city names
# from data/municipios.json (IBGE, 5.571 municipalities), state names,
# and an explicit UF code anchored in the page name. Conservative by
# design: multi-token city names match anywhere; a single-token name
# only matches when it is a state capital or a long, uncommon word —
# "União" the dealer group is not União the city.

_STATE_NAME_UF = {
    "acre": "AC", "alagoas": "AL", "amapa": "AP", "amazonas": "AM",
    "bahia": "BA", "ceara": "CE", "distrito federal": "DF",
    "espirito santo": "ES", "goias": "GO", "maranhao": "MA",
    "mato grosso do sul": "MS", "mato grosso": "MT",
    "minas gerais": "MG", "paraiba": "PB", "parana": "PR",
    "pernambuco": "PE", "piaui": "PI", "rio de janeiro": "RJ",
    "rio grande do norte": "RN", "rio grande do sul": "RS",
    "rondonia": "RO", "roraima": "RR", "santa catarina": "SC",
    "sao paulo": "SP", "sergipe": "SE", "tocantins": "TO",
}
_UF_CODES = set(_STATE_NAME_UF.values()) | {"PA"}
_CAPITALS = {
    "rio branco", "maceio", "macapa", "manaus", "salvador", "fortaleza",
    "brasilia", "vitoria", "goiania", "sao luis", "cuiaba", "campo grande",
    "belo horizonte", "belem", "joao pessoa", "curitiba", "recife",
    "teresina", "rio de janeiro", "natal", "porto alegre", "porto velho",
    "boa vista", "florianopolis", "sao paulo", "aracaju", "palmas",
}
# Single-token city names that are also ordinary words / dealer-group
# names: never matched on their own.
_CITY_STOPWORDS = {
    "uniao", "progresso", "esperanca", "liberdade", "conquista", "alianca",
    "aurora", "central", "nacional", "paulista", "imperial", "modelo",
}
_ALIASES = {
    "bh": ("Belo Horizonte", "MG"), "bsb": ("Brasília", "DF"),
    "poa": ("Porto Alegre", "RS"), "gyn": ("Goiânia", "GO"),
    "cwb": ("Curitiba", "PR"), "ssa": ("Salvador", "BA"),
}
_CITY_INDEX: dict | None = None


def _city_index() -> dict:
    """{first_token: [(tokens, display_name, {UFs})]} longest first, plus
    the folded-name -> UF set map. Built once from municipios.json."""
    global _CITY_INDEX
    if _CITY_INDEX is not None:
        return _CITY_INDEX
    by_first: dict[str, list] = {}
    name_ufs: dict[str, set] = {}
    try:
        from app.config import DATA_DIR
        raw = json.loads((Path(DATA_DIR) / "municipios.json").read_text(encoding="utf-8"))
        for uf, names in (raw.get("ufs") or {}).items():
            for name in names:
                folded = _fold(name)
                if not folded:
                    continue
                name_ufs.setdefault(folded, set()).add(uf)
                toks = tuple(folded.split())
                if len(toks) == 1 and folded not in _CAPITALS \
                        and (len(folded) < 6 or folded in _CITY_STOPWORDS):
                    continue
                by_first.setdefault(toks[0], []).append((toks, name, folded))
    except Exception:
        by_first, name_ufs = {}, {}
    for entries in by_first.values():
        entries.sort(key=lambda e: -len(e[0]))
    _CITY_INDEX = {"by_first": by_first, "name_ufs": name_ufs}
    return _CITY_INDEX


def _match_city(tokens: list[str], index: dict) -> tuple[str, str] | None:
    """(display_name, folded_name) of the best city match in the token
    stream: longest name wins, earliest position breaks ties."""
    best = None  # (n_tokens, -pos, display, folded)
    for i, tok in enumerate(tokens):
        for toks, display, folded in index["by_first"].get(tok, []):
            if tuple(tokens[i:i + len(toks)]) == toks:
                cand = (len(toks), -i, display, folded)
                if best is None or cand[:2] > best[:2]:
                    best = cand
                break  # entries are longest-first for this first token
    if best is None:
        return None
    return best[2], best[3]


def _uf_evidence(*texts: str) -> str | None:
    """A UF from a full state name in any of the texts."""
    for t in texts:
        if not t:
            continue
        for name, uf in _STATE_NAME_UF.items():
            if re.search(r"\b" + re.escape(name) + r"\b", t):
                return uf
    return None


def _uf_code_in_page(page_folded: str) -> str | None:
    """An explicit UF code anchored in the page name ('Loja - SP',
    'Loja/SP', 'Loja (SP)'): separator-anchored because in folded
    lowercase text a bare 2-letter token is usually a Portuguese word."""
    m = re.search(r"[-/(]\s*([a-z]{2})\s*\)?\s*$", page_folded) \
        or re.search(r"[-/]\s*([a-z]{2})\b", page_folded)
    if m and m.group(1).upper() in _UF_CODES:
        return m.group(1).upper()
    return None


def infer_local(page_name, ad_text=None, title=None) -> str | None:
    """The ad's inferred location: 'Cidade/UF', 'Cidade' (UF not
    determinable), 'UF' (state only), or None. INFERRED — see the note
    above; never present it as a verified location."""
    index = _city_index()
    page = _fold(page_name or "")
    body = _fold(" ".join(x for x in (title, ad_text) if x))
    page_tokens = page.split()

    for tok in page_tokens:
        if tok in _ALIASES:
            name, uf = _ALIASES[tok]
            return f"{name}/{uf}"

    hit = _match_city(page_tokens, index) or _match_city(body.split(), index)
    if hit:
        display, folded = hit
        ufs = index["name_ufs"].get(folded, set())
        if len(ufs) == 1:
            return f"{display}/{next(iter(ufs))}"
        uf = _uf_evidence(page, body)
        if uf and uf in ufs:
            return f"{display}/{uf}"
        code = _uf_code_in_page(page)
        if code and code in ufs:
            return f"{display}/{code}"
        return display
    return _uf_evidence(page, body) or _uf_code_in_page(page)
