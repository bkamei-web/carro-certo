"""Personal data handling for integrations (LGPD).

- CPF: validated, kept encrypted in the session only until the pre-analysis is sent, then erased.
  Claude never sees the number: incoming messages are redacted before they enter the conversation history.
- Plates: cached reports are keyed by a salted hash.
- Consents: every bureau/bank query is preceded by an explicit consent, recorded with purpose and text version.
"""
from __future__ import annotations
import hashlib
import logging
import os
import re
from datetime import datetime
from cryptography.fernet import Fernet, InvalidToken
from .. import db

log = logging.getLogger("carrocerto.privacy")
CONSENT_VERSION = "2026-11-25"
CONSENT_TEXT = {
    "consulta_veicular": "Autorizo o Carro Certo a consultar o histórico do veículo desta placa (leilão, sinistro, roubo e furto, gravame e débitos) "
                         "em bases de dados veiculares, para avaliar o carro na troca.",
    "pre_analise_credito": "Autorizo o Carro Certo, como correspondente bancário, a enviar meu CPF, renda e os dados da compra aos bancos parceiros "
                           "para uma pré-análise de financiamento, incluindo consulta a birôs de crédito pelos bancos. Pré-análise não é aprovação.",
}

import secrets  # noqa: E402
from ..config import persistent_secret  # noqa: E402

# From the environment if set; otherwise generated on first start and kept on the data volume (see config.py).
_key = persistent_secret("CARROCERTO_VAULT_KEY", lambda: Fernet.generate_key().decode())
_fernet = Fernet(_key.encode() if isinstance(_key, str) else _key)
_SALT = persistent_secret("CARROCERTO_HASH_SALT", lambda: secrets.token_hex(32))

CPF_RE = re.compile(r"(?<!\d)(\d{3})\.?\s?(\d{3})\.?\s?(\d{3})\s?-?\s?(\d{2})(?!\d)")
PLATE_RE = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9][0-9]{2}$")  # old LLLNNNN and Mercosul LLLNLNN


def cpf_valid(cpf: str) -> bool:
    d = re.sub(r"\D", "", cpf or "")
    if len(d) != 11 or d == d[0] * 11:
        return False
    for n in (9, 10):
        s = sum(int(d[i]) * (n + 1 - i) for i in range(n))
        if int(d[n]) != (s * 10 % 11) % 10:
            return False
    return True


def mask_cpf(cpf: str) -> str:
    d = re.sub(r"\D", "", cpf)
    return f"***.***.***-{d[-2:]}"


def normalize_plate(plate: str) -> str | None:
    p = re.sub(r"[^A-Za-z0-9]", "", plate or "").upper()
    return p if PLATE_RE.match(p) else None


def mask_plate(plate: str) -> str:
    return f"{plate[:3]}-{plate[3]}***"


def digest(value: str) -> str:
    return hashlib.sha256(f"{_SALT}:{value}".encode()).hexdigest()[:32]


def encrypt(value: str) -> str:
    return _fernet.encrypt(value.encode()).decode()


def decrypt(token: str) -> str | None:
    try:
        return _fernet.decrypt(token.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def redact_cpfs(text: str, vault: dict) -> str:
    """Replaces valid CPFs in a buyer message with a placeholder and stores them encrypted in the session vault."""
    def sub(m):
        raw = "".join(m.groups())
        if not cpf_valid(raw):
            return m.group(0)
        vault["cpf"] = encrypt(raw)
        vault["cpf_hint"] = mask_cpf(raw)
        return f"[CPF recebido e protegido: {mask_cpf(raw)}]"
    return CPF_RE.sub(sub, text)


SQL = """CREATE TABLE IF NOT EXISTS consents (id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT, purpose TEXT, text_version TEXT,
         text TEXT, granted_at TEXT)"""


def record_consent(subject: str, purpose: str) -> dict:
    """subject: session id or other pseudonymous id (never the CPF itself)."""
    now = datetime.now().isoformat(timespec="seconds")
    with db.session() as con:
        con.execute(SQL)
        con.execute("INSERT INTO consents (subject, purpose, text_version, text, granted_at) VALUES (?,?,?,?,?)",
                    (subject, purpose, CONSENT_VERSION, CONSENT_TEXT[purpose], now))
    return {"purpose": purpose, "version": CONSENT_VERSION, "granted_at": now}
