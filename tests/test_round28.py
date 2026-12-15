"""Round 28 — the two consumer improvements Breno approved on
2026-12-09 ("Manda bala"), per
~/workspace/carro-certo/especificacao-fluxo-rapido-e-alerta.md:

ITEM 4 — quick flow (web/index.html only; the simulate API and the
scoring do not change): a fresh profile lands on ONE entry screen
(budget chips + free field, body-type chips, city, optional declared
preference), "Ver meus carros" simulates with only what was answered,
and the results refine progressively — one question at a time, in
impact order (troca, entrada+parcela, lugares+câmbio, uso, renda) —
with dismissal moving a question to the slim bar for good. The
rounds 26-27 rule holds by construction: an unanswered field
produces no claim about it.

ITEM 2 — price/offer alerts (app/alerts.py): capture persists with a
snapshot of today's facts; evaluation fires ONLY on a new fact vs
the snapshot (qualified offer appears; offer drop >= max(3%,
R$ 1.000); lowest 0 km price changes), at most one e-mail per model
per week, snapshot moving only on a successful send, unsubscribed
alerts never firing. Sends are injected fakes — no real mail, ever.

The page tests run the page's own functions in node with stubbed
leaf helpers, following the round-26/27 harness pattern; the alert
tests run against an in-memory SQLite database.
"""
import os
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


def _slice(start, end):
    i = PAGE.index(start)
    j = PAGE.index(end, i)
    return PAGE[i:j]


def _line(marker):
    i = PAGE.index(marker)
    return PAGE[i:PAGE.index("\n", i)]


# The page's own small helpers + the round-28 blocks, verbatim.
HELPERS = "\n".join([
    _line("const UFS="),
    _slice("const get=", "/* ---------- API ---------- */"),
    _slice("function payloadState()", "async function simulate()"),
    _slice("const fid=", "const dl="),
    _line("const dl="),
    _slice("function cityIn(", "/* ---------- CPF"),
    "const loadEntradaSug=()=>{};",
    "const casaMes=m=>m.total;",
    _slice("const QBANDS=", "/* ---------- Round 28, item 4: progressive refinement"),
    _slice("let REF_FX=", "/* ---------- Round 28, item 2: price/offer alert capture"),
    _slice("function alertFamily(", "function oHero()"),
])


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


STATE_JS = """
let CATALOGO=[{id:'by-dolphin-mini-gl',brand:'BYD',model:'Dolphin Mini',version:'GL'}];
let FAM=[{family_id:'by-dolphin-mini',brand:'BYD',model:'Dolphin Mini',first_year:2024,last_year:2026},
         {family_id:'hy-hb20',brand:'Hyundai',model:'HB20',first_year:2016,last_year:2026}];
let S={p:{comprador:'',regime:'',vd:null,cidade:'',uf:'',reg:'',uso:'',kmMes:null,pessoas:null,sete_lugares:false,pcd:false,corp:[],cambio:'',comb:'',recarga:false,pr:{},orc:null,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:false,brand:'',family_id:'',ano:null,km:null,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:true,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R=null;
"""


# ---------- item 4: the quick entry ----------

def test_quick_entry_renders_three_questions_and_options():
    _run(HELPERS + STATE_JS + """
const html=oQuick();
for (const want of ['Ver meus carros','Até R$ 120 mil','Acima de R$ 350 mil','Sem preferência',
                    'Já tem um carro em mente','Prefere o formulário completo, com todas as perguntas?',
                    'data-qgo','data-qfull','Onde você mora?','Que tipo de carro?'])
  if (!html.includes(want)) { console.error('quick entry missing: '+want); process.exit(1); }
""")


def test_quick_entry_chips_reflect_the_answers():
    _run(HELPERS + STATE_JS + """
S.ui.qb='180000'; S.p.orc=180000; S.ui.qbd='suv'; S.p.corp=['suv','suvm','suvg'];
const html=oQuick();
if (!html.includes('aria-pressed="true" data-qb="180000"')) { console.error('budget chip not pressed'); process.exit(1); }
if (!html.includes('aria-pressed="true" data-qbd="suv"')) { console.error('body chip not pressed'); process.exit(1); }
""")


