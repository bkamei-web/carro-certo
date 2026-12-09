"""Round 26 — the plan page printed "Pesa ∞% da renda da família" when
the buyer never informed income (Breno's phone test, 2026-12-09).

Root cause: client-side divisions by S.p.renda with no guard. With
renda blank/null/0 the share became Infinity (or the *.35 threshold
collapsed to 0) and the income-share texts rendered anyway. The server
has always guarded this (pricing.py only warns `if renda`;
installment_share_income and pct_renda are None without income) — only
the page's render paths lacked the guard.

Fix (web/index.html only): every renda-share render is gated on
S.p.renda > 0 — oHero's share (the reported defect), the oPrazos dica,
the oPag callout, the oCustos header and the renderAside total. No
income informed, no income-share text, exactly like the server.

These tests run the page's own functions in node with stubbed helpers,
following the round-25 harness pattern.
"""
import os
import subprocess
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()


def _slice(start, end):
    i = PAGE.index(start)
    j = PAGE.index(end, i)
    return PAGE[i:j]


def _line(marker):
    i = PAGE.index(marker)
    return PAGE[i:PAGE.index("\n", i)]


HELPERS = "\n".join([
    _line("const pc="),
    _line("const brl="),
    "const nf=(v,d=1)=>String(v);",
    "const esc=s=>String(s==null?'':s);",
    "const nome=c=>c.brand+' '+c.model;",
    "const empresa=()=>false, trabalho=()=>false;",
    "const casaMes=m=>m.total;",
    "const parcWarn=()=>'';",
    "const dl=pairs=>pairs.map(p=>p[0]+': '+p[1]).join(' | ');",
    "const head=()=>'';",
    "const oficial=()=>true, precoRotulo=()=>'Preço de tabela', precoOrigem=()=>'tabela';",
    "const oPrazosStub=()=>'', ratesCard=()=>'';",
])

MONTHLY = "{total:3301,parc:2103,ins:514,ipva:397,fuel:200,service:88}"


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


def _hero_js(renda):
    js = HELPERS + "\n" + _slice("function oHero()", "function oCompAss()") + f"""
let S={{p:{{renda:{renda}}}}};
let R={{car:{{id:'x',brand:'BYD',model:'Dolphin Mini',version:'GL'}},
  costs:{{monthly:{MONTHLY}}},
  finance:{{chosen:'cdc',options:[{{id:'cdc',n:48,parc:2103}}]}}}};
const html=oHero();
"""
    return js


def test_hero_no_income_no_share_box():
    for renda in ["''", "0", "undefined", "null"]:
        _run(_hero_js(renda) + """
if (html.includes('da renda da família')) { console.error('share box leaked'); process.exit(1); }
if (html.includes('∞')) { console.error('infinity leaked'); process.exit(1); }
""")


def test_hero_with_income_share_math():
    # 3301/15000 = 22% -> "Cabe"; 3301/8000 = 41% -> "Pesa" warning branch.
    _run(_hero_js("15000") + """
if (!html.includes('Cabe: 22% da renda da família')) { console.error('missing Cabe 22%: '+html); process.exit(1); }
""")
    _run(_hero_js("8000") + """
if (!html.includes('Pesa 41% da renda da família: acima de 35% aperta o orçamento')) { console.error('missing Pesa 41%: '+html); process.exit(1); }
""")


def _prazos_js(renda):
    js = HELPERS + "\n" + _slice("function oPrazos()", "function ratesCard()") + f"""
let S={{f:{{prazo:48}},p:{{renda:{renda},app:false,parcMax:3000}}}};
let R={{prazos:{{financiado:80000,opcoes:[
  {{prazo:36,parcela:2500,juros:20000,cabe:true,pct_renda:null}},
  {{prazo:48,parcela:2103,juros:30000,cabe:true,pct_renda:null}}]}},
  costs:{{monthly:{MONTHLY}}}}};
const html=oPrazos();
"""
    return js


def test_prazos_dica_no_income_no_renda_text():
    # Round 27: the dica itself now requires an informed parcMax (it is a
    # "seu limite" claim), so the stub above sets parcMax:3000 — both
    # stub terms fit under it, matching their cabe flags. What this test
    # guards is unchanged: the renda sentences inside the dica.
    _run(_prazos_js("null") + """
if (!html.includes('sai do bolso')) { console.error('dica missing'); process.exit(1); }
if (html.includes('da renda')) { console.error('renda text leaked: '+html); process.exit(1); }
if (html.includes('∞')) { console.error('infinity leaked'); process.exit(1); }
""")
    _run(_prazos_js("8000") + """
if (!html.includes('da renda')) { console.error('renda text missing with income'); process.exit(1); }
if (!html.includes('aperta o orçamento')) { console.error('warning missing'); process.exit(1); }
if (!html.includes('A parcela passa de 20% da renda.')) { console.error('20% note missing'); process.exit(1); }
""")


