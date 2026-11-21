"""WhatsApp Business Cloud API channel for the Carro Certo agent.

Meta app setup (WhatsApp > Configuration):
  Callback URL  https://<your-domain>/webhooks/whatsapp
  Verify token  = WHATSAPP_VERIFY_TOKEN
  Subscribe to the "messages" field.

Environment:
  WHATSAPP_TOKEN            permanent System User access token (whatsapp_business_messaging)
  WHATSAPP_PHONE_NUMBER_ID  the business number's Phone Number ID
  WHATSAPP_VERIFY_TOKEN     any random string, also typed in the Meta app
  WHATSAPP_APP_SECRET       App Secret, used to check X-Hub-Signature-256
  WHATSAPP_GRAPH_VERSION    default v25.0
"""
from __future__ import annotations
import hashlib
import hmac
import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
import httpx
from . import db

log = logging.getLogger("carrocerto.whatsapp")
router = APIRouter()

GRAPH = "https://graph.facebook.com"
MAX_LEN = 4000  # WhatsApp text body limit is 4096; keep a margin
RESET_WORDS = {"recomeçar", "recomecar", "reiniciar", "começar de novo", "comecar de novo"}
DELETE_WORDS = {"apagar meus dados", "excluir meus dados", "apagar dados"}
NON_TEXT_REPLY = ("Por enquanto eu só leio mensagens de texto. Pode me escrever o que precisa? "
                  "Ex.: \"Quero um SUV até 150 mil e tenho um Onix 2020 na troca\".")
ERROR_REPLY = "Tive um problema para responder agora. Pode mandar sua mensagem de novo em alguns instantes?"

_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("WHATSAPP_WORKERS", "8")))
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()
_agent = None

SQL = """CREATE TABLE IF NOT EXISTS wa_processed (message_id TEXT PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"""


def cfg(name, default=""):
    return os.environ.get(name, default)


# ---------------- helpers ----------------
def session_id_for(wa_id: str) -> str:
    """Phone numbers are personal data (LGPD): sessions are keyed by a salted hash, not the number."""
    salt = cfg("WHATSAPP_APP_SECRET") or "carrocerto"
    return "wa:" + hashlib.sha256(f"{salt}:{wa_id}".encode()).hexdigest()[:24]


def valid_signature(raw: bytes, header: str | None, secret: str) -> bool:
    if not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[7:])


def to_whatsapp(text: str) -> str:
    """Claude writes Markdown; WhatsApp uses *bold*, _italic_, ~strike~ and no headings or tables."""
    t = re.sub(r"\*\*(.+?)\*\*", r"*\1*", text)
    t = re.sub(r"__(.+?)__", r"_\1_", t)
    t = re.sub(r"^#{1,6}\s*(.+)$", r"*\1*", t, flags=re.M)
    t = re.sub(r"^\s*[-*]\s+", "• ", t, flags=re.M)
    t = re.sub(r"^\|?[\s:\-|]+\|?$", "", t, flags=re.M)        # table separator rows
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1: \2", t)  # links
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def split_message(text: str, limit: int = MAX_LEN) -> list[str]:
    parts, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > limit:
            cut = para.rfind(" ", 0, limit) if " " in para[:limit] else limit
            parts.append(para[:cut].strip())
            para = para[cut:].strip()
        if len(cur) + len(para) + 2 > limit and cur:
            parts.append(cur.strip())
            cur = ""
        cur += para + "\n\n"
    if cur.strip():
        parts.append(cur.strip())
    return parts or [""]


def first_time(message_id: str) -> bool:
    """Webhooks are delivered at least once; process each message id only once."""
    with db.session() as con:
        con.execute(SQL)
        cur = con.execute("INSERT OR IGNORE INTO wa_processed (message_id) VALUES (?)", (message_id,))
        return cur.rowcount == 1


# ---------------- Graph API ----------------
def _post(payload: dict):
    url = f"{GRAPH}/{cfg('WHATSAPP_GRAPH_VERSION', 'v25.0')}/{cfg('WHATSAPP_PHONE_NUMBER_ID')}/messages"
    r = httpx.post(url, json=payload, timeout=20, headers={"Authorization": f"Bearer {cfg('WHATSAPP_TOKEN')}"})
    if r.status_code >= 400:
        log.warning("WhatsApp API %s: %s", r.status_code, r.text[:500])
    return r


