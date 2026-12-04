"""Notifications to dealers and customers: e-mail (any SMTP provider) and WhatsApp (Meta Cloud API).

E-mail (set all to enable):
  SMTP_HOST, SMTP_PORT (587 = STARTTLS, 465 = SSL), SMTP_USER, SMTP_PASSWORD, EMAIL_FROM ("Carro Certo <pedidos@seudominio.com.br>")
  Works with Gmail (app password), Resend, Brevo, SendGrid, Amazon SES and others.

WhatsApp (uses WHATSAPP_TOKEN and WHATSAPP_PHONE_NUMBER_ID from app/whatsapp.py):
  A business-initiated message outside a 24 h conversation only arrives as an approved template (Meta rule).
  WHATSAPP_TEMPLATE_DEALER    template for a new order, body with 3 variables: {{1}} car, {{2}} hours to answer, {{3}} link
  WHATSAPP_TEMPLATE_CUSTOMER  template for an accepted order, body with 3 variables: {{1}} dealer, {{2}} car, {{3}} link
  WHATSAPP_TEMPLATE_LANG      default pt_BR
  Without a template, a plain text is tried; Meta only delivers it if the person wrote to the business in the last 24 h.

Every attempt returns (channel, ok, detail) so the order history and the admin show what happened.
"""
from __future__ import annotations
import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage

log = logging.getLogger("carrocerto.notify")


def _env(n, d=""):
    return os.environ.get(n, d)


def email_configured() -> bool:
    return all(_env(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_FROM"))


def whatsapp_configured() -> bool:
    return bool(_env("WHATSAPP_TOKEN") and _env("WHATSAPP_PHONE_NUMBER_ID"))


def status() -> dict:
    return {"email": email_configured(),
            "whatsapp": whatsapp_configured(),
            "whatsapp_templates": {"concessionaria": _env("WHATSAPP_TEMPLATE_DEALER") or None,
                                   "cliente": _env("WHATSAPP_TEMPLATE_CUSTOMER") or None}}


def is_email(s: str | None) -> bool:
    return bool(s and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", s.strip()))


def phone_e164(s: str | None) -> str | None:
    """Brazilian numbers typed any way → digits with country code (WhatsApp format)."""
    d = re.sub(r"\D", "", s or "")
    if len(d) in (10, 11):
        d = "55" + d
    return d if 12 <= len(d) <= 15 else None


def send_email(to: str, subject: str, text: str) -> tuple[str, bool, str]:
    if not email_configured():
        return ("email", False, "e-mail não configurado (SMTP_HOST, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM)")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = _env("EMAIL_FROM"), to.strip(), subject
    msg.set_content(text)
    port = int(_env("SMTP_PORT", "587"))
    try:
        if port == 465:
            srv = smtplib.SMTP_SSL(_env("SMTP_HOST"), port, timeout=20, context=ssl.create_default_context())
        else:
            srv = smtplib.SMTP(_env("SMTP_HOST"), port, timeout=20)
            srv.starttls(context=ssl.create_default_context())
        with srv:
            srv.login(_env("SMTP_USER"), _env("SMTP_PASSWORD"))
            srv.send_message(msg)
        return ("email", True, "enviado")
    except Exception as e:
        log.warning("email failed: %s", e)
        return ("email", False, f"falha no envio: {type(e).__name__}: {str(e)[:160]}")


def send_whatsapp(to: str, text: str, template: str | None = None, params: list[str] | None = None) -> tuple[str, bool, str]:
    if not whatsapp_configured():
        return ("whatsapp", False, "WhatsApp não configurado (WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID)")
    num = phone_e164(to)
    if not num:
        return ("whatsapp", False, "número inválido; use DDD + número")
    from .whatsapp import _post, to_whatsapp
    if template:
        payload = {"messaging_product": "whatsapp", "to": num, "type": "template",
                   "template": {"name": template, "language": {"code": _env("WHATSAPP_TEMPLATE_LANG", "pt_BR")},
                                "components": [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in (params or [])]}]}}
    else:
        payload = {"messaging_product": "whatsapp", "recipient_type": "individual", "to": num, "type": "text",
                   "text": {"preview_url": False, "body": to_whatsapp(text)[:4000]}}
    try:
        r = _post(payload)
    except Exception as e:
        return ("whatsapp", False, f"falha de conexão: {type(e).__name__}")
    if r.status_code >= 400:
        try:
            err = r.json().get("error", {})
            detail = f"Meta recusou ({err.get('code')}): {err.get('message', '')[:140]}"
        except ValueError:
            detail = f"Meta recusou (HTTP {r.status_code})"
        return ("whatsapp", False, detail)
    note = "aceito pela Meta" + ("" if template else "; sem modelo aprovado, só chega se a pessoa escreveu nas últimas 24 h")
    return ("whatsapp", True, note)


def notify(contacts: list[str | None], subject: str, text: str, template: str | None = None,
           params: list[str] | None = None) -> list[tuple[str, bool, str]]:
    """Sends through every channel the contacts allow: e-mail for addresses, WhatsApp for phone numbers."""
    out = []
    for c in contacts:
        if not c:
            continue
        if is_email(c):
            out.append(send_email(c, subject, text))
        else:
            out.append(send_whatsapp(c, text, template, params))
    if not out:
        out.append(("nenhum", False, "sem e-mail ou WhatsApp cadastrado"))
    return out


def describe(results: list[tuple[str, bool, str]]) -> str:
    name = {"email": "e-mail", "whatsapp": "WhatsApp", "nenhum": "aviso"}
    return "; ".join(f"{name.get(c, c)} {'enviado' if ok else 'não enviado'} ({d})" for c, ok, d in results)
