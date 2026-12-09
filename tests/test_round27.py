"""Round 27 — the plan callout claimed the installment was "above your
limit" when the buyer never informed a parcela limit (recorded, not
fixed, in round 26).

Root cause: in oPag, `over = ch.parc > S.p.parcMax + 1` with no guard.
With parcMax blank/null/'' the JS sum `null + 1` is 1, so ANY installment
above R$ 1 counted as over a limit that does not exist, and the callout
printed "Passa R$ <the whole installment> do seu limite." Same defect
class as round 26's renda hole (unguarded user field), different field.

Fix (web/index.html only), mirroring the round-26 guard pattern:
1. oPag: `temL = S.p.parcMax > 0` and `over = temL && ch.parc >
   S.p.parcMax + 1` — no limit informed, no over-limit claim and no
   `warn` class from `over`. With a real limit, byte-identical.
2. oPag, same chain: the price-ceiling branch `F.P > S.p.orc` assumed a
   set `orc` (sibling limit field) — with orc blank it compared against
   null and printed a false "teto de preço" claim. Now gated on
   `S.p.orc > 0 &&`. (Fixing `over` alone would have made this branch
   the landing spot for no-limit buyers.)
3. oPrazos dica: "O menor prazo que cabe no seu limite..." fired
   whenever a shorter term existed, because the server marks every term
   `cabe` when no parcMax is set — a "seu limite" claim with no limit.
   The dica now requires `S.p.parcMax > 0`, like parcWarn and oHero's
   already-guarded `over`.

Sweep (all other uses already guarded, unchanged): parcWarn (!parcMax
returns ''), oHero's over (parcMax&&), the card's "(seu limite ...)"
(truthiness), the destravar seminovo line (!parcMax||...), L639's
overI (ternary), entrada-sugerida (parc>0 gate), entradaRefPreco and
cmpVerdict for orc (orc>0 / orc&&), the prazos table's "passa do limite"
tag (server flag, true only with a set limit).

These tests run the page's own functions in node with stubbed helpers,
following the round-26 harness pattern.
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


def _pag_js(parc_max, orc):
    js = HELPERS + "\nconst oPrazos=oPrazosStub;\n" + _slice("function oPag()", "function fCustos()") + f"""
let S={{f:{{desc:null,prazo:48,escolha:'cdc',taxa:1.9}},
        p:{{renda:null,cash:30000,parcMax:{parc_max},orc:{orc},regime:null,app:false}}}};
let R={{car:{{id:'x',brand:'BYD',model:'Dolphin Mini',version:'GL',price:118990}},
  finance:{{best:'cdc',chosen:'cdc',P:118990,E:30000,trade_net:0,emplacamento:950,
    saldo_pequeno:null,consorcio:null,installment_share_income:null,
    options:[{{id:'cdc',name:'CDC',ok:true,n:48,parc:2103,down:30000,total:130944,
      cet:0.25,pv:120000,note:'nota',vs_best:0}}]}},
  costs:{{monthly:{MONTHLY}}},
  used:null,cnpj:null,prazos:{{opcoes:[],financiado:88990}},alternativa:null,subscribe:null}};
const html=oPag();
"""
    return js


def test_pag_no_limit_no_over_claim():
    for parc_max in ["''", "0", "undefined", "null"]:
        _run(_pag_js(parc_max, "null") + """
if (html.includes('do seu limite')) { console.error('over-limit claim leaked'); process.exit(1); }
if (html.includes('teto de preço')) { console.error('false ceiling claim leaked'); process.exit(1); }
if (html.includes('Passa')) { console.error('Passa leaked'); process.exit(1); }
if (!html.includes('Cabe no seu orçamento.')) { console.error('benign branch missing: '+html); process.exit(1); }
if (!html.includes('callout good')) { console.error('callout should be good: '+html); process.exit(1); }
""")


def test_pag_limit_over_branch_unchanged():
    # parcMax 2000, installment 2103 -> over by R$ 103, exactly as today.
    _run(_pag_js("2000", "null") + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('Passa R$ 103 do seu limite.')) { console.error('over text changed: '+H); process.exit(1); }
if (!html.includes('callout warn')) { console.error('warn class missing'); process.exit(1); }
""")


def test_pag_limit_under_branch():
    # parcMax 2500, installment 2103 -> under the limit, no claim.
    _run(_pag_js("2500", "null") + """
if (html.includes('do seu limite')) { console.error('over-limit claim leaked'); process.exit(1); }
if (!html.includes('Cabe no seu orçamento.')) { console.error('benign branch missing'); process.exit(1); }
""")


def test_pag_orc_ceiling_claim_gated():
    # Ceiling informed and broken: the claim renders exactly as today.
    _run(_pag_js("2500", "100000") + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('passa R$ 18.990 do seu teto de preço de R$ 100.000')) { console.error('ceiling claim missing: '+H); process.exit(1); }
""")
    # Ceiling blank: no ceiling claim (before the fix this printed the
    # whole price as the excess over a null ceiling).
    _run(_pag_js("2500", "null") + """
if (html.includes('teto de preço')) { console.error('false ceiling claim leaked'); process.exit(1); }
""")


def _prazos_js(parc_max):
    js = HELPERS + "\n" + _slice("function oPrazos()", "function ratesCard()") + f"""
let S={{f:{{prazo:48}},p:{{renda:null,app:false,parcMax:{parc_max}}}}};
let R={{prazos:{{financiado:80000,opcoes:[
  {{prazo:36,parcela:2500,juros:20000,cabe:true,pct_renda:null}},
  {{prazo:48,parcela:2103,juros:30000,cabe:true,pct_renda:null}}]}},
  costs:{{monthly:{MONTHLY}}}}};
const html=oPrazos();
"""
    return js


def test_prazos_dica_requires_limit():
    for parc_max in ["''", "0", "undefined", "null"]:
        _run(_prazos_js(parc_max) + """
if (html.includes('cabe no seu limite')) { console.error('dica leaked without a limit'); process.exit(1); }
if (!html.includes('Qual prazo escolher')) { console.error('prazos card missing'); process.exit(1); }
""")
    _run(_prazos_js("2000") + """
if (!html.includes('O menor prazo que cabe no seu limite é 36x')) { console.error('dica missing with a limit: '+html); process.exit(1); }
""")
