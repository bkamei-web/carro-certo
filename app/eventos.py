"""Round 32, Fase A — funnel instrumentation (audit Seção 4).

Privacy-light by construction: the ONLY thing ever stored is a daily
counter per (evento, dimensao, dia) in `eventos_dia`. There is no raw
event log, no IP, no user-agent, no session/user identifier and no
profile data — the beacon payload is exactly {evento, dimensao} and
both fields must come from the closed lists below. Anything off-list
is silently discarded by the caller (no error leaks to the client).

Aggregation happens at write time with an atomic UPSERT increment, so
the table holds one row per event/dimension/day, never one per visit.
"""
from __future__ import annotations

from datetime import date

# Closed list (audit Seção 4.2): event -> set of allowed dimensions.
# "" is the "no dimension" value for events that carry none.
EVENTOS: dict[str, set[str]] = {
    "inicio_view": {""},
    "rapido_envio": {""},
    "completo_inicio": {""},
    "wizard_passo": {"voce", "uso", "mes", "prio"},
    "simulate_ok": {"rapido", "completo", "refino"},
    "carros_view": {"rapido", "completo", "refino"},
    "refino_resposta": {"troca", "entrada", "lugares", "uso", "renda"},
    "plano_view": {""},
    "escolher": {""},
    "reserva_inicio": {""},
    "pedido_enviado": {""},
    "alerta_criado": {""},
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS eventos_dia (
  evento TEXT NOT NULL,
  dimensao TEXT NOT NULL DEFAULT '',
  dia TEXT NOT NULL,
  n INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (evento, dimensao, dia)
);
"""


def ensure_schema(con) -> None:
    con.execute(SCHEMA)


def registrar(con, evento, dimensao="") -> bool:
    """Validate against the closed list and atomically bump today's
    counter. Returns True when the event was counted; anything else
    (unknown event, dimension not allowed for it, non-string values)
    is discarded and returns False — the caller never surfaces this."""
    if not isinstance(evento, str) or evento not in EVENTOS:
        return False
    if dimensao is None:
        dimensao = ""
    if not isinstance(dimensao, str) or dimensao not in EVENTOS[evento]:
        return False
    ensure_schema(con)
    con.execute(
        "INSERT INTO eventos_dia (evento, dimensao, dia, n) VALUES (?, ?, ?, 1) "
        "ON CONFLICT (evento, dimensao, dia) DO UPDATE SET n = n + 1",
        (evento, dimensao, date.today().isoformat()),
    )
    return True


def contadores(con) -> list[dict]:
    """All daily counters, oldest day first — the admin read surface."""
    ensure_schema(con)
    return [dict(r) for r in con.execute(
        "SELECT evento, dimensao, dia, n FROM eventos_dia "
        "ORDER BY dia, evento, dimensao")]
