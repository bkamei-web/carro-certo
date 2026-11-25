"""Builds the Carro Certo business model workbook (openpyxl). Run: python modelo/build_modelo.py"""
from datetime import date
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as CL
from openpyxl.worksheet.datavalidation import DataValidation

OUT = "modelo/Carro_Certo_Modelo_de_Negocio.xlsx"
FONT = "Arial"
BLUE, BLACK, GREEN, WHITE = "0000FF", "000000", "008000", "FFFFFF"
INK, VERM, GREY, LIGHT = "1F2429", "D9482B", "6B7280", "F3F4F6"
YELLOW = PatternFill("solid", fgColor="FFFF00")
HEAD = PatternFill("solid", fgColor=INK)
SUB = PatternFill("solid", fgColor=LIGHT)
THIN = Side(style="thin", color="D1D5DB")
BRL = 'R$ #,##0;(R$ #,##0);"-"'
BRL2 = 'R$ #,##0.00;(R$ #,##0.00);"-"'
BRLK = 'R$ #,##0,;(R$ #,##0,);"-"'  # thousands
NUM = '#,##0;(#,##0);"-"'
NUM1 = '#,##0.0;(#,##0.0);"-"'
PCT = '0.0%;(0.0%);"-"'
PCT2 = '0.00%;(0.00%);"-"'
MULT = '0.00"x";(0.00"x");"-"'
YEARS = ["Ano 1 (2027)", "Ano 2 (2028)", "Ano 3 (2029)", "Ano 4 (2030)", "Ano 5 (2031)"]
NM = 60

wb = Workbook()


def f(color=BLACK, bold=False, size=10, italic=False):
    return Font(name=FONT, color=color, bold=bold, size=size, italic=italic)


def put(ws, ref, value, fmt=None, color=BLACK, bold=False, fill=None, italic=False, size=10, wrap=False, align=None):
    c = ws[ref]
    c.value = value
    c.font = f(color, bold, size, italic)
    if fmt:
        c.number_format = fmt
    if fill:
        c.fill = fill
    if wrap or align:
        c.alignment = Alignment(wrap_text=wrap, horizontal=align, vertical="top" if wrap else None)
    return c


def header_row(ws, row, labels, start_col=1, widths=None):
    for i, lab in enumerate(labels):
        c = ws.cell(row=row, column=start_col + i, value=lab)
        c.font = f(WHITE, True)
        c.fill = HEAD
        c.alignment = Alignment(horizontal="center" if i else "left", vertical="center", wrap_text=True)


def section(ws, row, text, ncols):
    for col in range(1, ncols + 1):
        ws.cell(row=row, column=col).fill = SUB
    put(ws, f"A{row}", text, bold=True)


# ============================================================ Premissas
P = wb.active
P.title = "Premissas"
N, V = {}, {}  # name -> absolute single-cell ref / yearly range
for col, w in zip("ABCDEFGH", [46, 12, 15, 15, 15, 15, 15, 70]):
    P.column_dimensions[col].width = w
put(P, "A1", "Carro Certo — Premissas", bold=True, size=14)
put(P, "A2", "Edite só as células em azul (fundo amarelo = premissas-chave). Valores em reais nominais. Todas são premissas a validar, salvo indicação de fonte.",
    italic=True, color=GREY)
header_row(P, 4, ["Premissa", "Unidade", *YEARS, "Fonte / observação"])
r = 5


def inp(name, label, unit, value, fmt, note, key=False):
    """value: number (single, column C) or list of 5 (yearly, C..G)."""
    global r
    put(P, f"A{r}", label)
    put(P, f"B{r}", unit, color=GREY)
    vals = value if isinstance(value, list) else [value]
    for i, v in enumerate(vals):
        c = put(P, f"{CL(3 + i)}{r}", v, fmt, color=BLUE, fill=YELLOW if key else None)
    put(P, f"H{r}", note, color=GREY, wrap=True)
    if isinstance(value, list):
        V[name] = f"Premissas!$C${r}:$G${r}"
    else:
        N[name] = f"Premissas!$C${r}"
    r += 1


def link(name, label, unit, formula, fmt, note):
    global r
    put(P, f"A{r}", label)
    put(P, f"B{r}", unit, color=GREY)
    put(P, f"C{r}", formula, fmt, color=GREEN)
    put(P, f"H{r}", note, color=GREY, wrap=True)
    N[name] = f"Premissas!$C${r}"
    r += 1


section(P, r, "Cenário", 8); r += 1
put(P, f"A{r}", "Cenário ativo"); put(P, f"B{r}", "lista", color=GREY)
put(P, f"C{r}", "Base", color=BLUE, fill=YELLOW, bold=True)
dv = DataValidation(type="list", formula1='"Base,Conservador,Otimista"', allow_blank=False)
P.add_data_validation(dv); dv.add(f"C{r}")
put(P, f"H{r}", "Escolha Base, Conservador ou Otimista: aplica os multiplicadores abaixo a todo o modelo.", color=GREY, wrap=True)
N["scen"] = f"Premissas!$C${r}"; r += 1
put(P, f"A{r}", "Multiplicadores por cenário", bold=True)
for i, s in enumerate(["Base", "Conservador", "Otimista"]):
    put(P, f"{CL(3 + i)}{r}", s, bold=True, align="center")
scen_hdr = r; r += 1
put(P, f"A{r}", "Índice do cenário ativo"); put(P, f"C{r}", f'=MATCH({N["scen"]},$C${scen_hdr}:$E${scen_hdr},0)', NUM)
N["sidx"] = f"Premissas!$C${r}"; r += 1
for name, label, vals, note in [
    ("m_conv", "Multiplicador da conversão lead → compra", [1, 0.75, 1.25], "Afeta compras e tudo que depende delas."),
    ("m_att", "Multiplicador dos attach rates (financiamento e seguro)", [1, 0.8, 1.15], "Percentual de compradores que contratam pelo Carro Certo."),
    ("m_cpl", "Multiplicador do custo por lead (CPL)", [1, 1.25, 0.85], "Maior CPL = menos leads com o mesmo orçamento."),
]:
    put(P, f"A{r}", label)
    for i, v in enumerate(vals):
        put(P, f"{CL(3 + i)}{r}", v, MULT, color=BLUE)
    put(P, f"H{r}", note, color=GREY, wrap=True)
    put(P, f"G{r}", f"=INDEX($C${r}:$E${r},1,{N['sidx']})", MULT, bold=True)
    N[name] = f"Premissas!$G${r}"
    r += 1
put(P, f"G{scen_hdr}", "Ativo", bold=True, align="center")
r += 1

section(P, r, "Mercado e funil de aquisição", 8); r += 1
inp("market", "Mercado de carros 0 km (autos + comerciais leves)", "unid./ano", 2700000, NUM,
    "Ordem de grandeza dos emplacamentos anuais de leves no Brasil (Fenabrave, ~2,6–2,8 mi). Usado só para market share; confirmar no relatório Fenabrave.")
inp("budget", "Investimento em mídia de performance", "R$/mês", [100000, 250000, 500000, 900000, 1200000], BRL,
    "Meta Ads, Google e influenciadores, levando o cliente ao WhatsApp. Premissa.", key=True)
inp("cpl", "Custo por lead (conversa iniciada no WhatsApp)", "R$/lead", [45, 40, 38, 36, 35], BRL2,
    "Premissa; cai com otimização e marca. Validar com testes de mídia.", key=True)
inp("organic", "Leads orgânicos e indicação, em % dos leads pagos", "%", [0.10, 0.20, 0.30, 0.40, 0.50], PCT,
    "Boca a boca, retorno de clientes antigos (troca e renovação) e SEO. Premissa.")
inp("conv", "Conversão de lead em compra pelo Carro Certo", "%", [0.020, 0.030, 0.035, 0.040, 0.045], PCT,
    "Lead que compra o 0 km por meio de uma concessionária ou parceiro do Carro Certo. Premissa crítica: ver sensibilidade.", key=True)
r += 1

section(P, r, "Ticket do carro", 8); r += 1
inp("price", "Preço médio de tabela do 0 km comprado", "R$", 140000, BRL,
    "Premissa; mix do catálogo do Carro Certo (SUVs compactos e hatches). Ajustar com os dados reais de compras.")
inp("desc", "Desconto negociado médio", "%", 0.04, PCT, "Igual ao padrão do simulador do Carro Certo.")
r += 1