def test_quick_payload_carries_only_what_was_answered():
    _run(HELPERS + STATE_JS + """
S.p.orc=180000; S.p.corp=['suv','suvm','suvg']; S.p.uf='SP'; S.p.cidade='São Paulo';
const body=payloadState();
if (body.p.orc!==180000 || body.p.uf!=='SP' || body.p.cidade!=='São Paulo') { console.error('answers lost'); process.exit(1); }
if (JSON.stringify(body.p.corp)!=='["suv","suvm","suvg"]') { console.error('corp wrong'); process.exit(1); }
// The backend-defaulted sections omit their null keys entirely (round 21):
for (const k of ['prazo','tarifas','descVista']) if (k in body.f) { console.error('f.'+k+' leaked as a key'); process.exit(1); }
for (const k of ['kwh','kwh_pub','emplac','anos','seg','assinatura']) if (k in body.c) { console.error('c.'+k+' leaked as a key'); process.exit(1); }
// And nothing was invented for the unanswered profile fields:
if (body.p.renda!==null || body.p.parcMax!==null || body.p.cash!==null || body.p.kmMes!==null) { console.error('an unanswered field gained a value'); process.exit(1); }
""")


# ---------- item 4: progressive refinement ----------

R_JS = """
R={recs:[{id:'a',dentro_do_perfil:true},{id:'b',dentro_do_perfil:false}],
   car:{id:'a',brand:'BYD',model:'Dolphin Mini',version:'GL'},
   finance:{chosen:'cdc',options:[{id:'cdc',n:48,parc:2103,down:30000,total:130944}]},
   costs:{monthly:{total:3301,parc:2103,ins:514,ipva:397,fuel:200,service:88}},
   used:null};
"""


def test_refine_badge_meter_and_first_question():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.p.corp=['suv']; S.ui.qbd='suv'; S.p.uf='SP';
const html=refineHTML();
if (!html.includes('Ranking inicial — com 3 respostas')) { console.error('badge missing'); process.exit(1); }
if (!html.includes('Perfil 38% completo')) { console.error('meter wrong: '+html); process.exit(1); }
if (!html.includes('Tem um carro para entrar no negócio?')) { console.error('first question should be troca'); process.exit(1); }
if (html.includes('data-rdone="renda"')) { console.error('renda must not be the current question'); process.exit(1); }
""")


def test_refine_questions_come_in_impact_order():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.ui.qbd='suv'; S.p.uf='SP';
// troca answered via state (tem + family + year):
S.u.tem=true; S.u.brand='Hyundai'; S.u.family_id='hy-hb20'; S.u.ano=2020;
let html=refineHTML();
if (!html.includes('data-rdone="entrada"')) { console.error('second question should be entrada: '+html); process.exit(1); }
S.ui.refAns=['entrada'];
html=refineHTML();
if (!html.includes('data-rdone="lugares"')) { console.error('third should be lugares'); process.exit(1); }
S.ui.refAns=['entrada','lugares','uso'];
html=refineHTML();
if (!html.includes('data-rdone="renda"')) { console.error('last should be renda'); process.exit(1); }
S.ui.refAns=['entrada','lugares','uso','renda'];
html=refineHTML();
if (html.includes('refcard') || html.includes('Ranking inicial')) { console.error('complete profile must show neither card nor badge'); process.exit(1); }
""")


def test_refine_dismissal_moves_question_to_the_bar():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.ui.qbd='suv'; S.p.uf='SP';
S.ui.refOff=['troca'];
const html=refineHTML();
if (html.includes('data-rdone="troca"')) { console.error('dismissed question is still the card'); process.exit(1); }
if (!html.includes('data-rdone="entrada"')) { console.error('next question should surface'); process.exit(1); }
if (!html.includes('data-ropen="troca"')) { console.error('dismissed question missing from the bar'); process.exit(1); }
if (!html.includes('Continue refinando')) { console.error('bar label missing'); process.exit(1); }
""")


def test_refine_no_claims_for_unanswered_fields():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.ui.qbd='suv'; S.p.uf='SP';
// renda/parcMax/cash all null: no income share, no limit language.
const html=refineHTML();
if (html.includes('% da renda')) { console.error('income claim leaked: '+html); process.exit(1); }
if (html.includes('acima do limite')) { console.error('limit claim leaked'); process.exit(1); }
if (refEffect('renda')!=='') { console.error('renda effect must be empty without renda'); process.exit(1); }
// entrada answered: the effect line reports the installment of the plan car.
S.ui.refAns=['troca']; S.p.cash=30000; S.p.parcMax=2500;
const fx=refEffect('entrada');
if (!fx.includes('48×') || !fx.includes('2.103')) { console.error('entrada effect wrong: '+fx); process.exit(1); }
""")


