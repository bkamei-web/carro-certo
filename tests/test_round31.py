"""Round 31 — Wave 1 transparency items (no transaction layer).

1. Public badge methodology: the offers block explains, in consumer
   language, how an offer qualifies (cluster of >= 3 advertisers
   within +-5%, 30-day recency, sanity ceiling, 0 km cross-check),
   and the switch-block header carries the short version.
2. Auditable monthly-cost decomposition: a "Premissas e fontes"
   block renders ONLY fields already in the simulate response
   (chosen finance option + its note, BCB rates block, insurance
   estimate vs the user's own quote, IPVA rate/rule/UF, ANP fuel
   prices or the user's own prices, service estimate). No number or
   premise changes; a field the buyer did not inform produces no
   claim (the round-26/27 doctrine — the block never mentions income).
3. Alert with context: the alert e-mail states every drop in R$ and
   %, a new offer states its discount vs list, and — only when the
   model's own 0 km base has >= 10 ads in the 90 days up to its
   newest listing — compares the new price with that 90-day median.
4. Monetary value of announced conditions: free IPVA is worth the
   plan car's own estimated annual IPVA, free registration R$ 400
   (MG reference), taxa zero keeps its installment recomputation and
   gains the interest saved over the term; the block sums them as
   "beneficios_total" for DISPLAY only. The switch block's triggers
   (installment >= R$ 150/month or >= 8%) and every other output are
   pinned byte-identical with the new keys stripped.
5. Used-car bands with declared validity: the valuation states its
   base (number of comparable ads, newest ad date) and a displayed
   7-day validity. No median math or channel factor changes.
"""
import json
import os
import sqlite3
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

import pytest

from app import alerts, db, pricing
from app.dealer_ads import qualify
from app.main import EMPLAC_VALOR_REF, _oferta_condicoes, _ofertas_display

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


# ---------------- item 4 (server): condition reference values ----------------

def _row(**kw):
    base = {"taxa_zero_lojas": 0, "bonus_lojas": 0, "bonus_rs": None,
            "ipva_gratis_lojas": 0, "emplac_gratis_lojas": 0}
    base.update(kw)
    return base


def test_condicoes_valor_ref_ipva_e_emplacamento():
    e = _row(ipva_gratis_lojas=2, emplac_gratis_lojas=3,
             bonus_lojas=2, bonus_rs=3000)
    c = _oferta_condicoes(e)
    # No IPVA context (e.g. the switch block's presence check): the
    # IPVA perk carries no value; registration always carries the
    # R$ 400 MG reference; the bonus keeps its announced value.
    assert "valor_ref" not in c["ipva_gratis"]
    assert c["emplac_gratis"]["valor_ref"] == EMPLAC_VALOR_REF == 400
    assert c["bonus"]["valor"] == 3000
    # With the plan car's own estimated annual IPVA, the perk is
    # worth exactly that (rounded for display).
    c = _oferta_condicoes(e, ipva_ano=4820.4)
    assert c["ipva_gratis"]["valor_ref"] == 4820
    # No IPVA due (PcD exemption / zero rate): no value claim at all.
    c = _oferta_condicoes(e, ipva_ano=0)
    assert "valor_ref" not in c["ipva_gratis"]


def test_condicoes_below_two_advertisers_stay_out():
    c = _oferta_condicoes(_row(ipva_gratis_lojas=1, emplac_gratis_lojas=1),
                          ipva_ano=5000)
    assert c == {}


# ---------------- item 4 (server): display sum + trigger invariance ----------

def _wipe(con):
    con.execute("DELETE FROM dealer_ads")
    con.execute("DELETE FROM dealer_ad_runs")
    con.execute("DELETE FROM dealer_offers")
    con.execute("DELETE FROM dealer_offer_quarantine")


_seq = [2000]


