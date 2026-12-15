"""Round 34 — BCG B3 step (i) + B5 (display version).

1. Data table (data/emplacamento_uf.csv): ONLY the 13 UFs fully
   verified against official sources in pesquisa-emplacamento-uf.md
   carry a value, copied exactly (SP 469,91; RJ 460,73; RS 328,51;
   SC 332,49; BA 323,16; PE 355,50; AL 496,58; ES 454,32; MA 179,54;
   MS 388,50; MT 320,54; PB 401,77; PI 400,95), each with components,
   official source URL, validity and the first-year-licensing flag.
   No other UF gets a value and no plate price is added anywhere.
2. Payload: simulate gains ONE new display key, `documentacao`
   ({uf, valor, componentes, fonte, validade, inclui_licenciamento,
   verificada} for verified UFs; valor=None + the generic-reference
   flag otherwise).
3. Plan display: the "preço até sair rodando" block is composed in
   the page from fields already in the response (plan/offer price +
   the plan's own IPVA estimate + the UF documentation value or the
   R$ 400 generic reference), labelled an estimate, with each
   component's source labelled and NO freight.
4. ofertas.plano: free registration is valued at the buyer's UF
   official total when verified, else at the R$ 400 MG reference —
   display only (qualification/scores/order/anchors untouched; the
   production replay gate in docs/rodada34.md proves invariance).
"""
import os
import subprocess
import tempfile

os.environ.setdefault("CARROCERTO_DB", os.path.join(tempfile.mkdtemp(), "test.db"))
os.environ.setdefault("CARROCERTO_ADMIN_TOKEN", "test-token")

from app.main import EMPLAC_VALOR_REF, _documentacao, _emplacamento_uf, _oferta_condicoes

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()

EXPECTED = {
    "SP": 469.91, "RJ": 460.73, "RS": 328.51, "SC": 332.49, "BA": 323.16,
    "PE": 355.50, "AL": 496.58, "ES": 454.32, "MA": 179.54, "MS": 388.50,
    "MT": 320.54, "PB": 401.77, "PI": 400.95,
}
INCLUI_LIC = {"SP": True, "RJ": True, "SC": True, "AL": True}


# ---------------- P1: the data table ----------------

def test_table_has_exactly_the_13_verified_ufs_with_exact_totals():
    tab = _emplacamento_uf()
    assert set(tab) == set(EXPECTED)
    for uf, valor in EXPECTED.items():
        assert tab[uf]["valor"] == valor, uf
        assert tab[uf]["fonte"].startswith("http"), uf
        assert tab[uf]["componentes"], uf
        assert tab[uf]["validade"], uf
        assert tab[uf]["inclui_licenciamento"] is INCLUI_LIC.get(uf, False), uf


def test_no_partial_or_unfound_uf_carries_a_value():
    tab = _emplacamento_uf()
    for uf in ("MG", "PR", "DF", "GO", "AC", "AM", "AP", "PA", "RN",
               "RR", "SE", "CE", "RO", "TO"):
        assert uf not in tab, uf


# ---------------- P2: the documentacao payload block ----------------

def test_documentacao_verified_uf_returns_exact_total_and_source():
    d = _documentacao("SP")
    assert d["verificada"] is True
    assert d["valor"] == 469.91
    assert d["fonte"] == ("https://www.detran.sp.gov.br/sac/pb/servico/veiculos/"
                          "emplacar_veiculo_0km?id=carta_de_servico_emplacar_veiculo_0km")
    assert d["validade"] == "2026"
    assert d["inclui_licenciamento"] is True
    d = _documentacao("MA")
    assert d["valor"] == 179.54 and d["inclui_licenciamento"] is False


def test_documentacao_unverified_uf_falls_back_to_generic_reference():
    for uf in ("CE", "MG", "PR"):
        d = _documentacao(uf)
        assert d["uf"] == uf
        assert d["verificada"] is False
        assert d["valor"] is None
        assert d["valor_referencia"] == EMPLAC_VALOR_REF == 400
        assert "MG" in d["referencia"]


# ---------------- P4: ofertas.plano emplacamento valuation ----------------

def _row(**kw):
    base = {"taxa_zero_lojas": 0, "bonus_lojas": 0, "bonus_rs": None,
            "ipva_gratis_lojas": 0, "emplac_gratis_lojas": 0}
    base.update(kw)
    return base


def test_emplac_gratis_value_follows_the_uf_rule():
    e = _row(emplac_gratis_lojas=3)
    # Verified UFs: the official total (rounded for display, as the
    # round-31 IPVA value already was).
    assert _oferta_condicoes(e, uf="SP")["emplac_gratis"]["valor_ref"] == 470
    assert _oferta_condicoes(e, uf="RJ")["emplac_gratis"]["valor_ref"] == 461
    assert _oferta_condicoes(e, uf="MA")["emplac_gratis"]["valor_ref"] == 180
    # Unverified UFs and no UF: today's R$ 400 MG reference, unchanged.
    assert _oferta_condicoes(e, uf="CE")["emplac_gratis"]["valor_ref"] == 400
    assert _oferta_condicoes(e, uf="MG")["emplac_gratis"]["valor_ref"] == 400
    assert _oferta_condicoes(e)["emplac_gratis"]["valor_ref"] == 400


# ---------------- P3 + P4 labels: the page, in node ----------------

