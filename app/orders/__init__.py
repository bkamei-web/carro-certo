"""Pedido sem negociação: o cliente fecha pelo preço nacional da montadora e a concessionária parceira só dá o aceite.

Fluxo
  1. O cliente fecha o pedido no app: versão, preço nacional (oferta oficial vigente ou tabela), emplacamento,
     valor do usado calculado pelo Carro Certo e forma de pagamento.
  2. O pedido vai para uma concessionária parceira da marca, primeiro a da cidade e do estado do cliente
     (Lei 6.729, art. 5º § 2º: quem vende para cliente de outra área divide a margem com a concessionária local).
  3. A concessionária aceita o preço do carro novo e o valor do usado (sujeito a vistoria) ou recusa, dentro do prazo
     (CARROCERTO_DEALER_SLA_HOURS, padrão 4 h). Recusa ou prazo vencido: o pedido segue para a próxima.
  4. Depois do aceite, o painel do pedido mostra as tarefas até a entrega.

Dados pessoais (LGPD): nome e contato do cliente ficam cifrados e só são mostrados à concessionária depois do aceite.
"""
from __future__ import annotations
import json
import logging
import os
import secrets
import threading
from datetime import datetime, timedelta, timezone
from .. import db
from ..integrations import privacy

log = logging.getLogger("carrocerto.orders")
SLA_HOURS = float(os.environ.get("CARROCERTO_DEALER_SLA_HOURS", "4"))
PUBLIC_URL = os.environ.get("CARROCERTO_PUBLIC_URL", "").rstrip("/")
REGRET_DAYS = 7  # CDC art. 49: compra fora do estabelecimento

SCHEMA = """
CREATE TABLE IF NOT EXISTS dealers (
  id TEXT PRIMARY KEY, nome TEXT NOT NULL, grupo TEXT, marcas TEXT NOT NULL, uf TEXT NOT NULL, cidade TEXT NOT NULL,
  whatsapp TEXT, email TEXT, ativo INTEGER DEFAULT 1, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS orders (
  id TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, status TEXT NOT NULL,
  car_id TEXT NOT NULL, car_label TEXT NOT NULL, brand TEXT NOT NULL, preco REAL NOT NULL, preco_origem TEXT, preco_fonte TEXT,
  emplacamento REAL, troca TEXT, pagamento TEXT, interesses TEXT, uf TEXT NOT NULL, cidade TEXT NOT NULL,
  cliente_nome TEXT, cliente_contato TEXT, dealer_id TEXT, tarefas TEXT);
CREATE TABLE IF NOT EXISTS order_offers (
  token TEXT PRIMARY KEY, order_id TEXT NOT NULL, dealer_id TEXT NOT NULL, sent_at TEXT NOT NULL, deadline TEXT NOT NULL,
  decided_at TEXT, decision TEXT CHECK (decision IN ('aceito','recusado','expirado')), motivo TEXT);
CREATE INDEX IF NOT EXISTS ix_offers_order ON order_offers(order_id);
CREATE TABLE IF NOT EXISTS order_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT NOT NULL, at TEXT NOT NULL, what TEXT NOT NULL);
"""

STATUS = {
    "aguardando_concessionaria": "Aguardando o aceite da concessionária",
    "sem_concessionaria": "Procurando concessionária parceira na sua região",
    "aceito": "Concessionária aceitou o preço e a troca",
    "cancelado": "Pedido cancelado",
    "entregue": "Carro entregue",
}