section(P, r, "Financiamento (correspondente bancário)", 8); r += 1
inp("fin_share", "Compradores que financiam", "%", 0.55, PCT, "Premissa de mercado para 0 km (pessoa física); validar com dados B3/ANEF.")
inp("entry", "Entrada média (usado + dinheiro)", "% do preço", 0.40, PCT, "Premissa.")
inp("fin_att", "Financiamentos fechados via Carro Certo (attach)", "% dos que financiam", [0.30, 0.40, 0.50, 0.55, 0.60], PCT,
    "Concorre com o F&I da concessionária e com o banco do cliente. Premissa.", key=True)
inp("rate_master", "Comissão como subcorrespondente (via master)", "% do financiado", 0.012, PCT2,
    "Premissa a validar: o master retém parte da comissão do banco.", key=True)
inp("rate_direct", "Comissão com contrato direto com o banco", "% do financiado", 0.020, PCT2,
    "Premissa a validar com bancos. Exige due diligence e controles (aba Regulatório).", key=True)
inp("share_direct", "Volume que migra para bancos com contrato direto", "%", 0.70, PCT,
    "O restante segue via master (bancos e financeiras sem contrato direto).")
r += 1

section(P, r, "Seguro (corretora própria)", 8); r += 1
inp("premium", "Prêmio médio do seguro auto, 1º ano", "R$/ano", 4800, BRL,
    "Consistente com o motor de seguro do Carro Certo (~3,1–3,5% do valor do carro). Premissa.")
inp("ins_att", "Compradores que contratam seguro via Carro Certo (attach)", "%", [0.20, 0.28, 0.35, 0.40, 0.45], PCT,
    "Premissa.", key=True)
inp("comm_new", "Comissão de corretagem: apólice nova", "% do prêmio", 0.18, PCT,
    "Faixa usual de corretagem de auto, ~15–20%. Premissa a validar por seguradora.", key=True)
inp("comm_ren", "Comissão de corretagem: renovação", "% do prêmio", 0.16, PCT, "Premissa.")
inp("r1", "Retenção na 1ª renovação", "%", 0.75, PCT, "Premissa; o agente de garagem no WhatsApp lembra e recota.")
inp("r2", "Retenção nas renovações seguintes", "%", 0.80, PCT, "Premissa.")
inp("prem_chg", "Variação do prêmio na renovação", "%", -0.05, PCT, "O carro desvaloriza e o bônus do cliente aumenta. Premissa.")
r += 1

section(P, r, "Concessionárias, usado e complementos", 8); r += 1
inp("dealer_fee", "Taxa por venda fechada paga pela concessionária", "R$/venda", 1000, BRL,
    "Cobrança por venda (não por lead). Premissa a negociar.", key=True)
inp("dealer_cov", "Compras em concessionárias parceiras pagantes", "%", [0.20, 0.40, 0.60, 0.70, 0.80], PCT, "Ritmo de credenciamento das concessionárias. Premissa.")
inp("dealer_golive", "Mês de início da cobrança das concessionárias", "mês #", 4, NUM, "Tempo para fechar as primeiras parcerias. Premissa.")
inp("trade_share", "Compradores com usado na troca", "%", 0.60, PCT, "Premissa.")
inp("route", "Usados encaminhados a parceiro (compra instantânea ou leilão)", "%", [0.20, 0.30, 0.40, 0.45, 0.50], PCT, "Premissa.")
inp("trade_fee", "Taxa por usado encaminhado", "R$/carro", 500, BRL, "Premissa.")
inp("addon_att", "Compradores que contratam complementos", "%", 0.15, PCT, "Garantia estendida, película, acessórios. Premissa.")
inp("addon_fee", "Receita média por complemento", "R$", 200, BRL, "Premissa.")
r += 1

section(P, r, "Receitas B2B (dados e API de avaliação)", 8); r += 1
inp("b2b", "Receita recorrente B2B", "R$/mês", [0, 40000, 150000, 300000, 500000], BRL,
    "Dados de intenção para montadoras, API de avaliação para bancos e seguradoras, white label. Premissa.")
r += 1

section(P, r, "Custos variáveis e tributos", 8); r += 1
inp("cost_lead", "IA (Claude) + WhatsApp por lead atendido", "R$/lead", 2.50, BRL2, "Premissa; medir o custo real de tokens e mensagens por conversa.")
inp("cost_purchase", "Atendimento humano + IA + operação por compra", "R$/compra", 170, BRL, "Sem equipe interna: casos que a IA escala vão a um parceiro terceirizado, pago por compra. Premissa.")
inp("plate_share", "Leads que informam a placa do usado", "% dos leads", 0.25, PCT,
    "Premissa: leads com carro na troca que mandam a placa. A consulta repetida da mesma placa em 30 dias sai do cache, sem custo.")
inp("lookup_basic", "Consulta básica por placa (modelo, ano, versão)", "R$/consulta", 1.10, BRL2,
    "Direct Data, tabela pública do pré-pago em 25/11/2026: Consulta Veicular Nacional R$ 1,10 (sem contrato mínimo; desconto progressivo no pós-pago). Provedores menores cobram R$ 0,03 a R$ 0,10. Serasa e Assertiva: só sob proposta.", key=True)
inp("hist_per_buy", "Consultas de histórico completo por compra", "consultas/compra", 1.5, '0.0',
    "Só quando o cliente avança (escolhe o carro ou pede proposta); inclui reconsultas. Premissa.")
inp("lookup_full", "Histórico completo (gravame, roubo e furto, leilão, proprietários)", "R$/consulta", 19.35, BRL2,
    "Direct Data, tabela pública do pré-pago: gravame R$ 1,80 + roubo e furto R$ 1,45 + leilão R$ 12,00 + proprietários R$ 4,10 = R$ 19,35. Não inclui indício de sinistro (o Assertiva vende em consulta separada, sem preço público). Pós-pago tem desconto progressivo. Validar cobertura das bases.", key=True)
inp("credere_fee", "Credere ou similar: mensalidade (contrato por API)", "R$/mês", 1500, BRL,
    "Site da Credere em 25/11/2026: Vendas Completo R$ 690 (anual) a R$ 1.528 (mensal) por loja ao mês; Básico R$ 340 a R$ 748. Exige loja com CNPJ e credenciamento próprio nos bancos, então o Carro Certo só se encaixa depois de ter credenciamento direto; o produto 'Credere API' não tem página nem preço (só contato por WhatsApp). Valor do modelo é uma premissa para um contrato por API.")
inp("credere_comm", "Parte da comissão de financiamento retida pela Credere ou similar", "% da receita de financiamento", 0.0, PCT,
    "O site atual não menciona comissão: cobra só mensalidade fixa por loja, e usa o acesso da própria loja a cada banco. Reportagens antigas citavam 0,1% a 6% pago pelos bancos; não confirmado. Perguntar no contrato por API. Zero = sem repasse; teste 10–25%.", key=True)
inp("tax_rev", "Tributos sobre a receita", "% da receita", 0.09, PCT,
    "Simplificação do lucro presumido de serviços (PIS 0,65% + COFINS 3% + ISS 2–5%). A Reforma Tributária (CBS/IBS a partir de 2027) muda isso: validar com contador.")
inp("tax_inc", "IRPJ + CSLL sobre EBITDA positivo", "%", 0.34, PCT,
    "Simplificação conservadora: aplicado mês a mês, sem compensar prejuízos anteriores. Validar com contador.")
r += 1

section(P, r, "Custos fixos", 8); r += 1
EQ_LINK_ROW = r  # yearly links to the Equipe sheet (filled once it exists)
r += 2
inp("wage_growth", "Reajuste anual do custo de pessoal", "%", 0.05, PCT, "Premissa.")
inp("tech", "Tecnologia e infraestrutura (fora a IA por lead)", "R$/mês", [25000, 50000, 90000, 140000, 190000], BRL, "Nuvem, dados de mercado licenciados, ferramentas. Premissa.")
inp("ga", "Despesas gerais e administrativas", "R$/mês", [15000, 20000, 25000, 30000, 35000], BRL, "Sem escritório: operação remota, seguros empresariais, bancos, softwares de gestão. Premissa.")
r += 1
section(P, r, "Automação e serviços contratados (substituem a equipe)", 8); r += 1
inp("out_dev", "Apoio de engenharia: prestador de reserva + Claude Code + teste de invasão", "R$/mês", [15000, 17000, 19000, 21000, 23000], BRL,
    "Prestador para revisão de código, plantão, férias e picos (~R$ 8–15 mil); assinatura/uso do Claude Code; teste de invasão anual rateado. O engenheiro está na aba Equipe. Premissa.", key=True)