def _slice(start, end):
    i = PAGE.index(start)
    return PAGE[i:PAGE.index(end, i)]


def _line(marker):
    i = PAGE.index(marker)
    return PAGE[i:PAGE.index("\n", i)]


HELPERS = "\n".join([
    _slice("const get=", "/* ---------- API ---------- */"),
    _line("const dl="),
    _line("const head="),
    _slice("/* ---------- Round 34 (BCG B5, display version)",
           "function oPlano()"),
    _slice("function oOferta()", "const sumPag="),
])

STATE_JS = """
let S={p:{comprador:'',regime:'',vd:null,cidade:'São Paulo',uf:'SP',reg:'',uso:'',kmMes:1200,pessoas:2,sete_lugares:false,pcd:false,corp:[],cambio:'',comb:'',recarga:false,pr:{},orc:null,parcMax:null,renda:null,cash:null,idade:null,garagem:false,app:false,bonus:null,bom_motorista_anos:null,nfg_notas:null,preferencia:''},
  car:null,planoCar:null,
  u:{tem:false,brand:'',family_id:'',ano:null,km:null,estado:'',dono:false,rev:false,hist:'',saldo:null,oferta:null,canal:null,placa:'',consent:false,debitos:0,verificado:false,roubo:false,rep:null},
  f:{desc:null,descVista:null,taxa:null,prazo:null,promo:null,promoPrazo:null,promoEnt:null,cdi:null,tarifas:null,escolha:null},
  c:{gas:null,eta:null,die:null,kwh:null,kwh_pub:null,emplac:null,anos:null,ipva:null,seg:null,assinatura:null},
  q:null,flt:{q:'',body:'',fuel:'',origin:''},ped:{email:''},comparar:[],pedido:null,
  ui:{adv:{},more:false,cat:false,bolso:false,quick:false,qb:null,qbd:null,refOff:[],refAns:[],alerts:{}}};
let R=null;
function precoRotulo(){return 'Preço de tabela';}
function fail(m){console.error(m);process.exit(1);}
function has(h,w){if(!h.includes(w))fail('missing: '+w+'\\n'+h);}
function lacks(h,b){if(h.includes(b))fail('must not render: '+b+'\\n'+h);}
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


def test_page_sair_rodando_verified_uf():
    _run(HELPERS + STATE_JS + """
R={finance:{P:150000,emplacamento:950},costs:{monthly:{ipva:500}},
 documentacao:{uf:'SP',valor:469.91,componentes:'x',fonte:'https://www.detran.sp.gov.br/exemplo',validade:'2026',inclui_licenciamento:true,verificada:true},
 ofertas:null};
const h=sairRodandoHTML().replace(/\\u00A0/g,' ');
has(h,'Preço até sair rodando (estimativa)');
has(h,'R$ 150.000'); has(h,'R$ 6.000'); has(h,'R$ 470');
has(h,'R$ 156.470');
has(h,'taxas oficiais de primeiro registro em SP (2026)');
has(h,'incluindo o licenciamento do 1º ano');
has(h,'fonte oficial: https://www.detran.sp.gov.br/exemplo');
lacks(h,'Frete estimado'); lacks(h.toLowerCase(),'frete de r$');
""")


def test_page_sair_rodando_unverified_uf_and_offer_price():
    _run(HELPERS + STATE_JS + """
S.p.uf='CE';
R={finance:{P:150000,emplacamento:950},costs:{monthly:{ipva:500}},
 documentacao:{uf:'CE',valor:null,componentes:null,fonte:null,validade:null,inclui_licenciamento:null,verificada:false,valor_referencia:400,referencia:'referência genérica (MG)'},
 ofertas:{plano:{preco:140000}}};
const h=sairRodandoHTML().replace(/\\u00A0/g,' ');
has(h,'Preço anunciado (oferta qualificada)');
has(h,'R$ 140.000'); has(h,'R$ 400'); has(h,'R$ 146.400');
has(h,'referência genérica (MG)');
has(h,'(estimativa)');
S.p.uf='';
if(sairRodandoHTML()!=='')fail('no UF: the block must not render');
""")


def test_page_emplac_label_follows_documentacao():
    _run(HELPERS + STATE_JS + """
R={documentacao:{uf:'SP',valor:469.91,validade:'2026',verificada:true},
 ofertas:{troca:[],plano:{preco:null,tabela:200000,desconto_pct:null,n_concessionarias:3,ufs:['SP'],coletado_em:'2026-12-08',
 condicoes:{emplac_gratis:{lojas:2,valor_ref:470}},anuncio:{}}}};
let h=oOferta().replace(/\\u00A0/g,' ');
has(h,'vale ≈ R$ 470'); has(h,'taxas oficiais de primeiro registro em SP, 2026');
lacks(h,'referência de MG');
R={documentacao:{uf:'CE',valor:null,verificada:false},
 ofertas:{troca:[],plano:{preco:null,tabela:200000,desconto_pct:null,n_concessionarias:3,ufs:['CE'],coletado_em:'2026-12-08',
 condicoes:{emplac_gratis:{lojas:2,valor_ref:400}},anuncio:{}}}};
h=oOferta().replace(/\\u00A0/g,' ');
has(h,'vale ≈ R$ 400'); has(h,'referência de MG');
""")