def _ad(con, brand, model, page, price, *, started, tz=0, ipva=0, emplac=0,
        bonus=None):
    _seq[0] += 1
    aid = f"r31-{_seq[0]}"
    con.execute(
        """INSERT INTO dealer_ads (source, ad_archive_id, query, brand, model,
             platform, page_name, page_id, ad_text, title, cta_text, link_url,
             ad_library_url, creative_type, media_urls, started_on, ended_on,
             is_active, first_seen, last_seen, raw_json, preco_anunciado,
             preco_de, parcela_anunciada, prazo_parcelas, taxa_zero, bonus_rs,
             ipva_gratis, emplac_gratis, preco_confianca, valores_extraidos,
             local_inferido, provavel_usado, canal_direto)
           VALUES ('t', ?, ?, ?, ?, 'instagram', ?, ?, 'texto', 'titulo', '',
             '', ?, 'IMAGE', '[]', ?, NULL, 1, ?, ?, '{}', ?, NULL, NULL, NULL,
             ?, ?, ?, ?, 'alta', '[]', NULL, 0, 0)""",
        (aid, f"{brand} {model}", brand, model, page, f"pid-{page}",
         f"https://www.facebook.com/ads/library/?id={aid}", started,
         started + "T00:00:00+00:00", "2026-12-08T10:00:00+00:00",
         price, tz, bonus, ipva, emplac))


