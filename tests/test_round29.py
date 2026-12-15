"""Round 29 — retire the input-less landing screen.

Breno approved making the quick entry the start screen for every
profile on 2026-12-10, with one condition: the initial screen must
still explain what the app is. These node tests execute the page's own
render/quick-entry/refinement functions for fresh, partial and complete
profiles. Saved answers must come from the profile itself, a later saved
step must keep its place, and initial-ranking chrome must exist only
while a refinement question is actually being asked.
"""
import os
import re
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
    _slice("let EV_STEP=", "/* ---------- UI helpers ---------- */"),
    _slice("const fid=", "const dl="),
    _line("const dl="),
    _slice("function cityIn(", "/* ---------- CPF"),
    "const loadEntradaSug=()=>{};",
    "const casaMes=m=>m.total;",
    _slice("const QBANDS=", "/* ---------- Round 28, item 4: progressive refinement"),
    _slice("let REF_FX=", "/* ---------- Round 28, item 2: price/offer alert capture"),
    _slice("function render()", "function refresh()"),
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
let FAM=[{family_id:'hy-hb20',brand:'Hyundai',model:'HB20',first_year:2016,last_year:2026}];
let S={step:0,p:{comprador:'',regime:'',vd:null,cidade:'',uf:'',reg:'',uso:'',kmMes:null,pessoas:null,sete_lugares:false,pcd:false,corp:[],cambio:'',comb:'',recarga:false,pr:{},orc:null,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:false,brand:'',family_id:'',ano:null,km:null,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:false,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R=null, ERR='';
const STEPS=[{id:'inicio',t:'Início',solo:1,land:1},
             {id:'carros',h:'Resultados',out:()=>'RESULTADOS SALVOS'}];
const SI=id=>STEPS.findIndex(s=>s.id===id);
const els={'#main':{innerHTML:''},'#aside':{innerHTML:''},'#mbar':{innerHTML:''},
           '.wrap':{classList:{toggle(){}}}};
global.document={querySelector:s=>els[s]};
const renderSteps=()=>{}, renderBanner=()=>{}, renderAside=()=>{}, fillCityDatalists=()=>{};
const partHTML=()=>'';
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

HEADLINE = "O carro novo que cabe na sua vida e no seu bolso!"
LEAD = "Compare pelo custo real, com só 3 respostas. O resto você refina depois."
INFO = [
    "Custo mensal completo",
    "Parcela + seguro + IPVA + combustível.",
    "Comprar ou assinar",
    "Lado a lado, sem achismo.",
    "Preço da montadora",
    "Tabela oficial. Ofertas quando houver.",
    "Seu usado no mercado",
    "Valor por anúncios reais.",
]
OLD_COPY = [
    "O carro novo que cabe na sua vida e no seu mês.",
    "Compare carros novos pelo custo real e comece com só 3 respostas.",
    "Parcela, seguro, IPVA e combustível em um número.",
    "Os dois caminhos lado a lado, para comparar sem achismo.",
    "Tabela oficial e, quando houver, ofertas anunciadas por concessionárias.",
    "Avaliação a partir de anúncios reais de carros como o seu.",
]


def test_fresh_start_explains_app_then_asks_first_question():
    _run(HELPERS + STATE_JS + """
render();
const html=els['#main'].innerHTML;
has(html,'<h1>%s</h1>');
has(html,'<p class="lead">%s</p>');
for (const want of %s) has(html,want);
for (const old of %s) lacks(html,old);
if (html.indexOf('class="appinfo"') > html.indexOf('Até quanto quer investir?'))
  fail('app information must precede the questions');
has(html,'data-qgo'); has(html,'Ver um exemplo pronto');
has(html,'Prefere o formulário completo, com todas as perguntas?');
lacks(html,'aria-pressed="true"');
lacks(html,'Responda 4 perguntas'); lacks(html,'>Começar</button>');
""" % (HEADLINE, LEAD, INFO, OLD_COPY))


def test_saved_partial_start_prefills_profile_not_stale_chip_metadata():
    _run(HELPERS + STATE_JS + """
// A pre-round-28/full-wizard profile: useful answers, no quick metadata.
S.p.orc=213000; S.p.corp=['picape','picapem']; S.p.uf='MG';
S.p.cidade='Nova Lima'; S.p.preferencia='by-dolphin-mini-gl';
S.ui.quick=false; S.ui.qb='120000'; S.ui.qbd='hatch'; // stale on purpose
render();
let html=els['#main'].innerHTML;
has(html,'data-k="p.orc" value="213000"');
if (/aria-pressed="true" data-qb=/.test(html)) fail('exact budget lit a band chip');
has(html,'aria-pressed="true" data-qbd="picape"');
has(html,'<option value="MG" selected>MG</option>');
has(html,'value="Nova Lima"');
has(html,'<option value="by-dolphin-mini-gl" selected>');
has(html,'Custo mensal completo'); lacks(html,'>Começar</button>');

// An exact band does light, again from p.orc rather than ui.qb.
S.p.orc=180000; S.ui.qb='120000'; S.p.corp=['suvm']; S.ui.qbd='hatch';
html=oQuick();
has(html,'aria-pressed="true" data-qb="180000"');
has(html,'aria-pressed="true" data-qbd="suv"');

// The two explicit choices with no profile value survive as choices.
S.p.orc=null; S.ui.qb='acima'; S.p.corp=[]; S.ui.qbd='';
html=oQuick();
has(html,'aria-pressed="true" data-qb="acima"');
has(html,'aria-pressed="true" data-qbd=""');

// A mixed full-wizard body selection is not flattened into one chip.
S.p.corp=['suv','hatch']; S.ui.qbd='suv';
html=oQuick();
if (/aria-pressed="true" data-qbd=/.test(html)) fail('mixed body types lit one chip');
""")


def test_saved_later_step_keeps_its_place():
    _run(HELPERS + STATE_JS + R_JS + """
S.step=1; S.ui.quick=false; S.p.uf='MG';
render();
const html=els['#main'].innerHTML;
has(html,'RESULTADOS SALVOS');
lacks(html,'Até quanto quer investir?');
if (S.step!==1) fail('render moved the saved step');
""")


def test_complete_saved_profile_has_no_initial_chrome_or_refinement():
    _run(HELPERS + STATE_JS + R_JS + """
S.ui.quick=true; // as after pressing Ver meus carros
S.ui.qb=null; S.ui.qbd=null; // old profile, no quick metadata
S.p.orc=180000; S.p.corp=['suv','suvm','suvg']; S.p.uf='MG'; S.p.cidade='Nova Lima';
S.u.tem=true; S.u.brand='Hyundai'; S.u.family_id='hy-hb20'; S.u.ano=2020; S.u.km=65000;
S.p.cash=50000; S.p.parcMax=3000; S.p.pessoas=5; S.p.cambio='auto';
S.p.kmMes=1200; S.p.renda=20000;
const html=refineHTML();
if (html!=='') fail('complete profile still has refinement chrome: '+html);
""")


def test_partial_saved_profile_asks_only_missing_questions_in_order():
    _run(HELPERS + STATE_JS + R_JS + """
S.ui.quick=true; S.p.orc=213000; S.p.corp=['picape','picapem'];
S.p.uf='MG'; S.p.cidade='Nova Lima';
S.u.tem=true; S.u.brand='Hyundai'; S.u.family_id='hy-hb20'; S.u.ano=2020;
S.p.cash=50000; // troca + entrada already answered in the saved profile
let html=refineHTML();
has(html,'Ranking inicial — com 3 respostas');
has(html,'Perfil 63% completo');
has(html,'data-rdone="lugares"');
for (const done of ['troca','entrada','uso','renda'])
  lacks(html,'data-rdone="'+done+'"');
lacks(html,'% da renda'); lacks(html,'acima do limite');

S.p.pessoas=5; S.p.cambio='auto';
html=refineHTML(); has(html,'data-rdone="uso"'); lacks(html,'data-rdone="lugares"');
S.p.kmMes=1200;
html=refineHTML(); has(html,'data-rdone="renda"'); lacks(html,'data-rdone="uso"');
S.p.renda=20000;
if (refineHTML()!=='') fail('newly complete profile kept initial chrome');
""")


def test_dismissed_questions_do_not_keep_initial_badge_or_meter():
    _run(HELPERS + STATE_JS + R_JS + """
S.ui.quick=true; S.p.uf='MG';
S.ui.refOff=['troca','entrada','lugares','uso','renda'];
const html=refineHTML();
has(html,'Continue refinando:');
lacks(html,'Ranking inicial'); lacks(html,'Perfil ');
lacks(html,'refcard');
""")


def test_retired_landing_and_compact_phone_layout_are_gone_or_pinned():
    assert "function oLand" not in PAGE
    assert "Responda 4 perguntas" not in PAGE
    assert ">Começar</button>" not in PAGE
    assert "if(s.land){$('#main').innerHTML=oQuick();" in PAGE
    # The strip is a compact 2x2 grid and the phone rules pull the whole
    # start up, rather than stacking four sales rows above question one.
    assert ".appinfo{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))" in PAGE
    assert ".land{gap:14px;padding-top:10px}" in PAGE
    assert "else rf.remove();" in PAGE
    strip = PAGE[PAGE.index('class="appinfo"'):PAGE.index("Até quanto quer investir?")]
    for text in INFO:
        assert text in strip
    assert "mil anúncios" not in strip and "X mil" not in strip
    # Round 30: Breno's exact headline, fewer words and readable type.
    # The old headline/lead/quadrant sentences render nowhere on the page.
    assert f"<h1>{HEADLINE}</h1>" in PAGE
    assert f'<p class="lead">{LEAD}</p>' in PAGE
    for text in OLD_COPY:
        assert text not in PAGE
    assert "no seu mês" not in PAGE
    # Parse the shipped CSS rather than trusting a comment: quadrant body
    # copy is at least 16px equivalent (1rem at the browser's 16px root)
    # on mobile and desktop, with titles proportionally larger.
    desktop_title = float(re.search(
        r"\.appinfo b\{font:700 ([0-9.]+)rem/", PAGE).group(1))
    desktop_body = float(re.search(
        r"\.appinfo span\{font-size:([0-9.]+)rem", PAGE).group(1))
    mobile = PAGE[PAGE.index("@media (max-width:600px)"):]
    mobile_title = float(re.search(
        r"\.appinfo b\{font-size:([0-9.]+)rem", mobile).group(1))
    mobile_body = float(re.search(
        r"\.appinfo span\{font-size:([0-9.]+)rem", mobile).group(1))
    assert mobile_body * 16 >= 16
    assert desktop_body * 16 >= 16
    assert mobile_title >= mobile_body * 1.12
    assert desktop_title >= desktop_body * 1.12
    # Shorter copy pays for the type; tighter mobile padding/leading keeps
    # the 2x2 strip from pushing question one down the phone screen.
    assert ".appinfo div{padding:7px 10px}" in mobile
    assert ".appinfo span{font-size:1rem;line-height:1.15}" in mobile
