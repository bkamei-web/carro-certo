"""Round 33 — the assumptions line on the results screen.

Audit: auditoria-fluxo-simplificacao.md Seção 3.1 — the results screen
declares what the server assumed for computation when the buyer did not
inform a field (the honest inverse of the rounds 26/27 rule: an
uninformed field produces no claim ABOUT the buyer; here the app states
its own computation premises instead).

The line is generated ONLY from fields the buyer did NOT inform, using
the display-relevant neutral defaults of the simulate merge in
app/main.py (kmMes 1200, pessoas 4, uso misto, cambio indif, reg
capital, comprador pf, idade 38). Rules under test:
- an informed field NEVER appears in the line;
- when every display-relevant field was informed, no line appears;
- the line never states the internal R$ 150.000 reference budget and
  never derives a claim about the buyer (no % of income, no limits);
- "ajustar" is the existing data-ajustar action (opens the refinement);
- the line changes no payload and mutates no state.

These node tests execute the page's own functions, following the
round-28/29/32b harness pattern.
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


def _slice(start, end):
    i = PAGE.index(start)
    return PAGE[i:PAGE.index(end, i)]


HELPERS = "\n".join([
    _slice("function payloadState()", "async function simulate()"),
    _slice("/* ---------- Round 33: the assumptions line ----------",
           "/* ---------- Round 28, item 2: price/offer alert capture"),
])

STATE_JS = """
let S={p:{comprador:'',regime:'',vd:null,cidade:'Belo Horizonte',uf:'MG',reg:'',uso:'',kmMes:null,pessoas:null,sete_lugares:false,pcd:false,corp:['suv'],cambio:'',comb:'',recarga:false,pr:{economia:0,seguranca:0,espaco:0,tecnologia:0,desempenho:0,revenda:0,avaliacoes:0},orc:180000,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:false,brand:'',family_id:'',ano:null,km:null,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:true,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R={recs:[{id:'a',dentro_do_perfil:true}],car:{id:'a'}};
function fail(m){console.error(m);process.exit(1);}
function has(html,want){if(!html.includes(want))fail('missing: '+want+'\\n'+html);}
function lacks(html,bad){if(html.includes(bad))fail('must not render: '+bad+'\\n'+html);}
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


def test_quick_flow_profile_shows_all_uninformed_defaults():
    _run(HELPERS + STATE_JS + """
const html=assumHTML();
has(html,'Calculado com 1.200 km/mês, 4 pessoas, uso misto, câmbio tanto faz, região de capital, compra no CPF e 38 anos no seguro — ');
has(html,'<button type="button" class="linkbtn" data-ajustar>ajustar</button>');
""")


def test_each_item_disappears_as_its_field_is_informed():
    _run(HELPERS + STATE_JS + """
const cases=[
 ['kmMes',900,'1.200 km/mês'],
 ['pessoas',2,'4 pessoas'],
 ['uso','cidade','uso misto'],
 ['cambio','manual','câmbio tanto faz'],
 ['reg','interior','região de capital'],
 ['comprador','cnpj','compra no CPF'],
 ['idade',45,'38 anos no seguro']];
let prev=assumItems().length;
if(prev!==7)fail('expected 7 items for the blank quick profile, got '+prev);
for(const [k,v,item] of cases){
  S.p[k]=v;
  const html=assumHTML();
  if(html.includes(item))fail('informed field still in the line: '+k+' -> '+item+'\\n'+html);
  const n=assumItems().length;
  if(n!==prev-1)fail('exactly one item should drop per informed field ('+k+'): '+prev+' -> '+n);
  prev=n;
}
if(assumHTML()!=='')fail('line must vanish once every field is informed');
""")


def test_all_informed_no_line_even_without_results_gate():
    _run(HELPERS + STATE_JS + """
S.p.kmMes=800;S.p.pessoas=5;S.p.uso='estrada';S.p.cambio='auto';S.p.reg='interior';S.p.comprador='rural';S.p.idade=52;
if(assumHTML()!=='')fail('all informed: no line may appear');
R=null;
S.p.kmMes=null;
if(assumHTML()!=='')fail('no results on screen: no line may appear');
""")


def test_line_never_states_reference_budget_or_buyer_claims():
    _run(HELPERS + STATE_JS + """
const html=assumHTML();
lacks(html,'150.000'); lacks(html,'150 mil'); lacks(html,'150000');
lacks(html,'%'); lacks(html,'renda'); lacks(html,'limite'); lacks(html,'teto');
lacks(html,'orc'); lacks(html,'orçamento de referência');
""")


def test_line_changes_no_payload_and_mutates_nothing():
    _run(HELPERS + STATE_JS + """
const before=JSON.stringify({p:S.p,body:payloadState()});
assumHTML(); assumItems(); assumHTML();
const after=JSON.stringify({p:S.p,body:payloadState()});
if(before!==after)fail('assumptions line mutated state or payload');
if('orc' in (payloadState().p||{}) && payloadState().p.orc!==180000)fail('payload orc changed');
""")


def test_wiring_results_screen_and_refresh():
    # the line renders on the carros step right after the refinement
    # block (next to the "Ranking inicial" seal / profile meter) and is
    # refreshed in place as refinement answers land.
    assert "s.id==='carros'?refineHTML()+assumHTML():''" in PAGE
    assert "document.getElementById('assum')" in PAGE
    assert 'id="assum"' in PAGE