def _seed():
    """Boreal: a R$ 150 mil cluster whose ads also announce taxa zero,
    a R$ 5.000 bonus, free IPVA and free registration. Strada: a plain
    R$ 90 mil cluster (a switch candidate for the Boreal plan)."""
    now = datetime.now(timezone.utc)
    started = (now.date() - timedelta(days=2)).isoformat()
    db.init_db()
    with db.session() as con:
        _wipe(con)
        con.execute(
            "INSERT INTO dealer_ad_runs (source, started_at, finished_at, "
            "ads_seen, ads_new, ads_updated, queries, status, error) VALUES "
            "('apify-meta-ad-library', ?, ?, 100, 100, 0, 98, 'ok', NULL)",
            (now.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")))
        for pg in ("Loja A", "Loja B", "Loja C"):
            _ad(con, "Renault", "Boreal", pg, 150000.0, started=started,
                tz=1, ipva=1, emplac=1, bonus=5000.0)
            _ad(con, "Fiat", "Strada", pg, 90000.0, started=started)
        qualify.qualify_all(con)


def _rec(brand, model):
    c = min((c for c in pricing.catalog()
             if c["brand"] == brand and c["model"] == model),
            key=lambda c: c["price"])
    return {"id": c["id"], "brand": brand, "model": model,
            "version": c["version"], "price": c["price"],
            "seats": c["seats"], "body": c["body"], "fuel": c["fuel"],
            "fuel_label": "Flex", "trans": c["trans"],
            "pcd": {"elegivel": False}}


def _strip_new(o):
    """The round-31 display keys removed — what is left must be the
    pre-round output, byte for byte."""
    o = json.loads(json.dumps(o))
    plano = o.get("plano") or {}
    plano.pop("beneficios_total", None)
    for cond in (plano.get("condicoes") or {}).values():
        cond.pop("valor_ref", None)
        cond.pop("economia_juros", None)
    return o


def test_display_soma_beneficios_sem_mudar_nada():
    _seed()
    plan_car = min((c for c in pricing.catalog()
                    if c["brand"] == "Renault" and c["model"] == "Boreal"),
                   key=lambda c: c["price"])
    st = {"p": {"uf": "GO", "cidade": "Goiânia", "pessoas": 2,
                "comb": "indif", "cambio": "indif", "corp": [], "uso": "misto"},
          "f": {"prazo": 48, "taxa": 1.97, "tarifas": 1200.0},
          "u": {"tem": False}, "c": {}}
    fo = {"E": 20000.0, "emplacamento": 950.0,
          "options": [{"id": "cdc", "loan": {"base": 130000.0, "n": 48},
                       "parc": 3200.0}]}
    chosen = {"parc": 3200.0, "n": 48}
    recs = [_rec("Renault", "Boreal"), _rec("Fiat", "Strada")]

    out0 = _ofertas_display(recs, None, plan_car, st, fo, chosen)
    out1 = _ofertas_display(recs, None, plan_car, st, fo, chosen, 6000.0)
    assert out0 and out1
    p0, p1 = out0["plano"], out1["plano"]

    # The values: IPVA only with the plan car's own IPVA; registration
    # always R$ 400; taxa zero = the interest not paid over the term,
    # recomputed from the same 0% reprice the block already shows.
    assert "valor_ref" not in p0["condicoes"]["ipva_gratis"]
    assert p1["condicoes"]["ipva_gratis"]["valor_ref"] == 6000
    assert p0["condicoes"]["emplac_gratis"]["valor_ref"] == 400
    l0 = pricing.loan(130000.0, 0.0, 48, 1200.0)
    econ = (3200 - round(l0["parc"])) * 48
    assert econ > 0
    assert p0["condicoes"]["taxa_zero"]["economia_juros"] == econ
    assert p0["beneficios_total"] == 5000 + 400 + econ
    assert p1["beneficios_total"] == 5000 + 400 + econ + 6000

    # Invariance: with the new display keys stripped, the two outputs
    # are identical — badges, the plan block and, above all, the
    # switch block (which fired for the Strada) did not move.
    assert out0["troca"], "the Strada offer should fire in this scenario"
    assert _strip_new(out0) == _strip_new(out1)
    assert out0["troca"] == out1["troca"]
    assert out0["por_carro"] == out1["por_carro"]


# ---------------- item 3: alert context ----------------

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)

# 12 ads in the 90 days up to 2026-12-10; median exactly R$ 100.000.
PRICES_12 = [95000, 97000, 98000, 99000, 99000, 100000,
             100000, 101000, 102000, 103000, 104000, 105000]
DAYS_12 = ["2026-09-20", "2026-10-02", "2026-10-15", "2026-10-28",
           "2026-11-05", "2026-11-12", "2026-11-19", "2026-11-26",
           "2026-12-01", "2026-12-05", "2026-12-08", "2026-12-10"]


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


def _listing(con, price, day, seq):
    con.execute(
        "INSERT INTO listings (source, external_id, family_id, model_year, km,"
        " uf, seller_type, asking_price, listed_on, synthetic, condition)"
        " VALUES ('webmotors-0km', ?, 'by-dolphin-mini', 2026, 0, 'SP',"
        " 'dealer', ?, ?, 0, 'new')",
        (f"ad-{seq}", price, day))


def _seed_listings(con, prices=PRICES_12, days=DAYS_12):
    for i, (p, d) in enumerate(zip(prices, days)):
        _listing(con, p, d, i)


def _sweep(con, preco=None, desconto=None, tabela=None):
    iso = NOW.isoformat(timespec="seconds")
    con.execute(
        "INSERT INTO dealer_ad_runs (source, started_at, finished_at, ads_seen,"
        " ads_new, ads_updated, queries, status) VALUES ('apify',?,?,10,10,0,1,'ok')",
        (iso, iso))
    if preco is not None:
        con.execute("DELETE FROM dealer_offers")
        con.execute(
            "INSERT INTO dealer_offers (brand, model, preco_oferta, n_anunciantes,"
            " desconto_pct, tabela_min, varredura_em, calculado_em)"
            " VALUES ('BYD','Dolphin Mini',?,9,?,?,?,?)",
            (preco, desconto, tabela, iso, iso))


class _Send:
    def __init__(self):
        self.sent = []

    def __call__(self, to, subject, text):
        self.sent.append((to, subject, text))
        return True


def test_median_90d_window_and_minimum_base():
    con = _con()
    _seed_listings(con)
    # Ads older than the 90-day window (anchor = newest listing,
    # 2026-12-10) never enter, however extreme their prices.
    for i in range(5):
        _listing(con, 50000, "2026-08-15", 100 + i)
    out = alerts.median_new_price_90d(con, "by-dolphin-mini")
    assert out is not None
    med, n, anchor = out
    assert (med, n, anchor) == (100000.0, 12, "2026-12-10")
    # A thin base says nothing.
    con2 = _con()
    _seed_listings(con2, PRICES_12[:9], DAYS_12[:9])
    assert alerts.median_new_price_90d(con2, "by-dolphin-mini") is None
    assert alerts.median_new_price_90d(con2, "familia-inexistente") is None


def test_alert_drop_email_carries_context():
    con = _con()
    _seed_listings(con)
    _sweep(con, preco=100000)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    _sweep(con, preco=90000)
    send = _Send()
    out = alerts.evaluate_and_notify(con, now=NOW, send=send,
                                     base_url="https://app.exemplo")
    assert out["enviados"] == 1
    text = send.sent[0][2]
    assert "caiu de R$ 100.000 para R$ 90.000" in text
    assert "queda de R$ 10.000 (10,0%)" in text
    assert "mediana dos anúncios 0 km" in text
    assert "R$ 100.000 (12 anúncios)" in text
    assert "10,0% abaixo dela" in text


def test_alert_drop_email_thin_base_omits_median():
    con = _con()
    _seed_listings(con, PRICES_12[:3], DAYS_12[:3])
    _sweep(con, preco=100000)
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    _sweep(con, preco=90000)
    send = _Send()
    alerts.evaluate_and_notify(con, now=NOW, send=send,
                               base_url="https://app.exemplo")
    text = send.sent[0][2]
    assert "queda de R$ 10.000 (10,0%)" in text
    assert "mediana dos anúncios" not in text


def test_alert_new_offer_states_discount_vs_list():
    con = _con()
    _seed_listings(con)
    _sweep(con)  # no offer yet: subscribing snapshots "no offer"
    alerts.subscribe(con, "ana@exemplo.com", "by-dolphin-mini", now=NOW)
    _sweep(con, preco=90000, desconto=25.0, tabela=120000)
    send = _Send()
    alerts.evaluate_and_notify(con, now=NOW, send=send,
                               base_url="https://app.exemplo")
    text = send.sent[0][2]
    assert "Surgiu uma oferta anunciada qualificada" in text
    assert "(25,0% abaixo da tabela)" in text


# ---------------- items 1, 2, 4 (render) and 5: the page, in node ------------

def _slice(start, end):
    i = PAGE.index(start)
    j = PAGE.index(end, i)
    return PAGE[i:j]


def _line(marker):
    i = PAGE.index(marker)
    return PAGE[i:PAGE.index("\n", i)]


HELPERS = "\n".join([
    _slice("const get=", "/* ---------- API ---------- */"),
    _line("const dl="),
    _line("const head="),
    _slice("const validade7=", "function fPag()"),
    _slice("function oOferta()", "const sumPag="),
    _slice("function premissasCustos()", "function fPedido()"),
])

STATE_JS = """
let S={p:{comprador:'',regime:'',vd:null,cidade:'Belo Horizonte',uf:'MG',reg:'',uso:'',kmMes:1200,pessoas:2,sete_lugares:false,pcd:false,corp:[],cambio:'',comb:'',recarga:false,pr:{},orc:null,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:true,brand:'BYD',family_id:'by-dolphin-mini',ano:2024,km:30000,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:false,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R=null;
"""


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


def test_page_offer_block_methodology_and_values():
    js = HELPERS + STATE_JS + """
R={ofertas:{troca:[],plano:{preco:149990,tabela:201990,desconto_pct:25.7,n_concessionarias:9,ufs:['GO','SP'],coletado_em:'2026-12-08',
 condicoes:{taxa_zero:{lojas:5,economia_juros:105792},bonus:{valor:5000,lojas:3},ipva_gratis:{lojas:2,valor_ref:6000},emplac_gratis:{lojas:4,valor_ref:400}},
 parcela_taxa_zero:{de:6160,para:3956,prazo:48,lojas:5},beneficios_total:117192,
 anuncio:{url:'https://exemplo.com/ad',pagina:'Loja X',local:'Goiânia/GO'},anunciante_proxima:null}}};
const h=oOferta().replace(/ /g,' ');
const need=['Como uma oferta entra aqui','pelo menos 3 concessionárias anunciando o mesmo modelo por valores próximos','últimos 30 dias','5 ou mais lojas','cruzado com os anúncios 0 km','Coleta mais recente: 08/12/2026',
 'vale ≈ R$ 6.000','o IPVA estimado deste carro por ano','vale ≈ R$ 400','referência de MG','R$ 105.792 a menos em juros no prazo','Somando os benefícios anunciados acima','R$ 117.192'];
for(const s of need)if(!h.includes(s))throw new Error('missing in oOferta: '+s+' :: '+h);
console.log('ok');
"""
    _run(js)


def test_page_switch_header_states_the_rule():
    assert "Só entram ofertas confirmadas por 3 ou mais concessionárias " \
           "anunciando preços próximos (até 5% entre elas), com anúncios " \
           "dos últimos 30 dias" in PAGE


def test_page_cost_premises_are_auditable():
    js = HELPERS + STATE_JS + """
R={car:{fuel:'ice',service_year:6000},
 costs:{monthly:{total:3900,parc:2000,ins:300,ipva:400,fuel:600,service:100},
  insurance:{quote:null,annual:3600,low:3000,high:4200,deductible:5000,factors:[]},
  ipva_rate:4,ipva_regra:'carros de passeio',ipva_depois:null,
  precos_uf:'ANP, semana de 07/12/2026',precos:{gas:6.19,eta:4.29,die:6.05},
  fuel:{label:'12,3 km/l gasolina',source:'gasolina',rs_km:0.5}},
 finance:{chosen:'cdc',options:[{id:'cdc',label:'CDC',n:48,parc:2000,down:30000,note:'Taxa 1,97% a.m. sobre R$ 100.000; IOF de R$ 1.500 e tarifas embutidos.'}]},
 rates:{source:'Banco Central do Brasil',week:['2026-12-07','2026-12-11'],market_avg:{month_pct:1.97,ref:'PF'},selic_pct:15,used:{taxa:'1,97% a.m. (média do mercado)'}}};
const h=premissasCustos().replace(/\u00A0/g,' ');
const need=['Premissas e fontes deste cálculo','Taxa 1,97% a.m.','Banco Central do Brasil','semana de 07/12/2026 a 11/12/2026','Estimativa do Carro Certo para o seu perfil','Não é cotação de seguradora','Alíquota de 4,0% em MG','médios da ANP','gasolina R$ 6,19'];
for(const s of need)if(!h.includes(s))throw new Error('missing in premissas: '+s+' :: '+h);
if(h.includes('renda'))throw new Error('premises must never claim anything about income: '+h);
// A user-informed insurance quote is labelled as such, not as an estimate.
R.costs.insurance={quote:4100,annual:3600,low:3000,high:4200,deductible:5000,factors:[]};
const h2=premissasCustos().replace(/\u00A0/g,' ');
if(!h2.includes('Cotação que você informou: R$ 4.100'))throw new Error('quote line missing: '+h2);
if(h2.includes('Estimativa do Carro Certo para o seu perfil'))throw new Error('quote mislabelled as estimate');
// Zero IPVA (e.g. an exemption): the block says so instead of a value.
R.costs.monthly.ipva=0;
const h3=premissasCustos().replace(/\u00A0/g,' ');
if(!h3.includes('alíquota zero para o seu caso'))throw new Error('zero-IPVA line missing: '+h3);
console.log('ok');
"""
    _run(js)


def test_page_used_valuation_declares_base_and_validity():
    js = HELPERS + STATE_JS + """
const ch=(label,net)=>({label:net===1?'':label,net:net,value:90000,low:85000,high:95000,costs:0,ratio_source:'median'});
R={used:{valuation_source:'anuncios_reais',label:'BYD Dolphin Mini 2024',ads_low:82000,ads_high:98000,n_ads:42,region:'BR',collected_on:'2026-11-28',amostra_ano:null,fipe_reference:null,
 model:{n_listings:42,confidence:'alta',sigma:0.05,as_of:'2026-11-25',level:'family'},
 channels:{dealer_tradein:ch('Troca na loja',83000),private_sale:ch('Venda particular',90000),instant_buyer:ch('Compra instantânea',79000)},
 chosen:'dealer_tradein',recommended:'private_sale',gap_private_vs_dealer:7000,days_to_sell_private:25,monthly_trend_pct:-0.3,history_verified:false,adjustments:[],priors_used:[]}};
const h=oUsado();
const need=['Base desta avaliação: 42 anúncios comparáveis, o mais recente de 25/11/2026','Referência válida por 7 dias a partir de hoje (até '];
for(const s of need)if(!h.includes(s))throw new Error('missing in oUsado: '+s+' :: '+h);
console.log('ok');
"""
    _run(js)