inp("out_data", "Ciência de dados sob demanda (avaliação de usado, ofertas, produtos B2B)", "R$/mês", [15000, 20000, 30000, 40000, 50000], BRL,
    "Consultoria por projeto; a coleta e a recalibração são automáticas. Premissa.")
inp("out_growth", "Agência e automação de mídia", "R$/mês", [15000, 20000, 30000, 40000, 50000], BRL, "Criativos e gestão de campanhas; lances automáticos. Premissa.")
inp("out_back", "Contabilidade, jurídico recorrente e encarregado de dados (DPO) como serviço", "R$/mês", [20000, 25000, 30000, 35000, 40000], BRL,
    "Contador (obrigatório), advogado regulatório e DPO exigido pela LGPD, todos contratados. Premissa.")
inp("out_ops", "Operação humana terceirizada fixa (revisão de ofertas, exceções)", "R$/mês", [8000, 12000, 18000, 24000, 30000], BRL,
    "Fila de revisão da coleta semanal e casos escalados pela IA. Os picos por compra estão em 'Atendimento humano + IA + operação por compra'. Premissa.")
inp("b2b_comm", "Comissão de representantes comerciais (vendas B2B e credenciamento)", "% da receita B2B", 0.15, PCT,
    "Representantes autônomos pagos por resultado em vez de equipe comercial. Premissa.")
r += 1

section(P, r, "Linha do tempo regulatória (calculada na aba Regulatório)", 8); r += 1
LINKROWS_START = r  # filled after the Regulatório sheet exists
r += 3

# ============================================================ Equipe (função por função)
E = wb.create_sheet("Equipe")
for col, w in zip("ABCDEFGHI", [34, 58, 15, 11, 11, 11, 11, 11, 58]):
    E.column_dimensions[col].width = w
put(E, "A1", "Carro Certo — Equipe mínima: exigida por lei e regulação + 1 engenheiro", bold=True, size=14)
put(E, "A2", "Só pessoas que a lei ou a regulação exigem. Todo o resto é IA ou serviço contratado (aba Premissas, seção Automação e serviços contratados). "
    "Encarregado de dados (LGPD) e contador também são obrigatórios, mas podem ser serviços externos.", italic=True, color=GREY, wrap=True)
E.merge_cells("A2:I2"); E.row_dimensions[2].height = 30
header_row(E, 4, ["Função", "Base legal / regulatória", "Custo/mês por pessoa (R$, com encargos ou pró-labore)", *[y.split(" ")[0] + " " + y.split(" ")[1] for y in YEARS], "Responsabilidades (o restante é automatizado)"])
roles = [
    ("Sócio-administrador (representante legal das duas empresas)", "Toda sociedade precisa de administrador (Código Civil). Assina contratos com bancos, seguradoras e concessionárias.", 30000, [1, 1, 1, 1, 1],
     "Representação legal, captação, negociação de parcerias e supervisão dos agentes de IA."),
    ("Corretor habilitado: diretor técnico da corretora + responsável certificado do correspondente e compliance", "Res. CNSP 493/2026 (diretor técnico com registro na SUSEP); Res. CMN 4.935/2021 (equipe certificada para crédito); PLD/FT e LGPD exigidos pelos bancos e pela SUSEP.", 25000, [1, 1, 1, 1, 1],
     "Responsável técnico e de compliance; aprova a fila de revisão de ofertas e as exceções regulatórias. Pode precisar de reforço se os bancos exigirem segregação de funções."),
    ("Engenheiro sênior usando Claude Code (não exigido por lei)", "Escolha de negócio: substitui a software house com custo menor e mantém o código e os dados sob controle da empresa (pesa na due diligence de bancos e investidores).", 32000, [1, 1, 1, 1, 1],
     "Desenvolvimento, operação e integrações com bancos e seguradoras. Revisão de código, plantão e picos com o prestador de reserva (Premissas)."),
]
e0 = 5
for i, (role, why, cost, heads, ai) in enumerate(roles):
    rr = e0 + i
    put(E, f"A{rr}", role, bold=True, wrap=True)
    put(E, f"B{rr}", why, color=GREY, wrap=True)
    put(E, f"C{rr}", cost, BRL, color=BLUE)
    for j, h in enumerate(heads):
        put(E, f"{CL(4 + j)}{rr}", h, NUM, color=BLUE, align="center")
    put(E, f"I{rr}", ai, color=GREY, wrap=True)
    E.row_dimensions[rr].height = 60
el = e0 + len(roles) - 1
tot = el + 1
put(E, f"A{tot}", "Total de pessoas", bold=True)
put(E, f"A{tot + 1}", "Folha mensal (R$, preços do Ano 1)", bold=True)
put(E, f"A{tot + 2}", "Compras por pessoa no ano", bold=True)
put(E, f"A{tot + 3}", "Referência: equipe enxuta anterior", color=GREY)
put(E, f"A{tot + 4}", "Referência: primeira versão (rampa genérica)", color=GREY)
for j, (old, lean) in enumerate(zip([10, 22, 40, 60, 80], [9, 11, 15, 20, 22])):
    cc = CL(4 + j)
    put(E, f"{cc}{tot}", f"=SUM({cc}{e0}:{cc}{el})", NUM, bold=True, align="center")
    put(E, f"{cc}{tot + 1}", f"=SUMPRODUCT($C${e0}:$C${el},{cc}{e0}:{cc}{el})", BRL, bold=True)
    put(E, f"{cc}{tot + 3}", lean, NUM, color=GREY, align="center")
    put(E, f"{cc}{tot + 4}", old, NUM, color=GREY, align="center")
put(E, f"B{tot + 1}", "O reajuste anual do custo de pessoal está na aba Premissas.", color=GREY)
EQ = {"heads": tot, "payroll": tot + 1, "per_buy": tot + 2}

# ============================================================ Regulatório
R = wb.create_sheet("Regulatório")
for col, w in zip("ABCDEFGH", [12, 52, 12, 14, 16, 16, 12, 62]):
    R.column_dimensions[col].width = w
put(R, "A1", "Carro Certo — Linha do tempo regulatória, custos e comissões", bold=True, size=14)
put(R, "A2", "Prazos e custos são premissas de planejamento (não confirmados). Etapas marcadas 'Sim' em Sequencial somam ao caminho crítico da trilha.",
    italic=True, color=GREY)
header_row(R, 4, ["Trilha", "Etapa", "Prazo (meses)", "Sequencial?", "Custo único (R$)", "Custo mensal (R$)", "", "Observação"])
steps = [
    ("Geral", "Estruturação jurídica e regulatória (advogado especializado)", 1, "Não", 60000, 0, "Estrutura societária: corretora e correspondente em CNPJs separados."),
    ("Seguro", "Habilitação do corretor pessoa física (diretor técnico)", 2.5, "Sim", 5000, 0, "Exame ou curso em instituição credenciada. Res. CNSP 493/2026 consolida as regras (vigência ~jan/2027)."),
    ("Seguro", "Abertura da corretora (CNAE 6622-3/00)", 1, "Não", 8000, 0, "Em paralelo à habilitação. Razão social com 'Corretora de Seguros'. Sem capital mínimo."),
    ("Seguro", "Registro na SUSEP ou em entidade autorreguladora", 0.5, "Sim", 0, 0, "Cadastro gratuito (gov.br). Registro único nacional pela CNSP 493/2026."),
    ("Seguro", "Códigos nas seguradoras + plataforma de multicálculo", 1, "Sim", 5000, 3000, "Cadastro em cada seguradora; o custo mensal é da plataforma de cotação."),
    ("Corban", "Abertura da correspondente (CNAE 6619-3/02)", 1, "Sim", 6000, 0, "Res. CMN 4.935/2021; não exige autorização do Banco Central."),
    ("Corban", "Certificação da equipe (FEBRABAN FBB-130 ou ANEPS) + PLD/FT", 0.5, "Sim", 2000, 0, "Para quem encaminha propostas de crédito de veículos."),
    ("Corban", "Credenciamento como subcorrespondente de um master", 0.5, "Sim", 0, 0, "Acesso rápido a vários bancos; o master retém parte da comissão."),
    ("Corban", "Compliance e controles recorrentes", 0, "Não", 0, 15000, "Auditoria do banco contratante, LGPD, PLD/FT, segurança."),
    ("Direto", "Due diligence e contratos diretos com bancos (após o início via master)", 10, "Sim", 150000, 0, "Controles, sistemas e auditoria; aumenta a comissão (aba Premissas)."),
]
r0 = 5
for i, (tr, et, pz, sq, cu, cm, ob) in enumerate(steps):
    rr = r0 + i
    put(R, f"A{rr}", tr, bold=True)
    put(R, f"B{rr}", et, wrap=True)
    put(R, f"C{rr}", pz, NUM1, color=BLUE)
    put(R, f"D{rr}", sq, color=BLUE, align="center")
    put(R, f"E{rr}", cu, BRL, color=BLUE)
    put(R, f"F{rr}", cm, BRL, color=BLUE)
    put(R, f"H{rr}", ob, color=GREY, wrap=True)
