"""Round 38 — the list card mixed three different "/mês" concepts and
invited a wrong comparison (Breno, 2026-12-18, production screenshots).

His report: "O valor objetivo de custo mensal é 3500 e depois no card
mostramos 6000 a distância é grande e confunde." The scenario reproduces
exactly in production (parcMax 3500, no down payment informed, Creta
Comfort 1.0 Turbo): parc_est R$ 4.294 (48x), bolso_mes R$ 6.027,
own_month R$ 4.080.

Root cause (presentation only — no formula changed):
* the flow asks the objective AS an installment ("Parcela máxima
  confortável" / "Parcela-alvo por mês"), and the engine compares
  parcMax only against the installment (pricing.recommend);
* but the card headlined bolso_mes (installment + insurance + IPVA +
  fuel + service, year 1) and printed "(seu limite R$ 3.500)" in the
  SAME line — total outlay juxtaposed with the installment limit;
* a third monthly figure, own_month ("Custo para ter", an economic
  average over the ownership horizon incl. depreciation), sat on the
  same card with no qualifier telling it apart from the other two;
* the list note rendered "Parcela do primeiro da lista: O primeiro da
  lista, ..." (label + text repeating each other).

Fix (web/index.html only):
1. With a limit informed, the card headline is the installment itself
   (the quantity the limit measures), with the verdict against the
   limit — and, when a longer term fits, the term and its installment.
   bolso_mes drops to a secondary line, labelled "sai do bolso no 1º
   ano" WITH its composition spelled out.
2. The "Custo para ter" hint now carries its qualifier: average over
   the ownership horizon, including value loss.
3. The duplicated "Parcela do primeiro da lista:" label is gone (the
   prazo_primeiro text already opens with "O primeiro da lista, ...").

Without a limit informed, the card renders exactly as before (bolso
headline, no limit language). Agente Breno verdict: aprovaria com
ajustes — presentation only; redefining parcMax as a total-cost cap
would be methodology (it feeds score cuts) and stays Breno's call.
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
    "const explain=()=>'', alertBox=()=>'';",
])

CARD = _slice("function carCard(", "const LVL=")

CRETA = """{id:'hy-creta-comfort',brand:'Hyundai',model:'Creta',version:'Comfort 1.0 Turbo',
 score:71,fit_label:'Combina bem',dentro_do_perfil:true,motivo_fora:null,warn:[],
 explain:{attributes:[],summary:''},selos:[],body_label:'SUV compacto',fuel_label:'Combustão flex',
 trans:'auto',seats:5,hp:120,consumption:'8,6 km/l etanol',fuel:'ice',ev_range_km:null,
 safety_test:null,vd:null,pcd:null,preco_efetivo:156590,price:156590,price_source:'tabela',
 orc_explicacao:null,fora_do_teto:null,nao_cabe:null,orc_contexto:null,super_oferta:null,
 cabe_texto:null,pcd_explicacao:null,frete:null,assinatura:null,custo_km:0.9,
 parc_est:4294,bolso_mes:6027,own_month:4080,prazo_cabe:72,parc_prazo_cabe:3186,parc_72x:3186}"""


def _run(js):
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(js)
        path = fh.name
    try:
        cp = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
    finally:
        os.unlink(path)
    assert cp.returncode == 0, cp.stderr or cp.stdout


def _card_js(parc_max, parc_est=None):
    x = CRETA if parc_est is None else CRETA.replace("parc_est:4294", f"parc_est:{parc_est}")
    return HELPERS + "\n" + CARD + f"""
let S={{car:null,comparar:[],f:{{prazo:48}},c:{{anos:4}},
        p:{{app:false,parcMax:{parc_max}}}}};
let R={{cnpj:null,ofertas:null}};
const x={x};
const html=carCard(x,1);
"""


def test_card_with_limit_headlines_installment_over():
    # Breno's scenario: limit 3.500, installment 4.294 at 48x, fits at 72x.
    _run(_card_js("3500") + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('<b>~R$ 4.294<small>/mês</small></b>')) { console.error('headline is not the installment: '+H); process.exit(1); }
if (!H.includes('parcela estimada em 48x')) { console.error('installment label missing'); process.exit(1); }
if (!H.includes('passa R$ 794 do seu limite de R$ 3.500')) { console.error('over-limit verdict missing'); process.exit(1); }
if (!H.includes('em 72x fica R$ 3.186 e cabe')) { console.error('fitting term missing'); process.exit(1); }
if (!H.includes('sai do bolso no 1º ano ~R$ 6.027/mês (parcela + seguro, IPVA, combustível e revisões)')) { console.error('bolso line with composition missing'); process.exit(1); }
if (H.includes('(seu limite')) { console.error('old juxtaposition leaked'); process.exit(1); }
if (H.indexOf('R$ 4.294') > H.indexOf('R$ 6.027')) { console.error('installment must come before the outlay'); process.exit(1); }
""")


def test_card_with_limit_headlines_installment_under():
    _run(_card_js("5000") + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('<b>~R$ 4.294<small>/mês</small></b>')) { console.error('headline is not the installment: '+H); process.exit(1); }
if (!H.includes('dentro do seu limite de R$ 5.000')) { console.error('under-limit verdict missing'); process.exit(1); }
if (H.includes('passa R$')) { console.error('false over-limit verdict'); process.exit(1); }
""")


def test_card_without_limit_unchanged():
    for parc_max in ["null", "0", "undefined"]:
        _run(_card_js(parc_max) + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('<b>~R$ 6.027<small>/mês</small></b>')) { console.error('headline should stay the outlay: '+H); process.exit(1); }
if (H.includes('seu limite')) { console.error('limit language leaked without a limit'); process.exit(1); }
if (H.includes('parcela estimada em')) { console.error('installment headline leaked without a limit'); process.exit(1); }
if (!H.includes('sai do bolso no 1º ano')) { console.error('bolso label missing'); process.exit(1); }
""")


def test_card_own_month_carries_qualifier():
    _run(_card_js("3500") + """
const H=html.replace(/\\s/g,' ');
if (!H.includes('Custo para ter (média em 4 anos, com perda de valor): ~R$ 4.080/mês')) { console.error('own-month qualifier missing: '+H); process.exit(1); }
""")


def test_prazo_primeiro_label_not_duplicated():
    assert "Parcela do primeiro da lista:</b>" not in PAGE
    assert "R.prazo_primeiro.texto" in PAGE  # the note itself still renders
