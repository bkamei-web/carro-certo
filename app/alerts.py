"""Price / offer alerts (round 28, item 2): a buyer asks to be told
when a model gains a qualified dealer offer or its price drops, and
the app e-mails them — once per new fact, never as a repeated nag.

Design rules (Breno's spec, 2026-12-09):
- Capture is one click: e-mail + model, no account, no password. The
  alert is per MODEL (family), with the buyer's city/UF stored so a
  regional offer can be mentioned as such.
- A fact fires ONLY against the snapshot taken when the alert was
  created (or last notified): (a) a qualified offer appears where
  none was notified; (b) the qualified offer price falls by at least
  max(3%, R$ 1.000) vs the last notified price; (c) the model's
  lowest price in the 0 km listings base changes.
- At most ONE e-mail per subscriber per model per week. The snapshot
  moves only when an e-mail is actually sent, so a fact suppressed
  by the weekly cap (or by a failed send) is retried at the next
  evaluation instead of being silently swallowed.
- Evaluation runs at the end of a dealer-ads sweep (after the
  qualification recompute) and at the end of a 0 km collection. It
  never runs inside /api/simulate and changes nothing there.
- Sending goes through app/notify.send_email (Brevo first), the same
  path orders use. Every e-mail carries the fact, the sweep date,
  the ad/model link and a one-click unsubscribe link (token-scoped,
  no login).

The mechanism is live but its firing depends on sweeps/collections
actually running — the sweep cadence is a separate decision (held
for 2026-12-14); this module changes no schedule.

Round 31 adds context to the e-mail: every drop states its size in
R$ and %, a new qualified offer states its discount vs the model's
lowest list price, and — when the model's own 0 km base supports it
(>= MEDIAN_MIN_N ads in the 90 days up to the base's newest 0 km
listing) — the fact is compared with that 90-day median. No context
is ever invented: a thin base simply omits the comparison.
"""
from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone

log = logging.getLogger("carrocerto.alerts")

WEEK = timedelta(days=7)
DROP_PCT = 0.03      # offer drop must reach 3% of the notified price…
DROP_ABS = 1000.0    # …or R$ 1.000 — whichever is LARGER (spec)
MEDIAN_MIN_N = 10    # round 31: min 0 km ads for the 90-day median context

SCHEMA = """
CREATE TABLE IF NOT EXISTS price_alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL, family_id TEXT NOT NULL, version_id TEXT,
  brand TEXT, model TEXT, cidade TEXT, uf TEXT,
  token TEXT NOT NULL UNIQUE, active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, last_sent_at TEXT,
  last_offer_price REAL, last_list_price REAL,
  UNIQUE(email, family_id));
"""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def _parse_dt(s) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None


def ensure_schema(con) -> None:
    con.execute(SCHEMA)


def _norm(brand: str | None, model: str | None) -> tuple[str, str]:
    from .dealer_ads.qualify import _norm_key
    return _norm_key(brand or "", model or "")


def current_offer(con, brand: str | None, model: str | None) -> dict | None:
    """The model's qualified offer right now, or None. The registry
    only counts while the newest sweep is fresh (the same C3 rule the
    display follows): a stale registry is not a fact."""
    from .dealer_ads import qualify
    fresh, _ = qualify.sweep_freshness(con)
    if not fresh:
        return None
    key = _norm(brand, model)
    for (b, m), row in qualify.load_registry(con).items():
        if _norm(b, m) == key and row.get("preco_oferta"):
            return row
    return None


def lowest_new_price(con, family_id: str) -> float | None:
    """The model's lowest asking price in the app's own 0 km base
    (real listings, condition='new'). None when the base has none."""
    row = con.execute(
        "SELECT MIN(asking_price) AS p FROM listings "
        "WHERE family_id=? AND condition='new' AND synthetic=0",
        (family_id,)).fetchone()
    return row["p"] if row else None


def median_new_price_90d(con, family_id: str) -> tuple[float, int, str] | None:
    """(median, n, anchor date) of the model's 0 km asking prices in
    the app's own base over the 90 days up to its newest 0 km listing
    — the base's own clock, the same MAX(listed_on) notion the used
    valuation uses. None when fewer than MEDIAN_MIN_N ads fall in the
    window: a thin base says nothing, and the round-31 e-mail context
    is then omitted rather than invented."""
    from datetime import date
    row = con.execute(
        "SELECT MAX(listed_on) AS m FROM listings "
        "WHERE family_id=? AND condition='new' AND synthetic=0",
        (family_id,)).fetchone()
    anchor = row["m"] if row else None
    if not anchor:
        return None
    try:
        anchor_d = date.fromisoformat(str(anchor)[:10])
    except ValueError:
        return None
    start = (anchor_d - timedelta(days=90)).isoformat()
    rows = con.execute(
        "SELECT asking_price FROM listings WHERE family_id=? "
        "AND condition='new' AND synthetic=0 AND asking_price>0 "
        "AND listed_on>=? AND listed_on<=? ORDER BY asking_price",
        (family_id, start, anchor_d.isoformat())).fetchall()
    prices = [r[0] for r in rows]
    if len(prices) < MEDIAN_MIN_N:
        return None
    n = len(prices)
    mid = n // 2
    med = prices[mid] if n % 2 else (prices[mid - 1] + prices[mid]) / 2
    return med, n, anchor_d.isoformat()