rl = r0 + len(steps) - 1
TR, PZ, SQ, CU, CM = (f"Regulatório!$A${r0}:$A${rl}", f"Regulatório!$C${r0}:$C${rl}", f"Regulatório!$D${r0}:$D${rl}",
                      f"Regulatório!$E${r0}:$E${rl}", f"Regulatório!$F${r0}:$F${rl}")
dv2 = DataValidation(type="list", formula1='"Sim,Não"'); R.add_data_validation(dv2); dv2.add(f"D{r0}:D{rl}")

o = rl + 2
section(R, o, "Resultados: meses de início (mês 1 = jan/2027)", 8)
outs = [
    ("ins_golive", "Início da receita de seguro (mês #)", f'=1+ROUNDUP(SUMIFS({PZ},{TR},"Seguro",{SQ},"Sim"),0)'),
    ("corban_golive", "Início da receita de financiamento via master (mês #)", f'=1+ROUNDUP(SUMIFS({PZ},{TR},"Corban",{SQ},"Sim"),0)'),
    ("direct_switch", "Início dos contratos diretos com bancos (mês #)", None),
    ("oneoff_start", "Custos únicos no mês 1: Geral + Seguro + Corban (R$)", f'=SUMIFS({CU},{TR},"Geral")+SUMIFS({CU},{TR},"Seguro")+SUMIFS({CU},{TR},"Corban")'),
    ("oneoff_direct", "Custo único na migração para contratos diretos (R$)", f'=SUMIFS({CU},{TR},"Direto")'),
    ("mo_ins", "Custo mensal da trilha Seguro, a partir do início (R$)", f'=SUMIFS({CM},{TR},"Seguro")'),
    ("mo_corban", "Custo mensal da trilha Corban, a partir do início (R$)", f'=SUMIFS({CM},{TR},"Corban")'),
]
RG = {}
for i, (name, label, formula) in enumerate(outs):
    rr = o + 1 + i
    put(R, f"B{rr}", label)
    RG[name] = f"Regulatório!$C${rr}"
    if name == "direct_switch":
        formula = f'={RG["corban_golive"]}+ROUNDUP(SUMIFS({PZ},{TR},"Direto",{SQ},"Sim"),0)'
    put(R, f"C{rr}", formula, BRL if "R$" in label else NUM, bold=True)

# commission comparison (filled with links after Premissas names exist)
cmp0 = o + len(outs) + 3
section(R, cmp0, "Comparação de comissões por contrato (premissas da aba Premissas)", 8)
header_row(R, cmp0 + 1, ["", "Canal", "Comissão", "Base (R$)", "Receita por contrato (R$)", "", "", "Observação"])

# ---- back to Premissas: link the timeline outputs
rr = LINKROWS_START
for name, label in [("ins_golive", "Início da receita de seguro"), ("corban_golive", "Início da receita de financiamento (via master)"),
                    ("direct_switch", "Início dos contratos diretos com bancos")]:
    put(P, f"A{rr}", label); put(P, f"B{rr}", "mês #", color=GREY)
    put(P, f"C{rr}", f"={RG[name]}", NUM, color=GREEN)
    put(P, f"H{rr}", "Calculado na aba Regulatório a partir dos prazos de cada etapa.", color=GREY, wrap=True)
    N[name] = f"Premissas!$C${rr}"
    rr += 1

for k, (name, label, unit, src_row, fmt) in enumerate([
        ("headcount", "Equipe (pessoas)", "pessoas", EQ["heads"], NUM),
        ("payroll", "Folha mensal, preços do Ano 1", "R$/mês", EQ["payroll"], BRL)]):
    rr = EQ_LINK_ROW + k
    put(P, f"A{rr}", label); put(P, f"B{rr}", unit, color=GREY)
    for j in range(5):
        put(P, f"{CL(3 + j)}{rr}", f"=Equipe!{CL(4 + j)}{src_row}", fmt, color=GREEN)
    put(P, f"H{rr}", "Calculado na aba Equipe (função por função).", color=GREY, wrap=True)
    V[name] = f"Premissas!$C${rr}:$G${rr}"

fin_amt = f"{N['price']}*(1-{N['desc']})*(1-{N['entry']})"
for i, (canal, comm, base, note) in enumerate([
    ("Financiamento via master (subcorrespondente)", f"={N['rate_master']}", f"={fin_amt}", "Receita por contrato financiado."),
    ("Financiamento com contrato direto", f"={N['rate_direct']}", f"={fin_amt}", "Receita por contrato financiado."),
    ("Seguro: apólice nova", f"={N['comm_new']}", f"={N['premium']}", "Por apólice, 1º ano."),
    ("Seguro: renovação", f"={N['comm_ren']}", f"={N['premium']}*(1+{N['prem_chg']})", "Por renovação."),
]):
    rr = cmp0 + 2 + i
    put(R, f"B{rr}", canal)
    put(R, f"C{rr}", comm, PCT2, color=GREEN)
    put(R, f"D{rr}", base, BRL, color=GREEN)
    put(R, f"E{rr}", f"=C{rr}*D{rr}", BRL, bold=True)
    put(R, f"H{rr}", note, color=GREY)
rr = cmp0 + 6
put(R, f"B{rr}", "Ganho por contrato ao migrar do master para o direto")
put(R, f"E{rr}", f"=E{cmp0 + 3}-E{cmp0 + 2}", BRL, bold=True)

# ============================================================ Mensal
M = wb.create_sheet("Mensal")
M.column_dimensions["A"].width = 50
M.column_dimensions["B"].width = 11
for m in range(NM):
    M.column_dimensions[CL(3 + m)].width = 12
M.freeze_panes = "C5"
put(M, "A1", "Carro Certo — Modelo mensal (60 meses)", bold=True, size=14)
put(M, "A2", "Só fórmulas: altere as premissas nas abas Premissas e Regulatório.", italic=True, color=GREY)
ROW = {}
mr = 4


def mrow(name, label, unit, formula_fn, fmt, bold=False, color=BLACK, fill=None):
    """formula_fn(col_letter, m_index_1based) -> formula string."""
    global mr
    put(M, f"A{mr}", label, bold=bold, fill=fill)
    put(M, f"B{mr}", unit, color=GREY, fill=fill)
    for m in range(1, NM + 1):
        c = CL(2 + m)
        put(M, f"{c}{mr}", formula_fn(c, m), fmt, bold=bold, color=color, fill=fill)
    ROW[name] = mr
    mr += 1


def ref(name, c):
    return f"{c}${ROW[name]}" if False else f"{c}{ROW[name]}"


def yv(name, c):
    return f"INDEX({V[name]},1,{c}${ROW['year']})"


# header rows
put(M, "A4", "Mês #", bold=True, fill=SUB); put(M, "B4", "", fill=SUB)
for m in range(1, NM + 1):
    put(M, f"{CL(2 + m)}4", m, NUM, bold=True, fill=SUB, align="center")
ROW["month"] = 4; mr = 5
mrow("date", "Mês", "", lambda c, m: f"=DATE(2027,{m},1)", "mmm/yy", bold=True)
mrow("year", "Ano do modelo (1–5)", "", lambda c, m: f"=INT(({c}$4-1)/12)+1", NUM)
mr += 1

section(M, mr, "Funil de aquisição", 2); mr += 1
mrow("budget", "Investimento em mídia", "R$", lambda c, m: f"={yv('budget', c)}", BRL)
mrow("cpl", "Custo por lead", "R$", lambda c, m: f"={yv('cpl', c)}*{N['m_cpl']}", BRL2)
mrow("leads_paid", "Leads pagos", "leads", lambda c, m: f"=IF({c}{ROW['cpl']}>0,{c}{ROW['budget']}/{c}{ROW['cpl']},0)", NUM)
mrow("leads_org", "Leads orgânicos e indicação", "leads", lambda c, m: f"={c}{ROW['leads_paid']}*{yv('organic', c)}", NUM)
mrow("leads", "Leads totais", "leads", lambda c, m: f"={c}{ROW['leads_paid']}+{c}{ROW['leads_org']}", NUM, bold=True)
mrow("conv", "Conversão lead → compra", "%", lambda c, m: f"={yv('conv', c)}*{N['m_conv']}", PCT)
mrow("buys", "Compras de 0 km pelo Carro Certo", "carros", lambda c, m: f"={c}{ROW['leads']}*{c}{ROW['conv']}", NUM, bold=True)
mr += 1