# Tasks after the order. "parceiro" = what still has to be connected before the task runs inside the app.
TASKS = [
    ("aceite", "Aceite da concessionária no preço e na troca", None),
    ("sinal", "Sinal da reserva via Pix, devolvido se você desistir no prazo", "Mercado Pago"),
    ("credito", "Aprovação do financiamento", "Credere"),
    ("vistoria", "Vistoria do seu usado", None),
    ("seguro", "Seguro ativo antes da entrega", "123Seguro"),
    ("contrato", "Contrato assinado digitalmente", "Clicksign"),
    ("emplacamento", "Emplacamento e documentos", None),
    ("entrega", "Entrega agendada", None),
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.replace(microsecond=0).isoformat()


def ensure_schema():
    with db.session() as con:
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(orders)")}
        if "comprador" not in cols:  # direct sale: who buys (company, MEI, rural producer) and the documents the automaker asks for
            con.execute("ALTER TABLE orders ADD COLUMN comprador TEXT")


def _event(con, order_id: str, what: str):
    con.execute("INSERT INTO order_events (order_id, at, what) VALUES (?,?,?)", (order_id, _iso(_now()), what))


# ---------------- dealers ----------------
def _brands(s: str) -> list[str]:
    return [b.strip().lower() for b in (s or "").split(",") if b.strip()]


def add_dealer(d: dict) -> dict:
    ensure_schema()
    did = d.get("id") or secrets.token_hex(4)
    marcas = d["marcas"] if isinstance(d["marcas"], str) else ",".join(d["marcas"])
    with db.session() as con:
        con.execute("""INSERT OR REPLACE INTO dealers (id, nome, grupo, marcas, uf, cidade, whatsapp, email, ativo)
                       VALUES (?,?,?,?,?,?,?,?,?)""",
                    (did, d["nome"], d.get("grupo"), marcas, d["uf"].upper(), d["cidade"], d.get("whatsapp"), d.get("email"),
                     1 if d.get("ativo", True) else 0))
    return {"id": did}


def update_dealer(did: str, d: dict) -> dict:
    """Edit a partner dealer. Deactivating it hands its unanswered orders to the next dealer right away."""
    ensure_schema()
    marcas = d["marcas"] if isinstance(d["marcas"], str) else ",".join(d["marcas"])
    with db.session() as con:
        cur = con.execute("""UPDATE dealers SET nome=?, grupo=?, marcas=?, uf=?, cidade=?, whatsapp=?, email=?, ativo=? WHERE id=?""",
                          (d["nome"], d.get("grupo"), marcas, d["uf"].upper(), d["cidade"], d.get("whatsapp"), d.get("email"),
                           1 if d.get("ativo", True) else 0, did))
        if not cur.rowcount:
            raise LookupError("Concessionária não encontrada")
        moved = []
        if not d.get("ativo", True):
            now = _iso(_now())
            moved = [r[0] for r in con.execute("SELECT order_id FROM order_offers WHERE dealer_id=? AND decision IS NULL", (did,))]
            con.execute("UPDATE order_offers SET decision='expirado', decided_at=?, motivo='Concessionária desativada' "
                        "WHERE dealer_id=? AND decision IS NULL", (now, did))
            for oid in moved:
                _event(con, oid, "Concessionária desativada; pedido segue para a próxima")
    for oid in moved:
        route(oid)
    return {"id": did, "pedidos_redirecionados": len(moved)}


def list_dealers() -> list[dict]:
    ensure_schema()
    with db.session() as con:
        return [dict(r) for r in con.execute("SELECT * FROM dealers ORDER BY uf, cidade, nome")]


def candidates(brand: str, uf: str, cidade: str, exclude: set[str]) -> list[dict]:
    """Active partner dealers of the brand: same city first, then same state, then elsewhere (margin is shared)."""
    b, c = brand.lower(), (cidade or "").strip().lower()
    out = [d for d in list_dealers() if d["ativo"] and b in _brands(d["marcas"]) and d["id"] not in exclude]
    out.sort(key=lambda d: (d["uf"] != uf, d["cidade"].strip().lower() != c, d["nome"]))
    return out


# ---------------- notifications ----------------
def public_url() -> str:
    """CARROCERTO_PUBLIC_URL, or the domain Railway gives the service, so links in messages always work."""
    if PUBLIC_URL:
        return PUBLIC_URL
    dom = os.environ.get("RAILWAY_PUBLIC_DOMAIN", "")
    return f"https://{dom}" if dom else ""


def _link(path: str) -> str:
    return f"{public_url()}{path}"


def notify_dealer(con, oid: str, d: dict, car_label: str, token: str):
    from .. import notify
    link = _link("/concessionaria/" + token)
    text = (f"Carro Certo: novo pedido de {car_label} pelo preço nacional da montadora, sem negociação.\n"
            f"Aceite ou recuse o preço e a troca em até {SLA_HOURS:g} h: {link}\n"
            f"Sem resposta no prazo, o pedido segue para outra concessionária.")
    res = notify.notify([d.get("whatsapp"), d.get("email")], f"Novo pedido Carro Certo: {car_label}", text,
                        os.environ.get("WHATSAPP_TEMPLATE_DEALER") or None, [car_label, f"{SLA_HOURS:g}", link])
    _event(con, oid, f"Aviso à {d['nome']}: {notify.describe(res)}")
    return res


def notify_customer(con, o: dict, dealer_name: str):
    from .. import notify
    link = _link("/pedido/" + o["id"])
    text = f"Carro Certo: a {dealer_name} aceitou o seu pedido do {o['car_label']}. Veja os próximos passos: {link}"
    res = notify.notify([privacy.decrypt(o["cliente_contato"])], f"Pedido aceito: {o['car_label']}", text,
                        os.environ.get("WHATSAPP_TEMPLATE_CUSTOMER") or None, [dealer_name, o["car_label"], link])
    _event(con, o["id"], f"Aviso ao cliente: {notify.describe(res)}")
    return res


def resend(oid: str) -> list:
    """Sends the pending dealer notice again (admin button)."""
    with db.session() as con:
        off = con.execute("SELECT * FROM order_offers WHERE order_id=? AND decision IS NULL", (oid,)).fetchone()
        if not off:
            raise ValueError("Este pedido não está esperando resposta de concessionária")
        d = dict(con.execute("SELECT * FROM dealers WHERE id=?", (off["dealer_id"],)).fetchone())
        o = _row(con, oid)
        return notify_dealer(con, oid, d, o["car_label"], off["token"])


def test_dealer(did: str) -> list:
    from .. import notify
    with db.session() as con:
        r = con.execute("SELECT * FROM dealers WHERE id=?", (did,)).fetchone()
    if not r:
        raise LookupError("Concessionária não encontrada")
    d = dict(r)
    text = "Carro Certo: mensagem de teste. Se você recebeu, os avisos de novos pedidos vão chegar por aqui."
    return notify.notify([d.get("whatsapp"), d.get("email")], "Teste de aviso Carro Certo", text,
                         os.environ.get("WHATSAPP_TEMPLATE_DEALER") or None,
                         ["carro de teste", f"{SLA_HOURS:g}", _link("/admin")])


# ---------------- orders ----------------
def create(car: dict, preco: dict, emplacamento: float, troca: dict | None, pagamento: dict, uf: str, cidade: str,
           nome: str, contato: str, interesses: list[str] | None = None, comprador: dict | None = None) -> dict:
    ensure_schema()
    oid = secrets.token_urlsafe(12)
    now = _iso(_now())
    with db.session() as con:
        if comprador:  # the CNPJ or state registration is personal data for a rural producer: kept encrypted like the name
            comprador = {**comprador, "documento": privacy.encrypt(comprador["documento"]) if comprador.get("documento") else None,
                         "razao_social": privacy.encrypt(comprador["razao_social"]) if comprador.get("razao_social") else None,
                         **{k: privacy.encrypt(comprador[k]) for k in ("email", "endereco", "cep") if comprador.get(k)}}
        con.execute("""INSERT INTO orders (id, created_at, updated_at, status, car_id, car_label, brand, preco, preco_origem, preco_fonte,
                       emplacamento, troca, pagamento, interesses, uf, cidade, cliente_nome, cliente_contato, comprador)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (oid, now, now, "sem_concessionaria", car["id"], f"{car['brand']} {car['model']} {car['version']}", car["brand"],
                     preco["preco"], preco.get("origem"), preco.get("fonte"), emplacamento, json.dumps(troca) if troca else None,
                     json.dumps(pagamento), json.dumps(interesses or []), uf, cidade.strip(),
                     privacy.encrypt(nome.strip()), privacy.encrypt(contato.strip()), json.dumps(comprador) if comprador else None))
        _event(con, oid, f"Pedido criado: {comprador['tipo'].lower()}" if comprador else "Pedido criado pelo preço nacional")
    route(oid)
    return view(oid)


def _row(con, oid):
    r = con.execute("SELECT * FROM orders WHERE id = ?", (oid,)).fetchone()
    return dict(r) if r else None


def route(oid: str) -> str | None:
    """Send the order to the next partner dealer that has not seen it yet. Returns the offer token, or None."""
    with db.session() as con:
        o = _row(con, oid)
        if not o or o["status"] in ("aceito", "cancelado", "entregue"):
            return None
        tried = {r[0] for r in con.execute("SELECT dealer_id FROM order_offers WHERE order_id = ?", (oid,))}
    nxt = candidates(o["brand"], o["uf"], o["cidade"], tried)
    with db.session() as con:
        if not nxt:
            con.execute("UPDATE orders SET status='sem_concessionaria', dealer_id=NULL, updated_at=? WHERE id=?", (_iso(_now()), oid))
            _event(con, oid, "Nenhuma concessionária parceira disponível; equipe Carro Certo avisada")
            return None
        d = nxt[0]
        token = secrets.token_urlsafe(16)
        now = _now()
        con.execute("INSERT INTO order_offers (token, order_id, dealer_id, sent_at, deadline) VALUES (?,?,?,?,?)",
                    (token, oid, d["id"], _iso(now), _iso(now + timedelta(hours=SLA_HOURS))))
        con.execute("UPDATE orders SET status='aguardando_concessionaria', dealer_id=?, updated_at=? WHERE id=?", (d["id"], _iso(now), oid))
        _event(con, oid, f"Enviado para {d['nome']} ({d['cidade']}/{d['uf']}), prazo de {SLA_HOURS:g} h")
    with db.session() as con:
        notify_dealer(con, oid, d, o["car_label"], token)
    return token


def expire_due() -> int:
    """Offers past their deadline with no answer expire and the order moves to the next dealer."""
    ensure_schema()
    now = _iso(_now())
    with db.session() as con:
        due = [dict(r) for r in con.execute("SELECT token, order_id FROM order_offers WHERE decision IS NULL AND deadline < ?", (now,))]
        for r in due:
            con.execute("UPDATE order_offers SET decision='expirado', decided_at=? WHERE token=?", (now, r["token"]))
            _event(con, r["order_id"], "Prazo da concessionária venceu sem resposta")
    for r in due:
        route(r["order_id"])
    return len(due)


def decide(token: str, aceito: bool, motivo: str | None = None) -> dict:
    expire_due()
    with db.session() as con:
        off = con.execute("SELECT * FROM order_offers WHERE token = ?", (token,)).fetchone()
        if not off:
            raise LookupError("Pedido não encontrado")
        if off["decision"]:
            raise ValueError("Este pedido já foi respondido ou o prazo venceu")
        now = _iso(_now())
        con.execute("UPDATE order_offers SET decision=?, decided_at=?, motivo=? WHERE token=?",
                    ("aceito" if aceito else "recusado", now, (motivo or "")[:300] or None, token))
        dealer = con.execute("SELECT * FROM dealers WHERE id = ?", (off["dealer_id"],)).fetchone()
        if aceito:
            con.execute("UPDATE orders SET status='aceito', updated_at=? WHERE id=?", (now, off["order_id"]))
            _event(con, off["order_id"], f"{dealer['nome']} aceitou o preço nacional e o valor da troca")
        else:
            _event(con, off["order_id"], f"{dealer['nome']} recusou" + (f": {motivo[:120]}" if motivo else ""))
        o = _row(con, off["order_id"])
    if aceito:
        with db.session() as con:
            notify_customer(con, o, dealer["nome"])
    else:
        route(off["order_id"])
    return dealer_view(token)


def cancel(oid: str) -> dict:
    with db.session() as con:
        o = _row(con, oid)
        if not o:
            raise LookupError("Pedido não encontrado")
        if o["status"] in ("cancelado", "entregue"):
            raise ValueError("Pedido já encerrado")
        now = _iso(_now())
        con.execute("UPDATE orders SET status='cancelado', updated_at=? WHERE id=?", (now, oid))
        con.execute("UPDATE order_offers SET decision='expirado', decided_at=? WHERE order_id=? AND decision IS NULL", (now, oid))
        _event(con, oid, "Cancelado pelo cliente")
    return view(oid)


def _tasks(o: dict) -> list[dict]:
    done = set(json.loads(o["tarefas"] or "[]"))
    if o["status"] in ("aceito", "entregue"):
        done.add("aceite")
    troca = json.loads(o["troca"]) if o["troca"] else None
    out = []
    for tid, titulo, parceiro in TASKS:
        if tid == "vistoria" and not troca:
            continue
        status = "feito" if tid in done else ("em_andamento" if tid == "aceite" and o["status"] == "aguardando_concessionaria" else "pendente")
        out.append({"id": tid, "titulo": titulo, "status": status,
                    "nota": f"Em breve pelo app, com {parceiro}. Até lá, a concessionária combina com você." if parceiro and status != "feito" else None})
    return out


def _buyer(o, reveal: bool):
    """Who buys and the documents to bring. The CNPJ / state registration and company name show to the dealer only after acceptance."""
    c = json.loads(o["comprador"]) if o.get("comprador") else None
    if not c:
        return None
    out = {"tipo": c["tipo"], "regime": c["regime"], "documentos": c["documentos"], "desconto_pct": c.get("desconto_pct")}
    if reveal:
        out["documento"] = privacy.decrypt(c["documento"]) if c.get("documento") else None
        out["razao_social"] = privacy.decrypt(c["razao_social"]) if c.get("razao_social") else None
        for k in ("email", "endereco", "cep"):  # step-7 form fields, encrypted with the buyer
            if c.get(k):
                out[k] = privacy.decrypt(c[k])
    return out


def view(oid: str) -> dict:
    """Customer view of the order (the order id is the customer's private link)."""
    expire_due()
    with db.session() as con:
        o = _row(con, oid)
        if not o:
            raise LookupError("Pedido não encontrado")
        ev = [dict(r) for r in con.execute("SELECT at, what FROM order_events WHERE order_id=? AND what NOT LIKE 'Aviso %' ORDER BY id", (oid,))]
        off = con.execute("SELECT deadline FROM order_offers WHERE order_id=? AND decision IS NULL", (oid,)).fetchone()
        d = con.execute("SELECT nome, cidade, uf FROM dealers WHERE id=?", (o["dealer_id"],)).fetchone() if o["dealer_id"] else None
    troca = json.loads(o["troca"]) if o["troca"] else None
    total = o["preco"] + (o["emplacamento"] or 0)
    criado = datetime.fromisoformat(o["created_at"])
    return {"id": o["id"], "status": o["status"], "status_texto": STATUS.get(o["status"], o["status"]),
            "carro": o["car_label"], "car_id": o["car_id"], "preco": o["preco"], "preco_origem": o["preco_origem"], "preco_fonte": o["preco_fonte"],
            "emplacamento": o["emplacamento"], "total": total, "troca": troca,
            "a_pagar": total - (troca["valor_liquido"] if troca else 0), "pagamento": json.loads(o["pagamento"] or "{}"),
            "interesses": json.loads(o["interesses"] or "[]"), "cidade": o["cidade"], "uf": o["uf"],
            "concessionaria": dict(d) if d else None, "prazo_resposta": off["deadline"] if off else None,
            "tarefas": _tasks(o), "historico": ev, "criado_em": o["created_at"], "comprador": _buyer(o, True),
            "arrependimento_ate": _iso(criado + timedelta(days=REGRET_DAYS)),
            "link": _link("/pedido/" + o["id"])}


def dealer_view(token: str) -> dict:
    """What the dealer sees before answering: car, price, trade-in. Customer name and contact only after acceptance."""
    expire_due()
    with db.session() as con:
        off = con.execute("SELECT * FROM order_offers WHERE token = ?", (token,)).fetchone()
        if not off:
            raise LookupError("Pedido não encontrado")
        o = _row(con, off["order_id"])
        d = con.execute("SELECT nome, cidade, uf FROM dealers WHERE id=?", (off["dealer_id"],)).fetchone()
    troca = json.loads(o["troca"]) if o["troca"] else None
    out = {"concessionaria": dict(d), "carro": o["car_label"], "preco": o["preco"], "preco_origem": o["preco_origem"],
           "preco_fonte": o["preco_fonte"], "emplacamento": o["emplacamento"], "troca": troca,
           "pagamento": json.loads(o["pagamento"] or "{}"), "cidade": o["cidade"], "uf": o["uf"],
           "prazo": off["deadline"], "decisao": off["decision"], "pedido_status": o["status"],
           "comprador": _buyer(o, off["decision"] == "aceito")}
    if off["decision"] == "aceito":
        out["cliente"] = {"nome": privacy.decrypt(o["cliente_nome"]), "contato": privacy.decrypt(o["cliente_contato"])}
    return out


def mark_task(oid: str, task: str, done: bool = True) -> dict:
    if task not in {t[0] for t in TASKS}:
        raise ValueError("Tarefa desconhecida")
    with db.session() as con:
        o = _row(con, oid)
        if not o:
            raise LookupError("Pedido não encontrado")
        s = set(json.loads(o["tarefas"] or "[]"))
        s.add(task) if done else s.discard(task)
        status = "entregue" if task == "entrega" and done else o["status"]
        con.execute("UPDATE orders SET tarefas=?, status=?, updated_at=? WHERE id=?", (json.dumps(sorted(s)), status, _iso(_now()), oid))
        _event(con, oid, f"Tarefa {'concluída' if done else 'reaberta'}: {dict((t[0], t[1]) for t in TASKS)[task]}")
    return view(oid)


def admin_list(limit: int = 200) -> list[dict]:
    ensure_schema()
    expire_due()
    with db.session() as con:
        rows = [dict(r) for r in con.execute(
            """SELECT o.id, o.created_at, o.status, o.car_label, o.preco, o.uf, o.cidade, d.nome AS concessionaria
               FROM orders o LEFT JOIN dealers d ON d.id = o.dealer_id ORDER BY o.created_at DESC LIMIT ?""", (limit,))]
        for r in rows:
            r["status_texto"] = STATUS.get(r["status"], r["status"])
            last = con.execute("SELECT at, what FROM order_events WHERE order_id=? AND what LIKE 'Aviso %' ORDER BY id DESC LIMIT 1",
                               (r["id"],)).fetchone()
            r["ultimo_aviso"] = dict(last) if last else None
    return rows


def start_scheduler(every_seconds: int = 300):
    def loop():
        import time
        while True:
            try:
                expire_due()
            except Exception as e:
                log.warning("expire_due: %s", e)
            time.sleep(every_seconds)
    threading.Thread(target=loop, daemon=True, name="orders-sla").start()