def test_refine_hidden_outside_quick_mode():
    _run(HELPERS + STATE_JS + R_JS + """
S.ui.quick=false;
if (refineHTML()!=='') { console.error('refinement must not render for wizard profiles'); process.exit(1); }
""")


# ---------- item 2: alert capture (client) ----------

def test_alert_box_states():
    _run(HELPERS + STATE_JS + """
const car={id:'by-dolphin-mini-gl',brand:'BYD',model:'Dolphin Mini'};
const html=alertBox(car);
if (!html.includes('Avisar quando surgir oferta ou o preço cair')) { console.error('capture copy missing'); process.exit(1); }
if (!html.includes('data-alert-send="by-dolphin-mini"')) { console.error('capture not bound to the family'); process.exit(1); }
S.ui.alerts={'by-dolphin-mini':'ana@exemplo.com'};
const done=alertBox(car);
if (!done.includes('Alerta ativo') || !done.includes('ana@exemplo.com')) { console.error('active state wrong: '+done); process.exit(1); }
if (alertBox({id:'zz',brand:'Sem',model:'Familia'})!=='') { console.error('unknown model must render no capture'); process.exit(1); }
""")


# ---------- item 2: alerts (server) ----------

from app import alerts, db  # noqa: E402

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


def _con():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(db.SCHEMA)
    con.execute(
        "INSERT INTO used_families (family_id, brand, model, body, first_year,"
        " last_year, ref_new_price, dep_rate, brand_origin, aliases)"
        " VALUES ('by-dolphin-mini','BYD','Dolphin Mini','hatch',2024,2026,"
        "118990,0.12,'cn','dolphin mini')")
    return con


def _sweep(con, preco=None, when=None):
    """A fresh finished sweep; optionally the model's qualified offer."""
    when = when or NOW
    iso = when.isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO dealer_ad_runs (source, started_at, finished_at, ads_seen,"
        " ads_new, ads_updated, queries, status) VALUES ('apify',?,?,10,10,0,1,'ok')",
        (iso, iso))
    if preco is not None:
        con.execute("DELETE FROM dealer_offers")
        con.execute(
            "INSERT INTO dealer_offers (brand, model, preco_oferta, n_anunciantes,"
            " varredura_em, calculado_em) VALUES ('BYD','Dolphin Mini',?,5,?,?)",
            (preco, iso, iso))


def _listing(con, price):
    con.execute(
        "INSERT INTO listings (source, external_id, family_id, model_year, km,"
        " uf, seller_type, asking_price, listed_on, synthetic, condition)"
        " VALUES ('webmotors-0km', ?, 'by-dolphin-mini', 2026, 0, 'SP',"
        " 'dealer', ?, '2026-12-09', 0, 'new')",
        (f"ad-{price}", price))


class _Send:
    def __init__(self, ok=True):
        self.sent = []
        self.ok = ok

    def __call__(self, to, subject, text):
        self.sent.append((to, subject, text))
        return self.ok


def test_subscribe_snapshots_todays_facts_and_stays_silent():
    con = _con()
    _sweep(con, preco=100000)
    _listing(con, 110000)
    row = alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini",
                           cidade="Belo Horizonte", uf="MG", now=NOW)
    assert row["last_offer_price"] == 100000 and row["last_list_price"] == 110000
    assert row["cidade"] == "Belo Horizonte" and row["uf"] == "MG" and row["token"]
    send = _Send()
    out = alerts.evaluate_and_notify(con, now=NOW, send=send)
    assert out["enviados"] == 0 and send.sent == []  # nothing NEW yet


def test_offer_appearing_fires_once_with_unsubscribe_link():
    con = _con()
    _sweep(con)  # fresh sweep, no offer yet
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    send = _Send()
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0
    _sweep(con, preco=90000)
    out = alerts.evaluate_and_notify(con, now=NOW, send=send, base_url="https://app.exemplo")
    assert out["enviados"] == 1 and len(send.sent) == 1
    to, subject, text = send.sent[0]
    assert to == "ana@exemplo.com" and "Dolphin Mini" in subject
    assert "R$ 90.000" in text and "oferta anunciada qualificada" in text
    assert "https://app.exemplo/api/alerts/unsubscribe?token=" in text
    row = alerts.get(con, "ana@exemplo.com", "by-dolphin-mini")
    assert row["last_offer_price"] == 90000 and row["last_sent_at"] is not None
    # The same fact never fires twice.
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0
    assert len(send.sent) == 1