section(M, mr, "Financiamento", 2); mr += 1
mrow("corban_on", "Correspondente ativo (1 = sim)", "", lambda c, m: f"=IF({c}$4>={N['corban_golive']},1,0)", NUM)
mrow("contracts", "Contratos financiados via Carro Certo", "contratos",
     lambda c, m: f"={c}{ROW['buys']}*{N['fin_share']}*{yv('fin_att', c)}*{N['m_att']}*{c}{ROW['corban_on']}", NUM)
mrow("fin_amt", "Valor financiado médio", "R$", lambda c, m: f"={N['price']}*(1-{N['desc']})*(1-{N['entry']})", BRL)
mrow("fin_rate", "Comissão efetiva (mix master e direto)", "%",
     lambda c, m: f"=IF({c}$4>={N['direct_switch']},{N['share_direct']}*{N['rate_direct']}+(1-{N['share_direct']})*{N['rate_master']},{N['rate_master']})", PCT2)
mrow("rev_fin", "Receita de financiamento", "R$", lambda c, m: f"={c}{ROW['contracts']}*{c}{ROW['fin_amt']}*{c}{ROW['fin_rate']}", BRL, bold=True)
mr += 1

section(M, mr, "Seguro", 2); mr += 1
mrow("ins_on", "Corretora ativa (1 = sim)", "", lambda c, m: f"=IF({c}$4>={N['ins_golive']},1,0)", NUM)
mrow("pol_new", "Apólices novas", "apólices", lambda c, m: f"={c}{ROW['buys']}*{yv('ins_att', c)}*{N['m_att']}*{c}{ROW['ins_on']}", NUM)
renew_row = mr
mrow("pol_ren", "Renovações", "apólices",
     lambda c, m: "=0" if m <= 12 else f"={CL(2 + m - 12)}{renew_row - 1}*{N['r1']}+{CL(2 + m - 12)}{renew_row}*{N['r2']}", NUM)
mrow("rev_ins_new", "Receita de apólices novas", "R$", lambda c, m: f"={c}{ROW['pol_new']}*{N['premium']}*{N['comm_new']}", BRL)
mrow("rev_ins_ren", "Receita de renovações", "R$", lambda c, m: f"={c}{ROW['pol_ren']}*{N['premium']}*(1+{N['prem_chg']})*{N['comm_ren']}", BRL)
mrow("rev_ins", "Receita de seguro", "R$", lambda c, m: f"={c}{ROW['rev_ins_new']}+{c}{ROW['rev_ins_ren']}", BRL, bold=True)
mr += 1

section(M, mr, "Concessionárias, usado, complementos e B2B", 2); mr += 1
mrow("dealer_sales", "Vendas com taxa paga pela concessionária", "vendas",
     lambda c, m: f"=IF({c}$4>={N['dealer_golive']},{c}{ROW['buys']}*{yv('dealer_cov', c)},0)", NUM)
mrow("rev_dealer", "Receita de concessionárias", "R$", lambda c, m: f"={c}{ROW['dealer_sales']}*{N['dealer_fee']}", BRL, bold=True)
mrow("rev_trade", "Receita de usados encaminhados", "R$", lambda c, m: f"={c}{ROW['buys']}*{N['trade_share']}*{yv('route', c)}*{N['trade_fee']}", BRL, bold=True)
mrow("rev_addon", "Receita de complementos", "R$", lambda c, m: f"={c}{ROW['buys']}*{N['addon_att']}*{N['addon_fee']}", BRL, bold=True)
mrow("rev_b2b", "Receita B2B (dados e API)", "R$", lambda c, m: f"={yv('b2b', c)}", BRL, bold=True)
mr += 1

section(M, mr, "Resultado", 2); mr += 1
mrow("rev", "Receita bruta total", "R$",
     lambda c, m: "=" + "+".join(f"{c}{ROW[k]}" for k in ["rev_fin", "rev_ins", "rev_dealer", "rev_trade", "rev_addon", "rev_b2b"]), BRL, bold=True)
mrow("tax_rev", "(−) Tributos sobre a receita", "R$", lambda c, m: f"=-{c}{ROW['rev']}*{N['tax_rev']}", BRL)
mrow("net_rev", "Receita líquida", "R$", lambda c, m: f"={c}{ROW['rev']}+{c}{ROW['tax_rev']}", BRL, bold=True)
mrow("var_lead", "(−) IA + WhatsApp por lead", "R$", lambda c, m: f"=-{c}{ROW['leads']}*{N['cost_lead']}", BRL)
mrow("var_buy", "(−) Operação por compra", "R$", lambda c, m: f"=-{c}{ROW['buys']}*{N['cost_purchase']}", BRL)
mrow("var_basic", "(−) Consultas básicas de placa", "R$", lambda c, m: f"=-{c}{ROW['leads']}*{N['plate_share']}*{N['lookup_basic']}", BRL)
mrow("var_hist", "(−) Histórico completo de placa", "R$", lambda c, m: f"=-{c}{ROW['buys']}*{N['hist_per_buy']}*{N['lookup_full']}", BRL)
mrow("var_credere", "(−) Comissão repassada à Credere", "R$", lambda c, m: f"=-{c}{ROW['rev_fin']}*{N['credere_comm']}", BRL)
mrow("mkt", "(−) Mídia de performance", "R$", lambda c, m: f"=-{c}{ROW['budget']}", BRL)
mrow("contrib", "Margem de contribuição", "R$", lambda c, m: f"={c}{ROW['net_rev']}+{c}{ROW['var_lead']}+{c}{ROW['var_buy']}+{c}{ROW['var_basic']}+{c}{ROW['var_hist']}+{c}{ROW['var_credere']}+{c}{ROW['mkt']}", BRL, bold=True)
mrow("people", "(−) Pessoal", "R$",
     lambda c, m: f"=-{yv('payroll', c)}*(1+{N['wage_growth']})^({c}${ROW['year']}-1)", BRL)
mrow("tech", "(−) Tecnologia e infraestrutura", "R$", lambda c, m: f"=-{yv('tech', c)}", BRL)
mrow("ga", "(−) Despesas gerais e administrativas", "R$", lambda c, m: f"=-{yv('ga', c)}", BRL)
mrow("outsourced", "(−) Automação e serviços contratados", "R$",
     lambda c, m: "=-(" + "+".join(yv(k, c) for k in ["out_dev", "out_data", "out_growth", "out_back", "out_ops"]) + ")", BRL)
mrow("b2b_comm", "(−) Comissão de representantes B2B", "R$", lambda c, m: f"=-{c}{ROW['rev_b2b']}*{N['b2b_comm']}", BRL)
mrow("reg_mo", "(−) Regulatório recorrente (compliance, multicálculo)", "R$",
     lambda c, m: f"=-({c}{ROW['corban_on']}*{RG['mo_corban']}+{c}{ROW['ins_on']}*{RG['mo_ins']})", BRL)
mrow("credere_fee", "(−) Mensalidade da Credere ou similar", "R$", lambda c, m: f"=-{c}{ROW['corban_on']}*{N['credere_fee']}", BRL)
mrow("reg_once", "(−) Regulatório pontual (estruturação, habilitação, contratos diretos)", "R$",
     lambda c, m: f"=-(IF({c}$4=1,{RG['oneoff_start']},0)+IF({c}$4={N['direct_switch']},{RG['oneoff_direct']},0))", BRL)
mrow("ebitda", "EBITDA", "R$",
     lambda c, m: f"={c}{ROW['contrib']}+{c}{ROW['people']}+{c}{ROW['tech']}+{c}{ROW['ga']}+{c}{ROW['outsourced']}+{c}{ROW['b2b_comm']}+{c}{ROW['reg_mo']}+{c}{ROW['credere_fee']}+{c}{ROW['reg_once']}", BRL, bold=True)
mrow("tax_inc", "(−) IRPJ + CSLL (simplificado)", "R$", lambda c, m: f"=-MAX(0,{c}{ROW['ebitda']})*{N['tax_inc']}", BRL)
mrow("fco", "Fluxo de caixa operacional", "R$", lambda c, m: f"={c}{ROW['ebitda']}+{c}{ROW['tax_inc']}", BRL, bold=True)
cum_row = mr
mrow("cash", "Caixa acumulado (sem aportes)", "R$", lambda c, m: f"={c}{ROW['fco']}" if m == 1 else f"={CL(1 + m)}{cum_row}+{c}{ROW['fco']}", BRL, bold=True)
mrow("first_pos", "Auxiliar: mês com EBITDA positivo", "mês #", lambda c, m: f'=IF({c}{ROW["ebitda"]}>0,{c}$4,"")', NUM, color=GREY)