def _snapshot(con, family_id: str, brand, model) -> tuple[float | None, float | None]:
    offer = current_offer(con, brand, model)
    return (offer["preco_oferta"] if offer else None,
            lowest_new_price(con, family_id))


def subscribe(con, email: str, family_id: str, version_id: str | None = None,
              cidade: str | None = None, uf: str | None = None,
              now: datetime | None = None) -> dict | None:
    """Create (or reactivate) an alert. The snapshot starts at what is
    true TODAY: subscribing never fires for facts that already exist.
    Returns the alert row, or None when the family does not exist."""
    ensure_schema(con)
    fam = con.execute("SELECT family_id, brand, model FROM used_families "
                      "WHERE family_id=?", (family_id,)).fetchone()
    if fam is None:
        return None
    offer_price, list_price = _snapshot(con, family_id, fam["brand"], fam["model"])
    now = now or _now()
    con.execute(
        """INSERT INTO price_alerts (email, family_id, version_id, brand, model,
             cidade, uf, token, active, created_at, last_sent_at,
             last_offer_price, last_list_price)
           VALUES (?,?,?,?,?,?,?,?,1,?,NULL,?,?)
           ON CONFLICT(email, family_id) DO UPDATE SET
             active=1, version_id=excluded.version_id,
             cidade=excluded.cidade, uf=excluded.uf,
             last_offer_price=excluded.last_offer_price,
             last_list_price=excluded.last_list_price""",
        (email.strip(), family_id, version_id, fam["brand"], fam["model"],
         (cidade or "").strip() or None, (uf or "").strip().upper() or None,
         secrets.token_urlsafe(24), _iso(now), offer_price, list_price))
    return get(con, email.strip(), family_id)


def get(con, email: str, family_id: str) -> dict | None:
    ensure_schema(con)
    row = con.execute("SELECT * FROM price_alerts WHERE email=? AND family_id=?",
                      (email, family_id)).fetchone()
    return dict(row) if row else None


def unsubscribe(con, token: str) -> dict | None:
    """Deactivate the alert a token names. Returns the row (for the
    confirmation page) or None when the token is unknown."""
    if not token:
        return None
    ensure_schema(con)
    row = con.execute("SELECT * FROM price_alerts WHERE token=?", (token,)).fetchone()
    if row is None:
        return None
    con.execute("UPDATE price_alerts SET active=0 WHERE id=?", (row["id"],))
    return dict(con.execute("SELECT * FROM price_alerts WHERE id=?",
                            (row["id"],)).fetchone())


def _facts(alert: dict, offer_price, list_price) -> list[tuple[str, dict]]:
    """New facts of one alert vs its snapshot, as (kind, detail)."""
    out = []
    snap_offer, snap_list = alert["last_offer_price"], alert["last_list_price"]
    if offer_price is not None and snap_offer is None:
        out.append(("oferta_nova", {"preco": offer_price}))
    elif offer_price is not None and snap_offer is not None:
        drop = snap_offer - offer_price
        if drop >= max(DROP_PCT * snap_offer, DROP_ABS):
            out.append(("oferta_caiu", {"de": snap_offer, "para": offer_price,
                                        "queda_rs": drop,
                                        "queda_pct": drop / snap_offer * 100}))
    if list_price is not None and snap_list is not None and list_price != snap_list:
        out.append(("tabela_mudou", {"de": snap_list, "para": list_price,
                                     "delta_rs": list_price - snap_list,
                                     "delta_pct": (list_price - snap_list)
                                     / snap_list * 100}))
    elif list_price is not None and snap_list is None:
        out.append(("tabela_mudou", {"de": None, "para": list_price}))
    return out


def _brl(v) -> str:
    return "R$ " + f"{v:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v) -> str:
    """Round 31: a percentage in pt-BR with one decimal, sign-free —
    the direction word (abaixo/acima, caiu/subiu) carries the sign."""
    return f"{abs(v):.1f}".replace(".", ",") + "%"


def _dmy(iso: str | None) -> str:
    d = _parse_dt(iso)
    return d.strftime("%d/%m/%Y") if d else ""