def mark_read_typing(message_id: str):
    _post({"messaging_product": "whatsapp", "status": "read", "message_id": message_id, "typing_indicator": {"type": "text"}})


def send_text(to: str, body: str):
    for chunk in split_message(to_whatsapp(body)):
        _post({"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
               "type": "text", "text": {"preview_url": False, "body": chunk}})


# ---------------- processing ----------------
def _lock_for(wa_id):
    with _locks_guard:
        return _locks.setdefault(wa_id, threading.Lock())


def _get_agent():
    global _agent
    if _agent is None:
        from .agent import CarroCertoAgent
        _agent = CarroCertoAgent()
    return _agent


def _delete_session(sid):
    from .agent import SESSIONS_SQL
    with db.session() as con:
        con.execute(SESSIONS_SQL)
        con.execute("DELETE FROM agent_sessions WHERE id=?", (sid,))


def handle_message(msg: dict, contact_name: str | None = None):
    wa_id, mid = msg["from"], msg["id"]
    with _lock_for(wa_id):  # one conversation turn at a time per buyer, in arrival order
        try:
            mark_read_typing(mid)
            if msg.get("type") == "text":
                text = msg["text"]["body"].strip()
            elif msg.get("type") == "interactive":
                it = msg["interactive"]
                text = (it.get("button_reply") or it.get("list_reply") or {}).get("title", "")
            elif msg.get("type") == "button":
                text = msg["button"].get("text", "")
            else:
                send_text(wa_id, NON_TEXT_REPLY)
                return
            sid = session_id_for(wa_id)
            low = text.lower()
            if low in DELETE_WORDS:
                _delete_session(sid)
                send_text(wa_id, "Pronto: apaguei a nossa conversa e os dados que você me passou. Se quiser recomeçar, é só mandar uma mensagem.")
                return
            if low in RESET_WORDS:
                _delete_session(sid)
                send_text(wa_id, "Vamos do zero. Em que estado você mora e como vai usar o carro no dia a dia?")
                return
            send_text(wa_id, _get_agent().reply(sid, text))
        except Exception:
            log.exception("failed to handle WhatsApp message %s", mid)
            try:
                send_text(wa_id, ERROR_REPLY)
            except Exception:
                log.exception("failed to send error reply")


def _messages(payload: dict):
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            if change.get("field") != "messages":
                continue
            value = change.get("value", {})
            if value.get("metadata", {}).get("phone_number_id") not in (None, cfg("WHATSAPP_PHONE_NUMBER_ID")):
                continue  # another number on the same app
            names = {c.get("wa_id"): c.get("profile", {}).get("name") for c in value.get("contacts", [])}
            for m in value.get("messages", []):  # value.statuses (sent/delivered/read) are ignored
                yield m, names.get(m.get("from"))


# ---------------- routes ----------------
@router.get("/webhooks/whatsapp")
def verify(mode: str = Query(None, alias="hub.mode"), token: str = Query(None, alias="hub.verify_token"),
           challenge: str = Query(None, alias="hub.challenge")):
    expected = cfg("WHATSAPP_VERIFY_TOKEN")
    if mode == "subscribe" and expected and token and hmac.compare_digest(token, expected):
        return PlainTextResponse(challenge or "")
    raise HTTPException(403, "verification failed")


@router.post("/webhooks/whatsapp")
async def receive(request: Request):
    secret = cfg("WHATSAPP_APP_SECRET")
    if not secret:
        raise HTTPException(503, "WHATSAPP_APP_SECRET not configured")
    raw = await request.body()
    if not valid_signature(raw, request.headers.get("x-hub-signature-256"), secret):
        raise HTTPException(401, "invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "invalid json")
    for msg, name in _messages(payload):
        if msg.get("id") and msg.get("from") and first_time(msg["id"]):
            _pool.submit(handle_message, msg, name)
    return {"ok": True}  # answer fast: Meta retries slow or failed deliveries