# ============================================================ Resumo Anual
S = wb.create_sheet("Resumo Anual", 1)
S.column_dimensions["A"].width = 52
for col in "BCDEFGH":
    S.column_dimensions[col].width = 17
put(S, "A1", "Carro Certo — Resumo anual", bold=True, size=14)
put(S, "A2", "Valores monetários em R$ mil. Puxado da aba Mensal.", italic=True, color=GREY)
header_row(S, 4, ["Indicador", *YEARS, "5 anos", ""], widths=None)
yr_rng = f"Mensal!$C${ROW['year']}:${CL(2 + NM)}${ROW['year']}"
SR = {}
sr = 5


def srow(name, label, fmt, kind="sum", src=None, formula=None, bold=False, total="sum"):
    """kind sum: SUMIF of a Mensal row; formula: callable(col_letter)->formula."""
    global sr
    put(S, f"A{sr}", label, bold=bold)
    for i in range(5):
        c = CL(2 + i)
        if kind == "sum":
            rng = f"Mensal!$C${ROW[src]}:${CL(2 + NM)}${ROW[src]}"
            fx = f"=SUMIF({yr_rng},{i + 1},{rng})"
        else:
            fx = formula(c)
        put(S, f"{c}{sr}", fx, fmt, bold=bold)
    if total == "sum":
        put(S, f"G{sr}", f"=SUM(B{sr}:F{sr})", fmt, bold=bold)
    elif total:
        put(S, f"G{sr}", total(sr), fmt, bold=bold)
    SR[name] = sr
    sr += 1


section(S, sr, "Volume", 7); sr += 1
srow("leads", "Leads", NUM, src="leads")
srow("buys", "Compras de 0 km", NUM, src="buys", bold=True)
srow("share", "Market share no mercado de 0 km", PCT2, kind="f", formula=lambda c: f"={c}{SR['buys']}/{N['market']}", total=None)
srow("contracts", "Contratos de financiamento", NUM, src="contracts")
srow("pol_new", "Apólices novas", NUM, src="pol_new")
srow("pol_ren", "Renovações de seguro", NUM, src="pol_ren")
sr += 1
section(S, sr, "Receita (R$ mil)", 7); sr += 1
for k, lab in [("rev_fin", "Financiamento"), ("rev_ins_new", "Seguro: apólices novas"), ("rev_ins_ren", "Seguro: renovações"),
               ("rev_dealer", "Concessionárias"), ("rev_trade", "Usados encaminhados"), ("rev_addon", "Complementos"), ("rev_b2b", "B2B (dados e API)")]:
    srow(k, lab, BRLK, src=k)
srow("rev", "Receita bruta total", BRLK, src="rev", bold=True)
srow("growth", "Crescimento da receita", PCT, kind="f",
     formula=lambda c: '=""' if c == "B" else f"=IF({CL(ord(c) - 65)}{SR['rev']}>0,{c}{SR['rev']}/{CL(ord(c) - 65)}{SR['rev']}-1,0)", total=None)
sr += 1
section(S, sr, "Resultado (R$ mil)", 7); sr += 1
for k, lab, b in [("tax_rev", "(−) Tributos sobre a receita", False), ("net_rev", "Receita líquida", True), ("var_lead", "(−) IA + WhatsApp por lead", False),
                  ("var_buy", "(−) Operação por compra", False), ("var_basic", "(−) Consultas básicas de placa", False),
                  ("var_hist", "(−) Histórico completo de placa", False), ("var_credere", "(−) Comissão repassada à Credere", False), ("mkt", "(−) Mídia de performance", False), ("contrib", "Margem de contribuição", True),
                  ("people", "(−) Pessoal", False), ("tech", "(−) Tecnologia e infraestrutura", False), ("ga", "(−) Gerais e administrativas", False),
                  ("outsourced", "(−) Automação e serviços contratados", False), ("b2b_comm", "(−) Comissão de representantes B2B", False),
                  ("reg_mo", "(−) Regulatório recorrente", False), ("credere_fee", "(−) Mensalidade da Credere ou similar", False), ("reg_once", "(−) Regulatório pontual", False), ("ebitda", "EBITDA", True),
                  ("tax_inc", "(−) IRPJ + CSLL", False), ("fco", "Fluxo de caixa operacional", True)]:
    srow(k, lab, BRLK, src=k, bold=b)
srow("margin", "Margem EBITDA", PCT, kind="f", formula=lambda c: f"=IF({c}{SR['rev']}>0,{c}{SR['ebitda']}/{c}{SR['rev']},0)",
     total=lambda r_: f"=IF(G{SR['rev']}>0,G{SR['ebitda']}/G{SR['rev']},0)")
srow("cash_end", "Caixa acumulado no fim do ano (sem aportes)", BRLK, kind="f",
     formula=lambda c: f"=INDEX(Mensal!$C${ROW['cash']}:${CL(2 + NM)}${ROW['cash']},1,{(ord(c) - 65) * 12})", total=None)
sr += 1
section(S, sr, "Unidade econômica do ano", 7); sr += 1
srow("rev_per_buy", "Receita transacional por compra (sem renovações e B2B)", BRL, kind="f",
     formula=lambda c: f"=IF({c}{SR['buys']}>0,({c}{SR['rev_fin']}+{c}{SR['rev_ins_new']}+{c}{SR['rev_dealer']}+{c}{SR['rev_trade']}+{c}{SR['rev_addon']})/{c}{SR['buys']},0)", total=None)
srow("cac", "CAC: mídia por compra", BRL, kind="f", formula=lambda c: f"=IF({c}{SR['buys']}>0,-{c}{SR['mkt']}/{c}{SR['buys']},0)", total=None)
sr += 1
section(S, sr, "Indicadores-chave", 7); sr += 1
KPI = {}
for name, label, fx, fmt in [
    ("funding", "Necessidade de caixa (pior saldo acumulado)", f"=-MIN(0,MIN(Mensal!$C${ROW['cash']}:${CL(2 + NM)}${ROW['cash']}))", BRL),
    ("trough", "Mês do pior saldo de caixa", f"=INDEX(Mensal!$C$4:${CL(2 + NM)}$4,1,MATCH(MIN(Mensal!$C${ROW['cash']}:${CL(2 + NM)}${ROW['cash']}),Mensal!$C${ROW['cash']}:${CL(2 + NM)}${ROW['cash']},0))", NUM),
    ("breakeven", "Primeiro mês com EBITDA positivo", f'=IF(COUNT(Mensal!$C${ROW["first_pos"]}:${CL(2 + NM)}${ROW["first_pos"]})=0,"Não atinge",MIN(Mensal!$C${ROW["first_pos"]}:${CL(2 + NM)}${ROW["first_pos"]}))', NUM),
    ("rev5", "Receita bruta acumulada em 5 anos", f"=G{SR['rev']}*1", BRL),
    ("ebitda_y5", "EBITDA do Ano 5", f"=F{SR['ebitda']}", BRL),
]:
    put(S, f"A{sr}", label, bold=True)
    put(S, f"B{sr}", fx, fmt, bold=True)
    KPI[name] = f"'Resumo Anual'!$B${sr}"
    sr += 1
# Decomposition of Ano 5 for the EBITDA sensitivity (linear in purchases and leads)
sr += 1
section(S, sr, "Decomposição do Ano 5 (usada na sensibilidade de EBITDA)", 7); sr += 1
DEC = {}
for name, label, fx in [
    ("P", "Contribuição ligada a compras (receita exceto B2B, líquida de tributos, − operação, histórico de placa e comissão da Credere)",
     f"=(F{SR['rev']}-F{SR['rev_b2b']})*(1-{N['tax_rev']})+F{SR['var_buy']}+F{SR['var_hist']}+F{SR['var_credere']}"),
    ("L", "Custo ligado a leads (IA + WhatsApp + consulta básica de placa)", f"=-(F{SR['var_lead']}+F{SR['var_basic']})"),
    ("B", "B2B líquido de tributos e de comissão de representantes", f"=F{SR['rev_b2b']}*(1-{N['tax_rev']})+F{SR['b2b_comm']}"),
    ("MK", "Mídia", f"=-F{SR['mkt']}"),
    ("FX", "Fixos, serviços contratados e regulatório", f"=-(F{SR['people']}+F{SR['tech']}+F{SR['ga']}+F{SR['outsourced']}+F{SR['reg_mo']}+F{SR['credere_fee']}+F{SR['reg_once']})"),
    ("CHK", "Checagem: B + P − L − Mídia − Fixos = EBITDA Ano 5 (deve ser zero)", None),
]:
    put(S, f"A{sr}", label, wrap=True)
    DEC[name] = f"'Resumo Anual'!$F${sr}"
    if name == "CHK":
        fx = f"={DEC['B']}+{DEC['P']}-{DEC['L']}-{DEC['MK']}-{DEC['FX']}-'Resumo Anual'!$F${SR['ebitda']}"
    put(S, f"F{sr}", fx, BRLK)
    sr += 1