def test_offer_drop_needs_three_pct_or_a_thousand():
    con = _con()
    _sweep(con, preco=100000)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    send = _Send()
    _sweep(con, preco=97500)  # -2.5% / -R$ 2.500: below max(3%, R$ 1.000)
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0
    _sweep(con, preco=96900)  # -3.1%: fires
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 1
    assert "caiu de R$ 100.000 para R$ 96.900" in send.sent[0][2]


def test_offer_drop_small_prices_use_the_absolute_floor():
    con = _con()
    _sweep(con, preco=20000)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    send = _Send()
    _sweep(con, preco=19200)  # -4% but only -R$ 800 < R$ 1.000: no fire
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0
    _sweep(con, preco=18900)  # -R$ 1.100 >= R$ 1.000: fires
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 1


def test_lowest_new_price_change_fires():
    con = _con()
    _sweep(con)
    _listing(con, 110000)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    send = _Send()
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0
    _listing(con, 105000)
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 1
    assert "de R$ 110.000 para R$ 105.000" in send.sent[0][2]
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0


def test_weekly_cap_blocks_and_the_fact_survives():
    con = _con()
    _sweep(con)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    con.execute("UPDATE price_alerts SET last_sent_at=?", (NOW.isoformat(timespec="seconds"),))
    _sweep(con, preco=90000)
    send = _Send()
    out = alerts.evaluate_and_notify(con, now=NOW + timedelta(days=3), send=send)
    assert out["enviados"] == 0 and send.sent == []
    row = alerts.get(con, "ana@exemplo.com", "by-dolphin-mini")
    assert row["last_offer_price"] is None  # snapshot did NOT move under the cap
    out = alerts.evaluate_and_notify(con, now=NOW + timedelta(days=8), send=send)
    assert out["enviados"] == 1  # the same fact fires once the week passes


def test_failed_send_keeps_the_snapshot():
    con = _con()
    _sweep(con)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    _sweep(con, preco=90000)
    bad = _Send(ok=False)
    assert alerts.evaluate_and_notify(con, now=NOW, send=bad)["enviados"] == 0
    row = alerts.get(con, "ana@exemplo.com", "by-dolphin-mini")
    assert row["last_offer_price"] is None and row["last_sent_at"] is None
    good = _Send()
    assert alerts.evaluate_and_notify(con, now=NOW, send=good)["enviados"] == 1


def test_unsubscribed_alert_never_fires():
    con = _con()
    _sweep(con)
    row = alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    assert alerts.unsubscribe(con, row["token"])["active"] == 0
    assert alerts.unsubscribe(con, "token-inexistente") is None
    _sweep(con, preco=90000)
    send = _Send()
    assert alerts.evaluate_and_notify(con, now=NOW, send=send)["enviados"] == 0


def test_subscribe_unknown_family_is_none():
    con = _con()
    assert alerts.subscribe(con, "ana@exemplo.com", "familia-que-nao-existe", now=NOW) is None


def test_alert_endpoints_roundtrip(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr("app.main.ADMIN_TOKEN", "test-token")
    email = "teste-rodada28@exemplo.com"
    with TestClient(app) as client:
        r = client.post("/api/alerts", json={"email": "invalido", "family_id": "hy-hb20"})
        assert r.status_code == 422
        r = client.post("/api/alerts", json={"email": email, "family_id": "nao-existe"})
        assert r.status_code == 404
        r = client.post("/api/alerts", json={"email": email, "family_id": "hy-hb20",
                                             "cidade": "São Paulo", "uf": "SP"})
        assert r.status_code == 200 and r.json()["ok"] is True
        with db.session() as con:
            row = alerts.get(con, email, "hy-hb20")
        assert row and row["active"] == 1
        r = client.get("/api/alerts/unsubscribe", params={"token": "bogus"})
        assert r.status_code == 404
        r = client.get("/api/alerts/unsubscribe", params={"token": row["token"]})
        assert r.status_code == 200 and "Alerta cancelado" in r.text
        with db.session() as con:
            assert alerts.get(con, email, "hy-hb20")["active"] == 0
        # The admin audit surface requires the token and lists the alert.
        assert client.get("/api/admin/alerts").status_code in (401, 403, 422)
        r = client.get("/api/admin/alerts", headers={"x-admin-token": "test-token"})
        assert r.status_code == 200
        mine = [a for a in r.json()["alertas"] if a["email"] == email]
        assert mine and mine[0]["family_id"] == "hy-hb20" and mine[0]["active"] == 0