def _pag_js(renda, comp):
    js = HELPERS + "\nconst oPrazos=oPrazosStub;\n" + _slice("function oPag()", "function fCustos()") + f"""
let S={{f:{{desc:null,prazo:48,escolha:'cdc',taxa:1.9}},
        p:{{renda:{renda},cash:30000,parcMax:2000,orc:null,regime:null,app:false}}}};
let R={{car:{{id:'x',brand:'BYD',model:'Dolphin Mini',version:'GL',price:118990}},
  finance:{{best:'cdc',chosen:'cdc',P:118990,E:30000,trade_net:0,emplacamento:950,
    saldo_pequeno:null,consorcio:null,installment_share_income:{comp},
    options:[{{id:'cdc',name:'CDC',ok:true,n:48,parc:2103,down:30000,total:130944,
      cet:0.25,pv:120000,note:'nota',vs_best:0}}]}},
  costs:{{monthly:{MONTHLY}}},
  used:null,cnpj:null,prazos:{{opcoes:[],financiado:88990}},alternativa:null,subscribe:null}};
const html=oPag();
"""
    return js


def test_pag_callout_no_income_no_renda_claim():
    _run(_pag_js("null", "null") + """
if (html.includes('∞')) { console.error('infinity leaked'); process.exit(1); }
if (html.includes('da renda')) { console.error('renda claim leaked: '+html); process.exit(1); }
if (!html.includes('o carro sai por')) { console.error('plain sentence missing'); process.exit(1); }
""")
    _run(_pag_js("8000", "0.2629") + """
if (!html.includes('26% da renda')) { console.error('comp share missing: '+html); process.exit(1); }
if (!html.includes('41% da renda')) { console.error('total share missing: '+html); process.exit(1); }
""")


def _custos_js(renda):
    js = HELPERS + "\n" + "const COLS={parc:'#000',ins:'#000',ipva:'#000',fuel:'#000',service:'#000'};\nconst cmpVerdict=()=>'';\nconst oRefs=()=>'', oVersoes=()=>'', oSeminovo=()=>'', oEnergia=()=>'';\n" \
        + _slice("function oCustos()", "function fPedido()") + f"""
let S={{p:{{renda:{renda},kmMes:1200,uf:'MG',app:false,regime:null}},c:{{}}}};
let R={{car:{{id:'x',brand:'BYD',model:'Dolphin Mini',version:'GL',fuel:'ev',body:'hatch',service_year:1200}},
  recs:[{{id:'x',safety_test:null,safety_twin:null,trunk_l:400}}],
  costs:{{monthly:{MONTHLY},
    tco:{{years:4,total:150000,resale:60000,valor_mercado:70000,stars:null,ajuste_km:0}},
    tco_compare:[{{id:'x',name:'Dolphin Mini',version:'GL',preco:118990,custo_ter_mes:3000,
      total:140000,resale:60000,depreciation:50000,interest:20000,insurance:6000,ipva:5000,
      fuel:9000,service:3000}}],
    insurance:{{quote:null,annual:6168,low:5000,high:7500,deductible:6000,factors:[]}},
    fuel:{{label:'Elétrico',source:'',rs_km:0.24}},
    precos:null,precos_uf:null,ipva_rate:12,ipva_regra:'regra',ipva_depois:null}},
  prazos:null,ipva_rs:null}};
const html=oCustos();
const header=html.slice(0, html.indexOf('</header>'));
"""
    return js


def test_custos_header_no_income_no_renda_text():
    _run(_custos_js("null") + """
if (header.includes('da renda')) { console.error('renda text leaked: '+header); process.exit(1); }
if (header.includes('∞')) { console.error('infinity leaked'); process.exit(1); }
if (header.includes('Acima de 35%')) { console.error('false 35% warning'); process.exit(1); }
""")
    _run(_custos_js("8000") + """
if (!header.includes('41% da renda')) { console.error('share missing: '+header); process.exit(1); }
if (!header.includes('Acima de 35% da renda o carro aperta o orçamento')) { console.error('35% warning missing'); process.exit(1); }
""")


def _aside_js(renda):
    js = HELPERS + "\n" + """
const STEPS=[{}]; const SI=() => 0; const VEREDITO={};
const PRECO_TXT={tabela:'Preço de tabela'};
const subTexto=()=>'', redeInfo=()=>null, semCanal=()=>false;
let CAP={};
const $=sel=>({set innerHTML(v){CAP[sel]=v;}, get innerHTML(){return CAP[sel]||'';}});
""" + _slice("function renderAside()", "function renderBanner()") + f"""
let S={{step:0,pedido:false,p:{{renda:{renda},cash:30000,comprador:'pf',regime:null,app:false}},
  f:{{}},u:{{tem:false}},c:{{}},ped:{{}}}};
let R={{car:{{id:'x',brand:'BYD',model:'Dolphin Mini',version:'GL',fuel_label:'Elétrico',price:118990}},
  finance:{{chosen:'cdc',P:118990,emplacamento:950,
    options:[{{id:'cdc',n:48,parc:2103}}]}},
  costs:{{monthly:{MONTHLY}}},
  used:null,subscribe:null,cnpj:null,aluguel_app:null,buy:null}};
renderAside();
const html=CAP['#aside']||'';
"""
    return js


def test_aside_total_no_income_no_renda_text():
    _run(_aside_js("null") + """
if (html.includes('da renda')) { console.error('renda text leaked: '+html); process.exit(1); }
if (html.includes('∞')) { console.error('infinity leaked'); process.exit(1); }
""")
    _run(_aside_js("8000") + """
if (!html.includes('41% da renda')) { console.error('share missing: '+html); process.exit(1); }
if (!html.includes('acima de 35%: aperta o orçamento')) { console.error('35% suffix missing'); process.exit(1); }
""")