for j in range(5):
    cc = CL(4 + j)
    put(E, f"{cc}{EQ['per_buy']}", f"=IF({cc}{EQ['heads']}>0,'Resumo Anual'!{CL(2 + j)}{SR['buys']}/{cc}{EQ['heads']},0)", NUM, bold=True, align="center")

# chart: revenue mix + EBITDA
ch = BarChart(); ch.type = "col"; ch.grouping = "stacked"; ch.overlap = 100
ch.title = "Receita por fonte e EBITDA (R$)"; ch.y_axis.title = "R$"; ch.height = 8; ch.width = 22
src_rows = [SR[k] for k in ["rev_fin", "rev_ins_new", "rev_ins_ren", "rev_dealer", "rev_trade", "rev_addon", "rev_b2b"]]
for rr_ in src_rows:
    ch.add_data(Reference(S, min_col=1, max_col=6, min_row=rr_), titles_from_data=True, from_rows=True)
ch.set_categories(Reference(S, min_col=2, max_col=6, min_row=4))
ln = LineChart(); ln.add_data(Reference(S, min_col=1, max_col=6, min_row=SR["ebitda"]), titles_from_data=True, from_rows=True)
ch += ln
ch.roundedCorners = False; ch.legend.overlay = False; ch.title.overlay = False; ch.y_axis.title.overlay = False
ch.x_axis.delete = False; ch.y_axis.delete = False
S.add_chart(ch, f"A{sr + 2}")

# ============================================================ Unit Economics & Sensibilidades
U = wb.create_sheet("Sensibilidades", 2)
U.column_dimensions["A"].width = 46
for col in "BCDEFGH":
    U.column_dimensions[col].width = 15
put(U, "A1", "Carro Certo — Unidade econômica e sensibilidades", bold=True, size=14)
put(U, "A2", "Regime do Ano 5, com o cenário ativo. Todas as tabelas são fórmulas: mudam com as premissas.", italic=True, color=GREY)
y5 = lambda name: f"INDEX({V[name]},1,5)"  # noqa: E731
ur = 4
section(U, ur, "Unidade econômica por compra (Ano 5)", 8); ur += 1
UE = {}
rows_ue = [
    ("fin_amt", "Valor financiado médio", f"={fin_amt}", BRL),
    ("mix", "Comissão de financiamento no regime (mix direto e master)", f"={N['share_direct']}*{N['rate_direct']}+(1-{N['share_direct']})*{N['rate_master']}", PCT2),
    ("r_fin", "Receita de financiamento por compra", None, BRL),
    ("r_ins", "Receita de seguro (1º ano) por compra", f"={y5('ins_att')}*{N['m_att']}*{N['premium']}*{N['comm_new']}", BRL),
    ("r_dealer", "Receita de concessionária por compra", f"={y5('dealer_cov')}*{N['dealer_fee']}", BRL),
    ("r_trade", "Receita de usado por compra", f"={N['trade_share']}*{y5('route')}*{N['trade_fee']}", BRL),
    ("r_addon", "Receita de complementos por compra", f"={N['addon_att']}*{N['addon_fee']}", BRL),
    ("r_trans", "Receita transacional por compra", None, BRL),
    ("ren_n", "Renovações esperadas por apólice (3 renovações)", f"={N['r1']}*(1+{N['r2']}+{N['r2']}^2)", '0.00'),
    ("r_ren", "Receita de renovações por compra", f"={y5('ins_att')}*{N['m_att']}*{N['premium']}*(1+{N['prem_chg']})*{N['comm_ren']}", BRL),
    ("ltv", "LTV bruto por compra (transacional + renovações)", None, BRL),
    ("conv5", "Conversão lead → compra", f"={y5('conv')}*{N['m_conv']}", PCT),
    ("c_hist", "Histórico completo de placa por compra", f"={N['hist_per_buy']}*{N['lookup_full']}", BRL),
    ("c_credere", "Comissão repassada à Credere por compra", None, BRL),
    ("c_lead", "Custo por lead (IA + WhatsApp + consulta básica)", f"={N['cost_lead']}+{N['plate_share']}*{N['lookup_basic']}", BRL2),
    ("ltv_net", "LTV líquido de tributos, operação, consultas e IA por lead", None, BRL),
    ("cac", "CAC (mídia por compra, já com orgânicos)", f"={y5('cpl')}*{N['m_cpl']}/(UE_conv5*(1+{y5('organic')}))", BRL),
    ("ltv_cac", "LTV líquido / CAC", None, MULT),
    ("unit", "Contribuição por compra (LTV líquido − CAC)", None, BRL),
]
for name, label, fx, fmt in rows_ue:
    UE[name] = f"$B${ur}"
    put(U, f"A{ur}", label, bold=name in ("r_trans", "ltv_cac", "unit"))
    U[f"B{ur}"].number_format = fmt
    U[f"B{ur}"].font = f(bold=name in ("r_trans", "ltv_cac", "unit"))
    U[f"B{ur}"].value = fx
    ur += 1
U[UE["r_fin"].replace("$", "")].value = f"={N['fin_share']}*{y5('fin_att')}*{N['m_att']}*{UE['fin_amt']}*{UE['mix']}"
U[UE["r_trans"].replace("$", "")].value = f"={UE['r_fin']}+{UE['r_ins']}+{UE['r_dealer']}+{UE['r_trade']}+{UE['r_addon']}"
U[UE["r_ren"].replace("$", "")].value = U[UE["r_ren"].replace("$", "")].value + f"*{UE['ren_n']}"
U[UE["ltv"].replace("$", "")].value = f"={UE['r_trans']}+{UE['r_ren']}"
U[UE["c_credere"].replace("$", "")].value = f"={N['credere_comm']}*{UE['r_fin']}"
U[UE["ltv_net"].replace("$", "")].value = (f"={UE['ltv']}*(1-{N['tax_rev']})-{N['cost_purchase']}-{UE['c_hist']}-{UE['c_credere']}"
                                           f"-{UE['c_lead']}/{UE['conv5']}")
U[UE["cac"].replace("$", "")].value = U[UE["cac"].replace("$", "")].value.replace("UE_conv5", UE["conv5"])
U[UE["ltv_cac"].replace("$", "")].value = f"=IF({UE['cac']}>0,{UE['ltv_net']}/{UE['cac']},0)"
U[UE["unit"].replace("$", "")].value = f"={UE['ltv_net']}-{UE['cac']}"
put(U, f"C{UE['ren_n'].replace('$B$', '')}", "Renovação nos anos 2, 3 e 4, com retenções da aba Premissas.", color=GREY)


def table(title, note, row_label, col_label, row_vals, col_vals, row_fmt, col_fmt, cell_fx, out_fmt, base_row=None, base_col=None):
    global ur
    ur += 1
    section(U, ur, title, 8); ur += 1
    put(U, f"A{ur}", note, italic=True, color=GREY, wrap=True)
    U.row_dimensions[ur].height = 28
    ur += 1
    put(U, f"A{ur}", f"{row_label} ↓  ·  {col_label} →", bold=True)
    for j, cv in enumerate(col_vals):
        put(U, f"{CL(2 + j)}{ur}", cv, col_fmt, color=BLUE, bold=True, fill=SUB, align="center")
    hdr = ur; ur += 1
    for i, rv in enumerate(row_vals):
        put(U, f"A{ur}", rv, row_fmt, color=BLUE, bold=True, align="right")
        for j in range(len(col_vals)):
            cc = CL(2 + j)
            cell = put(U, f"{cc}{ur}", cell_fx(f"$A{ur}", f"{cc}${hdr}"), out_fmt)
            if base_row is not None and i == base_row and j == base_col:
                cell.fill = YELLOW
        ur += 1