def _email_text(alert: dict, facts, offer: dict | None, base_url: str,
                ctx=None) -> tuple[str, str]:
    from . import orders
    base = base_url or orders.public_url()
    nome = f"{alert['brand']} {alert['model']}".strip()
    lines = [f"Você pediu para ser avisado sobre o {nome}. Tem novidade:"]
    sweep = _dmy(offer.get("varredura_em")) if offer else ""
    for kind, d in facts:
        if kind == "oferta_nova":
            desc = ""
            if offer and offer.get("desconto_pct"):
                desc = f" ({_pct(offer['desconto_pct'])} abaixo da tabela)"
            lines.append(
                f"- Surgiu uma oferta anunciada qualificada: {nome} a partir de "
                f"{_brl(d['preco'])}{desc}, anunciado por {offer.get('n_anunciantes') or '?'} "
                f"concessionárias" + (f" (varredura de {sweep})" if sweep else "") + ".")
        elif kind == "oferta_caiu":
            queda = ""
            if d.get("queda_rs") is not None:
                queda = (f" — queda de {_brl(d['queda_rs'])} "
                         f"({_pct(d['queda_pct'])})")
            lines.append(
                f"- A oferta anunciada do {nome} caiu de {_brl(d['de'])} "
                f"para {_brl(d['para'])}" + (f" (varredura de {sweep})" if sweep else "")
                + queda + ".")
        elif kind == "tabela_mudou":
            if d["de"] is None:
                lines.append(
                    f"- O {nome} entrou na base de anúncios 0 km, com o menor "
                    f"preço em {_brl(d['para'])}.")
            else:
                delta = ""
                if d.get("delta_rs"):
                    verbo = "caiu" if d["delta_rs"] < 0 else "subiu"
                    delta = (f" — {verbo} {_brl(abs(d['delta_rs']))} "
                             f"({_pct(d['delta_pct'])})")
                lines.append(
                    f"- O menor preço do {nome} na base de anúncios 0 km mudou "
                    f"de {_brl(d['de'])} para {_brl(d['para'])}" + delta + ".")
    # Round 31 — the 90-day median context, only when the base
    # supports it (ctx is None for a thin base; nothing is invented).
    if ctx:
        med, n, _anchor = ctx
        ref = None
        if offer and any(k in ("oferta_nova", "oferta_caiu") for k, _ in facts):
            ref = offer.get("preco_oferta")
        if ref is None:
            for k, d in facts:
                if k == "tabela_mudou":
                    ref = d["para"]
        if ref:
            diff = (ref / med - 1) * 100
            if diff <= -0.05:
                pos = f"{_pct(diff)} abaixo dela"
            elif diff >= 0.05:
                pos = f"{_pct(diff)} acima dela"
            else:
                pos = "praticamente igual a ela"
            lines.append(
                f"Para comparar: a mediana dos anúncios 0 km do {nome} na "
                f"nossa base, nos últimos 90 dias, é {_brl(med)} "
                f"({n} anúncios) — o preço de agora está {pos}.")
    lines.append("")
    lines.append("Preço anunciado em publicidade não é garantia de preço: "
                 "confirme com a concessionária e leve o anúncio na conversa.")
    if offer and offer.get("anuncio_url"):
        lines.append(f"Ver um anúncio: {offer['anuncio_url']}")
    if base:
        lines.append(f"Ver o {nome} no Carro Certo: {base}/")
        lines.append("")
        lines.append(f"Não quer mais avisos deste modelo? Cancele em 1 clique: "
                     f"{base}/api/alerts/unsubscribe?token={alert['token']}")
    return f"Carro Certo: novidade no {nome}", "\n".join(lines)


def _default_send(to: str, subject: str, text: str) -> bool:
    from . import notify
    _, ok, detail = notify.send_email(to, subject, text)
    if not ok:
        log.warning("alert e-mail to %s not sent: %s", to, detail)
    return ok


def evaluate_and_notify(con, now: datetime | None = None, send=None,
                        base_url: str = "") -> dict:
    """Compare every active alert with the world as it is now and
    e-mail the ones with a new fact. `send(to, subject, text) -> bool`
    is injectable so tests never send real mail. The snapshot (and
    last_sent_at) move only on a successful send."""
    ensure_schema(con)
    now = now or _now()
    send = send or _default_send
    out = {"avaliados": 0, "enviados": 0, "fatos": 0}
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM price_alerts WHERE active=1 ORDER BY id")]
    for alert in rows:
        out["avaliados"] += 1
        offer = current_offer(con, alert["brand"], alert["model"])
        offer_price = offer["preco_oferta"] if offer else None
        list_price = lowest_new_price(con, alert["family_id"])
        facts = _facts(alert, offer_price, list_price)
        if not facts:
            continue
        out["fatos"] += 1
        last = _parse_dt(alert["last_sent_at"])
        if last is not None and now - last < WEEK:
            continue  # weekly cap: the snapshot stays, the fact is retried later
        # Round 31: the 90-day median context is computed only for an
        # alert that is actually about to be e-mailed.
        ctx = median_new_price_90d(con, alert["family_id"])
        subject, text = _email_text(alert, facts, offer, base_url, ctx)
        if not send(alert["email"], subject, text):
            continue  # snapshot stays: retried at the next evaluation
        con.execute(
            "UPDATE price_alerts SET last_offer_price=?, last_list_price=?, "
            "last_sent_at=? WHERE id=?",
            (offer_price, list_price, _iso(now), alert["id"]))
        out["enviados"] += 1
    if out["enviados"]:
        log.info("price alerts: %d sent of %d evaluated", out["enviados"], out["avaliados"])
    return out
