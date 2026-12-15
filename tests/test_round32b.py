"""Round 32, Fase B (reversible part) — entry hierarchy + unified refinement.

Audit: auditoria-fluxo-simplificacao.md Seções 3.1/3.2 + Seção 5 (Fase B).
Fase C (plan in layers) is NOT part of this round.

B1. The full-form entry on the home is demoted from a competing button
    to a text link (class linkbtn) UNDER the primary CTA — same
    data-qfull destination, the full wizard untouched.
B2. The 0-5 priorities grid is the LAST named block of the post-result
    refinement ("Quer pesar o que importa para você?"), 1 tap from the
    results, writing the same S.p.pr as the wizard's Q4. fQ4's rendered
    output is byte-identical to before (the grid builder is shared).
B3. "Ajustar respostas" is a data-ajustar action that opens the unified
    refinement over the results (S.ui.refShow) instead of navigating to
    the wizard's first step; all answers ride in the same S.p.
B4. Inside the refinement, the CNPJ/rural branch (regime + desconto VD)
    renders ONLY after the buyer declares cnpj/rural; a PF declaration
    shows no fiscal field. The PcD toggle stays in the "uso" question.
B5. The quick entry gains the OPTIONAL parcela-alvo field (p.parcMax —
    the field already existed and already flows into the simulate
    payload; entry hierarchy only, no new field, no new math).

These node tests execute the page's own functions, following the
round-28/29 harness pattern.
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


def _slice(start, end):
    i = PAGE.index(start)
    return PAGE[i:PAGE.index(end, i)]


def _line(marker):
    i = PAGE.index(marker)
    return PAGE[i:PAGE.index("\n", i)]


HELPERS = "\n".join([
    _line("const UFS="),
    _slice("const get=", "/* ---------- API ---------- */"),
    _slice("function payloadState()", "async function simulate()"),
    _slice("const fid=", "const dl="),
    _line("const dl="),
    _slice("function cityIn(", "/* ---------- CPF"),
    "const casaMes=m=>m.total;",
    _slice("function fQ1()", "function oPerfil()"),
    _slice("const QBANDS=", "/* ---------- Round 28, item 4: progressive refinement"),
    _slice("let REF_FX=", "/* ---------- Round 28, item 2: price/offer alert capture"),
])

STATE_JS = """
let CATALOGO=[{id:'by-dolphin-mini-gl',brand:'BYD',model:'Dolphin Mini',version:'GL'}];
let FAM=[{family_id:'hy-hb20',brand:'Hyundai',model:'HB20',first_year:2016,last_year:2026}];
let S={p:{comprador:'',regime:'',vd:null,cidade:'',uf:'',reg:'',uso:'',kmMes:null,pessoas:null,sete_lugares:false,pcd:false,corp:[],cambio:'',comb:'',recarga:false,pr:{economia:0,seguranca:0,espaco:0,tecnologia:0,desempenho:0,revenda:0,avaliacoes:0},orc:null,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:false,brand:'',family_id:'',ano:null,km:null,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:true,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R=null;
function fail(m){console.error(m);process.exit(1);}
function has(html,want){if(!html.includes(want))fail('missing: '+want+'\\n'+html);}
function lacks(html,bad){if(html.includes(bad))fail('must not render: '+bad+'\\n'+html);}
"""

R_JS = """
R={recs:[{id:'a',dentro_do_perfil:true}],
   car:{id:'a',brand:'BYD',model:'Dolphin Mini',version:'GL'},
   finance:{chosen:'cdc',options:[{id:'cdc',n:48,parc:2103,down:30000,total:130944}]},
   costs:{monthly:{total:3301,parc:2103,ins:514,ipva:397,fuel:200,service:88}},
   used:null};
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


# ---------- B1 + B5: the home ----------

def test_b1_full_form_is_a_text_link_under_the_primary_cta():
    _run(HELPERS + STATE_JS + """
const html=oQuick();
has(html,'<button class="btn acc big" data-qgo>Ver meus carros</button>');
has(html,'<button class="linkbtn" data-qfull>Prefere o formulário completo, com todas as perguntas?</button>');
lacks(html,'btn ghost" data-qfull');           // no longer a competing button
lacks(html,'Prefiro responder o formulário completo');
// the link sits UNDER the primary CTA and keeps the same destination hook
if (html.indexOf('data-qfull') < html.indexOf('data-qgo')) fail('full-form link must come after the primary CTA');
has(html,'data-exemplo');                       // the example entry is untouched
""")


def test_b5_quick_entry_has_the_optional_parcela_alvo():
    _run(HELPERS + STATE_JS + """
const html=oQuick();
has(html,'Parcela-alvo por mês (opcional)');
has(html,'data-k="p.parcMax"');
has(html,'Se não informar, nada é presumido sobre a sua parcela.');
// filled on the home, the value is the profile's own parcMax in the payload
S.p.parcMax=2500; S.p.uf='SP';
const body=payloadState();
if (body.p.parcMax!==2500) fail('parcMax did not flow into the payload');
// untouched, it stays null — no value is invented for the buyer
S.p.parcMax=null;
if (payloadState().p.parcMax!==null) fail('uninformed parcMax gained a value');
""")


# ---------- B2: priorities grid — wizard intact, refinement tail ----------

def test_b2_wizard_q4_still_renders_the_grid():
    _run(HELPERS + STATE_JS + """
const html=fQ4();
has(html,'O que mais importa');
has(html,'data-dot="p.pr.economia"');
has(html,'data-dot="p.pr.avaliacoes"');
has(html,'Ajustes do seguro');                  // the Q4 accordion is intact
""")


def test_b2_refinement_tail_offers_priorities_as_last_block():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.p.corp=['suv']; S.ui.qbd='suv'; S.p.uf='SP';
const html=refineHTML();
has(html,'Refinar minha recomendação');
has(html,'data-refblock="prio"');
has(html,'Quer pesar o que importa para você?');
// closed by default: the grid itself is one tap away, not a toll
lacks(html,'data-dot="p.pr.economia"');
// opening it shows the grid with the CURRENT answers pressed
S.ui.refOpen='prio'; S.p.pr.economia=4; S.p.pr.seguranca=2;
const open=refineHTML();
has(open,'data-dot="p.pr.economia"');
has(open,'aria-label="Custo mensal: 4" aria-pressed="true"');
has(open,'aria-label="Segurança: 2" aria-pressed="true"');
""")


def test_b2_priorities_are_not_a_queue_question():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.orc=180000; S.p.corp=['suv']; S.ui.qbd='suv'; S.p.uf='SP';
// the meter keeps its round-28 base (3 quick + 5 queue questions)
has(refineHTML(),'Perfil 38% completo');
has(refineHTML(),'data-rdone="troca"');
""")


# ---------- B4: declaration branches inside the refinement ----------

def test_b4_fiscal_fields_appear_only_after_declaration():
    _run(HELPERS + STATE_JS + R_JS + """
S.p.uf='SP'; S.ui.refOpen='empresa';
// undeclared: only the declaration chips, no fiscal field at all
let html=refineHTML();
has(html,'A compra é por CNPJ ou como produtor rural?');
has(html,'data-chip="p.comprador"');
lacks(html,'data-k="p.vd"'); lacks(html,'Regime de impostos');
// PF declared: still no fiscal field
S.p.comprador='pf';
html=refineHTML();
lacks(html,'data-k="p.vd"'); lacks(html,'Regime de impostos');
// CNPJ declared: regime + desconto VD open (same fields as fQ1)
S.p.comprador='cnpj';
html=refineHTML();
has(html,'Regime de impostos da empresa');
has(html,'data-k="p.vd"');
// rural declared: desconto VD opens, regime does not
S.p.comprador='rural';
html=refineHTML();
has(html,'data-k="p.vd"');
lacks(html,'Regime de impostos');
""")


def test_b4_wizard_q1_keeps_its_own_branch_behavior():
    _run(HELPERS + STATE_JS + """
S.p.comprador='cnpj'; S.p.regime='simples';
const html=fQ1();
has(html,'Regime de impostos da empresa');
has(html,'data-k="p.vd"');
S.p.comprador='';
lacks(fQ1(),'Regime de impostos da empresa');
""")


# ---------- B3: Ajustar respostas -> unified refinement ----------

def test_b3_ajustar_opens_refinement_instead_of_the_wizard():
    assert 'data-ajustar>Ajustar respostas</button>' in PAGE
    assert 'data-go="${SI(\'voce\')}">Ajustar respostas' not in PAGE
    _run(HELPERS + STATE_JS + R_JS + """
// a wizard profile (quick=false) sees NO refinement by default…
S.ui.quick=false; S.p.uf='SP';
if (refineHTML()!=='') fail('wizard profile gained refinement without asking');
// …and the unified refinement once "Ajustar respostas" opened it,
// with the queue already answered from the same S.p state
S.ui.refShow=true;
S.u.tem=true; S.u.brand='Hyundai'; S.u.family_id='hy-hb20'; S.u.ano=2020;
S.p.cash=50000; S.p.parcMax=3000; S.p.pessoas=5; S.p.cambio='auto';
S.p.kmMes=1200; S.p.renda=20000;
const html=refineHTML();
has(html,'Refinar minha recomendação');
has(html,'data-refblock="empresa"');
has(html,'data-refblock="prio"');
lacks(html,'refcard');   // nothing left to ask: no question card, just the tail
""")