table("1. Receita transacional por compra (R$): attach de seguro × attach de financiamento",
      "Attach absoluto no Ano 5; demais itens como na unidade econômica. Fundo amarelo = célula mais próxima da premissa base.",
      "Attach de seguro", "Attach de financiamento", [0.20, 0.30, 0.40, 0.50, 0.60], [0.30, 0.40, 0.50, 0.60, 0.70], PCT, PCT,
      lambda rr_, cc: f"={N['fin_share']}*{cc}*{UE['fin_amt']}*{UE['mix']}+{rr_}*{N['premium']}*{N['comm_new']}+{UE['r_dealer']}+{UE['r_trade']}+{UE['r_addon']}",
      BRL, base_row=2, base_col=3)
table("2. LTV líquido / CAC: conversão × custo por lead",
      "Com mais conversão, a IA e a consulta de placa por lead pesam menos por compra e o CAC cai. Abaixo de 3,0x, o crescimento consome caixa demais.",
      "Conversão", "CPL (R$)", [0.02, 0.03, 0.04, 0.05, 0.06], [25, 35, 45, 55, 65], PCT, BRL,
      lambda rr_, cc: (f"=IF({cc}>0,({UE['ltv']}*(1-{N['tax_rev']})-{N['cost_purchase']}-{UE['c_hist']}-{UE['c_credere']}-{UE['c_lead']}/{rr_})"
                       f"/({cc}/({rr_}*(1+{y5('organic')}))),0)"), MULT, base_row=3, base_col=1)
ins_total = f"'Resumo Anual'!$G${SR['rev_ins_new']}+'Resumo Anual'!$G${SR['rev_ins_ren']}"
table("3. Receita de seguro em 5 anos (R$): multiplicador de attach × comissão de corretagem",
      "Exato por linearidade: escala a receita de seguro do cenário ativo. A comissão de renovação varia na mesma proporção da comissão de apólice nova.",
      "Multiplicador de attach", "Comissão (apólice nova)", [0.7, 0.85, 1.0, 1.15, 1.3], [0.12, 0.15, 0.18, 0.21, 0.24], MULT, PCT,
      lambda rr_, cc: f"=({ins_total})*{rr_}*{cc}/{N['comm_new']}", BRL, base_row=2, base_col=2)
table("4. EBITDA do Ano 5 (R$): multiplicador de conversão × multiplicador de CPL",
      "Exato por linearidade, a partir da decomposição do Ano 5 (aba Resumo Anual). Multiplicadores sobre o cenário ativo; mídia e fixos constantes.",
      "Mult. de conversão", "Mult. de CPL", [0.6, 0.8, 1.0, 1.2, 1.4], [0.7, 0.85, 1.0, 1.15, 1.3], MULT, MULT,
      lambda rr_, cc: f"={DEC['B']}+{DEC['P']}*{rr_}/{cc}-{DEC['L']}/{cc}-{DEC['MK']}-{DEC['FX']}", BRL, base_row=2, base_col=2)
mr_ = f"Mensal!$C$4:${CL(2 + NM)}$4"
ct_ = f"Mensal!$C${ROW['contracts']}:${CL(2 + NM)}${ROW['contracts']}"
am_ = f"Mensal!$C${ROW['fin_amt']}:${CL(2 + NM)}${ROW['fin_amt']}"
table("5. Receita de financiamento em 5 anos (R$): comissão do contrato direto × mês de início dos contratos diretos",
      "Mostra quanto vale antecipar os contratos diretos com bancos (vs. ficar como subcorrespondente). Volume de contratos do cenário ativo.",
      "Comissão direta", "Mês de início do direto", [0.015, 0.0175, 0.02, 0.0225, 0.025], [7, 10, 13, 19, 25], PCT2, NUM,
      lambda rr_, cc: (f"=SUMPRODUCT({ct_},{am_},({mr_}>={cc})*({N['share_direct']}*{rr_}+(1-{N['share_direct']})*{N['rate_master']})"
                       f"+({mr_}<{cc})*{N['rate_master']})"), BRL, base_row=2, base_col=2)

# ============================================================ Capa
C = wb.create_sheet("Capa", 0)
C.column_dimensions["A"].width = 4
C.column_dimensions["B"].width = 58
C.column_dimensions["C"].width = 22
C.column_dimensions["D"].width = 60
put(C, "B2", "Carro Certo — Modelo de negócio (5 anos)", bold=True, size=18, color=INK)
put(C, "B3", f"Versão de {date(2026, 11, 22):%d/%m/%Y}. Modelo mensal de 2027 a 2031, com receitas de financiamento, seguro, concessionárias, usado, complementos e B2B.",
    color=GREY, wrap=True)
C.row_dimensions[3].height = 30
put(C, "B5", "Resultados do cenário ativo", bold=True, size=12, color=VERM)
put(C, "B6", "Cenário"); put(C, "C6", f"={N['scen']}", color=GREEN, bold=True)
caprows = [
    ("Receita bruta acumulada em 5 anos", KPI["rev5"], BRL),
    ("EBITDA do Ano 5", KPI["ebitda_y5"], BRL),
    ("Margem EBITDA do Ano 5", f"'Resumo Anual'!$F${SR['margin']}", PCT),
    ("Compras de 0 km no Ano 5", f"'Resumo Anual'!$F${SR['buys']}", NUM),
    ("Market share no Ano 5", f"'Resumo Anual'!$F${SR['share']}", PCT2),
    ("Necessidade de caixa (pior saldo acumulado)", KPI["funding"], BRL),
    ("Mês do pior saldo de caixa (1 = jan/2027)", KPI["trough"], NUM),
    ("Primeiro mês com EBITDA positivo", KPI["breakeven"], NUM),
    ("LTV líquido / CAC no Ano 5", f"Sensibilidades!{UE['ltv_cac']}", MULT),
    ("Receita transacional por compra no Ano 5", f"Sensibilidades!{UE['r_trans']}", BRL),
]
for i, (lab, rf, fmt) in enumerate(caprows):
    put(C, f"B{7 + i}", lab)
    put(C, f"C{7 + i}", f"={rf}", fmt, color=GREEN, bold=True)
rr = 7 + len(caprows) + 1
put(C, f"B{rr}", "Como usar", bold=True, size=12, color=VERM); rr += 1
for lab, desc in [
    ("Premissas", "Todas as entradas. Troque o cenário em 'Cenário ativo'."),
    ("Equipe", "Pessoas exigidas por lei e regulação + 1 engenheiro usando Claude Code. Define a folha de pagamento."),
    ("Regulatório", "Prazos e custos de corretora (SUSEP) e correspondente bancário; definem os meses de início das receitas. Inclui a comparação de comissões."),
    ("Resumo Anual", "Volume, receita por fonte, resultado, caixa e indicadores, com gráfico."),
    ("Sensibilidades", "Unidade econômica por compra e 5 tabelas de sensibilidade."),
    ("Mensal", "Motor do modelo, mês a mês (só fórmulas)."),
]:
    put(C, f"B{rr}", lab, bold=True); put(C, f"D{rr}", desc, color=GREY, wrap=True); rr += 1
rr += 1
put(C, f"B{rr}", "Legenda de cores", bold=True, size=12, color=VERM); rr += 1
put(C, f"B{rr}", "Azul = premissa editável", color=BLUE); rr += 1
put(C, f"B{rr}", "Fundo amarelo = premissa-chave", fill=YELLOW); rr += 1
put(C, f"B{rr}", "Preto = fórmula"); rr += 1
put(C, f"B{rr}", "Verde = vínculo com outra aba", color=GREEN); rr += 2
put(C, f"B{rr}", "Limites do modelo", bold=True, size=12, color=VERM); rr += 1
for t in [
    "Todas as premissas são de planejamento e precisam de validação (comissões com bancos e seguradoras, conversão com testes reais).",
    "Tributos simplificados (lucro presumido; IR/CSLL sobre EBITDA positivo, sem compensar prejuízos). A Reforma Tributária a partir de 2027 muda o cálculo.",
    "Custos de consulta de placa e da Credere são faixas públicas de provedores menores e preços de página oficial: Serasa e Assertiva só passam preço sob proposta. Validar antes de decidir.",
    "Sem capital de giro: comissões recebidas no mês da venda. Na prática, bancos e seguradoras pagam com defasagem, o que aumenta a necessidade de caixa.",
    "Sem capex, depreciação ou valuation. Necessidade de caixa calculada sem aportes.",
]:
    put(C, f"B{rr}", "• " + t, color=GREY, wrap=True); C.merge_cells(f"B{rr}:D{rr}"); C.row_dimensions[rr].height = 28; rr += 1

for ws in wb.worksheets:
    ws.sheet_view.showGridLines = False
P.freeze_panes = "C5"
wb.save(OUT)
print("saved", OUT, "| mensal rows", mr, "| resumo rows", sr)
