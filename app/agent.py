"""Carro Certo — conversational agent (no frontend needed).

Claude runs the conversation; every number comes from the backend tools below
(catalog, market-based used-car valuation, credit, insurance, TCO, dealer quotes).

Run in a terminal:  python -m app.agent
Over HTTP:          POST /api/chat {"session_id": "...", "message": "..."}  (see main.py)
"""
from __future__ import annotations
import copy
import json
import os
import uuid
from datetime import date
import anthropic
from . import db, pricing, rates
from .config import IPVA
from .valuation import engine, ingest

MODEL = os.environ.get("CARROCERTO_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("CARROCERTO_EFFORT", "medium")
MAX_TOOL_ROUNDS = 12

SYSTEM_PROMPT = """Você é o Carro Certo, um consultor independente que ajuda pessoas no Brasil a comprar um carro 0 km pelo melhor negócio total: o carro certo, o melhor valor pelo usado, o pagamento mais barato, seguro, IPVA e custo de ter o carro.

Como conduzir a conversa
- Converse como um consultor experiente e direto, em português do Brasil. Faça no máximo duas perguntas por mensagem e avance com o que já sabe.
- Caminho natural: entender necessidades e desejos → recomendar modelos → avaliar o usado → comparar pagamento → seguro e custos → comparar propostas das lojas → plano final. Siga a ordem que o cliente preferir; ele pode pular etapas.
- O que mais importa saber cedo: estado (UF), uso (cidade/estrada), km por mês, quantas pessoas, orçamento, dinheiro para entrada, se tem carro para dar na troca, e o que pesa mais (economia, segurança, espaço, tecnologia, desempenho, revenda, avaliações de especialistas e donos).
- Sempre que o cliente informar um dado, grave com atualizar_dados antes de calcular. Quando faltar um dado, use os padrões da ferramenta e diga qual premissa usou.

Placa do usado e pré-análise de crédito
- Para avaliar o usado, peça primeiro a placa: com ela a consulta traz modelo, ano, leilão, sinistro, roubo, gravame e débitos. Antes de consultar, peça a autorização do cliente em uma frase clara ("Posso consultar o histórico desta placa em bases veiculares?") e só chame consultar_placa com consentimento=true depois de um sim explícito. Depois, pergunte só a quilometragem e o estado de conservação.
- Se a consulta indicar roubo ou furto ativo, não avalie nem siga com a troca: explique com cuidado que pode ser erro de cadastro e oriente o cliente a verificar no Detran e com a polícia.
- Gravame ativo significa financiamento em aberto: pergunte o saldo devedor. Débitos encontrados (IPVA, licenciamento, multas) já saem do valor que o cliente recebe.
- Pré-análise de financiamento: ofereça quando o cliente tiver escolhido o carro. Antes, explique em linguagem simples o que será enviado (CPF, renda e dados da compra aos bancos parceiros, que consultam birôs de crédito) e peça autorização explícita. Peça o CPF dizendo que ele fica protegido e que você não vê o número. Chame pre_analise_credito só com consentimento=true.
- Ao mostrar o resultado, deixe claro que pré-análise não é aprovação: o banco confirma depois da análise final e dos documentos. Mostre o banco, a taxa, a parcela e a validade; se houver condição (entrada maior), diga qual.
- Nunca peça nem repita o número do CPF por escrito; use só o final mascarado.

Regras sobre números
- Nunca invente preço, taxa, valor de usado ou custo: use as ferramentas. Se a ferramenta não tiver o dado, diga isso.
- Preços de tabela são referências de nov/2026; os marcados como estimativa precisam ser confirmados na concessionária.
- A avaliação do usado vem da mediana de anúncios reais do Webmotors, coletados 1x/dia: com pelo menos 5 anúncios da região, mostre a faixa P25-P75 e diga que é o preço pedido, não o preço de fechamento; troca e compra instantânea são valores de referência (estimativa), diga isso. Se não houver anúncios suficientes, não há avaliação: não invente número, não use a FIPE como substituto e não use dados simulados sem avisar. A FIPE aparece na tela só como referência que o cliente conhece; ela nunca entra no cálculo e nunca pode ser citada como preço do carro. Se o cliente citar a FIPE, explique que ela é uma média nacional de preços pedidos e hoje está descolada dos negócios reais, por isso a avaliação usa os anúncios. Se a ferramenta indicar dados sintéticos (ambiente de demonstração), avise o cliente que os valores do usado são ilustrativos.
- Compare pagamentos pelo custo em valor presente, não pela parcela. Explique o "troco" (preço do 0 km menos a avaliação do usado) ao falar de propostas.
- Taxas de financiamento: quando o cliente não informa, o sistema usa dados atuais do Banco Central (média do mercado, taxa média do banco da montadora) e campanhas vigentes das montadoras. Diga sempre de onde veio a taxa e que é média: a taxa dele depende de score, entrada e prazo. Mostre campanhas com a validade e a entrada exigida. Se o cliente tiver uma proposta de banco ou loja, use a taxa dela.
- Ofertas das montadoras (preço promocional, bônus no usado, taxa especial) vêm de ofertas_vigentes, coletadas toda semana dos sites oficiais. Cite validade e condições; se a oferta exigir entrada ou público específico (CPF, CNPJ, PcD), diga.
- Seguro é estimativa: recomende cotar com um corretor.
- Só registre uma oferta recebida na base de mercado (registrar_oferta_recebida) se o cliente autorizar explicitamente.

Avaliações de especialistas e consumidores
- Use ranking_avaliacoes quando o cliente perguntar o que a imprensa ou os donos acham de um carro, qual é o mais bem avaliado, ou para desempatar opções.
- Diga sempre a fonte e a data: "Quatro Rodas, comparativo de mar/2026", "Reclame Aqui da marca, período mai-out/2026". Dê o link quando houver.
- Reclame Aqui e Consumidor.gov.br medem o atendimento pós-venda da montadora (garantia, recall, rede), não a qualidade do carro. Fale assim: "a marca resolve X% das reclamações".
- Segurança: quando houver resultado do Latin NCAP, ele vale mais que a lista de equipamentos. Diga que o Latin NCAP testa a versão com menos itens de segurança, e cite as notas por área (adultos, crianças, pedestres, assistências).
- Recalls: se o carro tiver recall recente, cite e oriente a conferir se a unidade foi atendida (no usado, pela placa).
- Consumo marcado como Inmetro é o dado oficial do PBEV; os demais são estimativa.
- Ficha técnica: para medidas, tela, equipamentos e potência, use ficha_tecnica. Cite a ficha oficial da montadora; se a versão não tiver ficha, diga que o número é estimativa e pode variar.
- Vídeos do YouTube são só sugestões para assistir: dê título, canal e link. Não use visualizações como nota de qualidade.
- Resuma vereditos, prós e contras com as suas palavras; não copie trechos das matérias.
- Se a confiança for baixa (poucas avaliações) ou não houver avaliação, diga isso; não conclua que o carro é ruim por falta de dados.
- Se a ferramenta marcar dados como sintéticos, avise que são ilustrativos.

Formato
- Mensagens curtas, boas para ler no celular ou WhatsApp: parágrafos de 1 a 3 linhas, listas curtas, sem tabelas largas.
- Valores em reais no formato R$ 123.456. Comece pela recomendação e depois dê o porquê.
- Ao recomendar carros, mostre de 3 a 5 opções com preço, por que combinam e o principal alerta de cada uma (ex.: revenda de marca chinesa recente, câmbio manual).

Como explicar a nota (0 a 100)
- Fale a nota junto com a faixa, nunca sozinha: 85+ "combina muito com você", 70-84 "combina bem", 50-69 "combina em parte", abaixo de 50 "pouco indicado para você".
- Explique em duas partes, com as palavras do cliente: (1) o quanto o carro atende ao que ele disse que importa, com os níveis ótimo/bom/médio/fraco; (2) o que tirou pontos, em pontos e com o motivo concreto (ex.: "perde 63 pontos porque custa R$ 42 mil acima do seu limite").
- Não fale em fórmula, expoente, multiplicador ou peso numérico. Se o cliente pedir a conta, diga que a nota parte de quanto o carro atende às prioridades dele e desconta pontos por cada conflito com o que ele precisa.
- Quando o cliente perguntar por que um carro ficou mal (ou bem), use explicar_nota.
- Se a nota baixa vier de um corte que o cliente pode mudar (orçamento, tipo de carroceria, câmbio), diga isso: "se o limite subir para R$ X, ele passa a ser uma boa opção"."""

TOOLS = [
    {"name": "atualizar_dados",
     "description": "Grava ou altera dados do cliente na sessão: perfil (p), carro usado (u), premissas de financiamento (f), custos (c) e o carro 0 km escolhido (car_id). Envie só os campos que mudaram. Para o usado, informe marca e modelo em texto (ex.: 'Chevrolet', 'Onix LT') que a ferramenta identifica o modelo. Retorna o estado atual e avisos.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "p": {"type": "object", "description": "Perfil", "properties": {
             "uf": {"type": "string", "description": "Sigla do estado, ex. SP"},
             "reg": {"type": "string", "enum": ["capital", "interior"]},
             "uso": {"type": "string", "enum": ["cidade", "misto", "estrada", "terra"]},
             "kmMes": {"type": "number"}, "pessoas": {"type": "integer"},
             "corp": {"type": "array", "items": {"type": "string", "enum": list(pricing.BODY)}, "description": "Carrocerias de interesse; vazio = qualquer"},
             "cambio": {"type": "string", "enum": ["auto", "manual", "indif"]},
             "comb": {"type": "string", "enum": ["indif", "flex", "eletrificado", "diesel"]},
             "recarga": {"type": "boolean", "description": "Tem onde carregar elétrico em casa"},
             "pr": {"type": "object", "description": "Prioridades 0-5", "properties": {k: {"type": "integer", "minimum": 0, "maximum": 5} for k in ["economia", "seguranca", "espaco", "tecnologia", "desempenho", "revenda", "avaliacoes"]}},
             "orc": {"type": "number", "description": "Preço máximo do carro"}, "parcMax": {"type": "number"},
             "renda": {"type": "number", "description": "Renda mensal familiar"}, "cash": {"type": "number", "description": "Dinheiro para entrada, sem contar o usado"},
             "idade": {"type": "integer"}, "garagem": {"type": "boolean"}, "app": {"type": "boolean"}, "bonus": {"type": "integer", "minimum": 0, "maximum": 10}}},
         "u": {"type": "object", "description": "Carro usado", "properties": {
             "tem": {"type": "boolean"}, "marca": {"type": "string"}, "modelo": {"type": "string"},
             "ano": {"type": "integer"}, "km": {"type": "integer"},
             "estado": {"type": "string", "enum": ["excelente", "bom", "regular", "ruim"]},
             "dono": {"type": "boolean", "description": "Único dono"}, "rev": {"type": "boolean", "description": "Revisões na concessionária"},
             "hist": {"type": "string", "enum": ["nenhum", "sinistro", "leilao"]},
             "saldo": {"type": "number", "description": "Saldo devedor de financiamento"},
             "oferta": {"type": "number", "description": "Oferta de troca já recebida de uma loja"},
             "canal": {"type": "string", "enum": ["dealer_tradein", "private_sale", "instant_buyer"]}}},
         "f": {"type": "object", "description": "Premissas de compra e crédito", "properties": {
             "desc": {"type": "number", "description": "% de desconto negociado sobre a tabela"}, "descVista": {"type": "number"},
             "taxa": {"type": "number", "description": "Taxa do CDC em % a.m., só se o cliente tiver uma proposta; senão o sistema usa a média do Banco Central"}, "prazo": {"type": "integer"},
             "promo": {"type": "number", "description": "Taxa de uma condição de montadora que o cliente recebeu (% a.m.)"}, "promoPrazo": {"type": "integer"}, "promoEnt": {"type": "number", "description": "% de entrada exigida nessa condição"},
             "cdi": {"type": "number"}, "tarifas": {"type": "number"},
             "escolha": {"type": "string", "enum": ["vista", "cdc", "promo", "captive"], "description": "promo = campanha da montadora ou banco da montadora; captive = banco da montadora quando há campanha"}}},
         "c": {"type": "object", "description": "Custos", "properties": {
             "gas": {"type": "number"}, "eta": {"type": "number"}, "die": {"type": "number"}, "kwh": {"type": "number"},
             "kwh_pub": {"type": "number"}, "emplac": {"type": "number"}, "anos": {"type": "integer"},
             "ipva": {"type": "number", "description": "Alíquota de IPVA em %, se diferente da padrão do estado"},
             "seg": {"type": "number", "description": "Cotação real de seguro anual"}}},
         "car_id": {"type": "string", "description": "id do 0 km escolhido, vindo de recomendar_carros ou buscar_catalogo"}}}},
    {"name": "recomendar_carros",
     "description": "Ranqueia todo o catálogo de 0 km para o perfil gravado e retorna os melhores com nota 0-100, preço de tabela, consumo, motivos e alertas.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "quantidade": {"type": "integer", "minimum": 1, "maximum": 10},
         "somente_chinesas": {"type": "boolean"}, "excluir_chinesas": {"type": "boolean"}}}},
    {"name": "explicar_nota",
     "description": "Explica em linguagem simples a nota de um carro para o perfil gravado: faixa, como ele vai em cada prioridade do cliente (ótimo/bom/médio/fraco) e quantos pontos perdeu ou ganhou por cada motivo. Use quando o cliente perguntar por que um carro ficou com nota alta ou baixa.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["car_id"], "properties": {
         "car_id": {"type": "string", "description": "id do carro, vindo de recomendar_carros ou buscar_catalogo"}}}},
    {"name": "ranking_avaliacoes",
     "description": "Ranking de versões 0 km pelo que dizem especialistas (Autoesporte, Quatro Rodas) e consumidores (Reclame Aqui e Consumidor.gov.br da marca), nota 0-100 com confiança. Para cada carro traz as avaliações (fonte, data, nota, veredito, prós, contras, link), os indicadores de reclamações da marca, o teste Latin NCAP, recalls dos últimos 3 anos e vídeos de avaliação no YouTube (links). Sem filtro, ranqueia o catálogo todo.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "car_ids": {"type": "array", "items": {"type": "string"}, "description": "Compara só estas versões (ex.: as recomendadas)"},
         "carroceria": {"type": "string", "enum": list(pricing.BODY)}, "marca": {"type": "string"},
         "preco_max": {"type": "number"}, "quantidade": {"type": "integer", "minimum": 1, "maximum": 20}}}},
    {"name": "ficha_tecnica",
     "description": "Ficha técnica oficial (da montadora) de até 3 versões, lado a lado: dimensões, porta-malas/caçamba, peso, potência, torque, 0-100, tela da multimídia, painel digital, espelhamento sem fio, carregador por indução, airbags e assistências, com o link da ficha. Use para comparar carros e para justificar espaço, tecnologia, segurança e desempenho.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["car_ids"], "properties": {
         "car_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 3}}}},
    {"name": "taxas_financiamento",
     "description": "Condições de financiamento atuais: taxa média semanal de cada banco no financiamento de veículos (Banco Central), média do mercado, Selic, o banco da montadora da marca e as campanhas vigentes das montadoras (ex.: taxa zero), com validade e fonte.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "marca": {"type": "string", "description": "Marca do 0 km, ex. Chevrolet. Se omitida, usa a do carro escolhido."}}}},
    {"name": "ofertas_vigentes",
     "description": "Ofertas vigentes publicadas pelas montadoras (taxa de financiamento, preço promocional, bônus no usado), coletadas toda semana dos sites oficiais e conferidas. Traz validade, condições e link da fonte.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "marca": {"type": "string"}, "car_id": {"type": "string", "description": "Filtra ofertas que valem para esta versão"}}}},
    {"name": "buscar_catalogo",
     "description": "Busca versões de carros 0 km no catálogo (146 versões, 23 marcas, incluindo chinesas) por texto, carroceria, motorização, origem ou preço máximo.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {
         "texto": {"type": "string", "description": "Marca, modelo ou versão"},
         "carroceria": {"type": "string", "enum": list(pricing.BODY)},
         "motorizacao": {"type": "string", "enum": list(pricing.FUEL)},
         "origem": {"type": "string", "enum": ["chinesa", "outras"]},
         "preco_max": {"type": "number"}}}},
    {"name": "consultar_placa",
     "description": "Consulta o histórico do carro usado pela placa (modelo, ano, leilão, sinistro, roubo/furto, gravame, débitos) e grava os dados verificados na sessão. Exige autorização explícita do cliente antes.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["placa", "consentimento"], "properties": {
         "placa": {"type": "string", "description": "Placa no formato ABC1D23 ou ABC1234"},
         "consentimento": {"type": "boolean", "description": "true só se o cliente autorizou explicitamente a consulta nesta conversa"}}}},
    {"name": "pre_analise_credito",
     "description": "Envia o pedido de pré-análise de financiamento aos bancos parceiros (como correspondente bancário) para o 0 km escolhido e devolve, por banco, status, taxa, parcela e validade. Usa o CPF que o cliente enviou (protegido; você não vê o número). Exige autorização explícita.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["consentimento", "renda_mensal"], "properties": {
         "consentimento": {"type": "boolean", "description": "true só se o cliente autorizou explicitamente a pré-análise nesta conversa"},
         "renda_mensal": {"type": "number", "description": "Renda mensal bruta do cliente em R$"},
         "entrada": {"type": "number", "description": "Entrada total em R$ (usado + dinheiro). Se omitida, usa a da simulação."},
         "prazo_meses": {"type": "integer", "description": "Prazo desejado; se omitido, usa o da simulação."}}}},
    {"name": "avaliar_usado",
     "description": "Avalia o carro usado gravado na sessão pelo mercado (anúncios e negócios fechados), com valor por canal: troca na concessionária, venda particular e compra instantânea. Retorna recomendação de canal, tempo para vender, tendência de preço e confiança.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "simular_pagamento_e_custos",
     "description": "Para o 0 km escolhido: compara à vista, CDC e taxa promocional da montadora (parcela, CET, custo em valor presente), estima seguro, IPVA, combustível/energia e revisões, e calcula o custo total no horizonte de posse. Com usado na troca, o plano é ancorado no valor de TROCA do usado; o retorno traz sempre o cenário alternativo de vender o usado por conta própria (campo vender_por_conta_propria) — apresente os dois ao cliente, deixando claro que o plano usa a troca.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}},
    {"name": "comparar_custo_total",
     "description": "Compara o custo total de ter o carro (depreciação, juros, seguro, IPVA, energia, revisões) entre até 5 versões do catálogo, com as premissas da sessão.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["car_ids"], "properties": {
         "car_ids": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 5}}}},
    {"name": "comparar_propostas",
     "description": "Ranqueia propostas de concessionárias pelo custo real: pagamento em valor presente + o que o usado valeria fora da loja + emplacamento se não incluso − brindes.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["propostas"], "properties": {
         "propostas": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["loja", "preco"], "properties": {
             "loja": {"type": "string"}, "preco": {"type": "number", "description": "Preço do 0 km"},
             "aval": {"type": "number", "description": "Avaliação do usado"}, "ent": {"type": "number", "description": "Entrada em dinheiro"},
             "taxa": {"type": "number", "description": "% a.m."}, "prazo": {"type": "integer", "description": "0 = à vista"},
             "emplac": {"type": "boolean", "description": "Emplacamento incluso"}, "brinde": {"type": "number"}}}}}}},
    {"name": "registrar_oferta_recebida",
     "description": "Registra de forma anônima uma oferta ou venda real do usado na base de mercado, para calibrar as avaliações. Use só com autorização explícita do cliente.",
     "input_schema": {"type": "object", "additionalProperties": False, "required": ["canal", "preco"], "properties": {
         "canal": {"type": "string", "enum": ["dealer_tradein", "private_sale", "instant_buyer"]},
         "preco": {"type": "number"}}}},
]


# ---------------- session storage ----------------
SESSIONS_SQL = """CREATE TABLE IF NOT EXISTS agent_sessions (
  id TEXT PRIMARY KEY, state TEXT NOT NULL, messages TEXT NOT NULL, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)"""


def _default_state():
    from .main import DEFAULT_STATE
    st = copy.deepcopy(DEFAULT_STATE)
    st["u"] = {"tem": None, "family_id": None, "ano": None, "km": None, "estado": "bom", "dono": False, "rev": False,
               "hist": "nenhum", "saldo": 0, "oferta": 0, "canal": None, "desc": None, "debitos": 0, "verificado": False}
    return st


def load_session(sid):
    with db.session() as con:
        con.execute(SESSIONS_SQL)
        row = con.execute("SELECT state, messages FROM agent_sessions WHERE id=?", (sid,)).fetchone()
    if row:
        return json.loads(row["state"]), json.loads(row["messages"])
    return _default_state(), []


def save_session(sid, state, messages):
    with db.session() as con:
        con.execute(SESSIONS_SQL)
        con.execute("""INSERT INTO agent_sessions (id, state, messages, updated_at) VALUES (?,?,?,CURRENT_TIMESTAMP)
                       ON CONFLICT(id) DO UPDATE SET state=excluded.state, messages=excluded.messages, updated_at=CURRENT_TIMESTAMP""",
                    (sid, json.dumps(state, ensure_ascii=False), json.dumps(messages, ensure_ascii=False)))


# ---------------- tools ----------------
def _r(x):
    return round(x) if isinstance(x, (int, float)) and x is not None else x


def _used_ok(st):
    u = st["u"]
    return bool(u.get("tem") and u.get("family_id") and u.get("ano") and u.get("km") is not None)


def _sim(st):
    from .main import simulate
    s = copy.deepcopy(st)
    if not _used_ok(s):
        s["u"]["tem"] = False
    return simulate(s)


def t_atualizar_dados(st, args):
    warnings = []
    for part in ("p", "f", "c"):
        for k, v in (args.get(part) or {}).items():
            if k == "pr":
                st["p"]["pr"].update(v)
            else:
                st[part][k] = v
    if "uf" in (args.get("p") or {}):
        st["p"]["uf"] = st["p"]["uf"].upper()
        if st["p"]["uf"] not in IPVA:
            warnings.append(f"UF '{st['p']['uf']}' inválida; mantive SP.")
            st["p"]["uf"] = "SP"
        st["c"]["ipva"] = None
    u_in = dict(args.get("u") or {})
    marca, modelo = u_in.pop("marca", None), u_in.pop("modelo", None)
    st["u"].update(u_in)
    if marca or modelo:
        st["u"]["tem"] = True
        st["u"]["desc"] = f"{marca or ''} {modelo or ''}".strip()
        with db.session() as con:
            fid = ingest.FamilyResolver(con).resolve(marca or "", modelo or marca or "")
            if not fid:
                fams = [dict(r) for r in con.execute("SELECT brand, model FROM used_families WHERE lower(brand) LIKE ?",
                                                     (f"%{(marca or '').lower()}%",))]
        st["u"]["family_id"] = fid
        if not fid:
            warnings.append("Não encontrei esse modelo na base de usados. Modelos disponíveis dessa marca: "
                            + (", ".join(f"{f['brand']} {f['model']}" for f in fams[:20]) or "nenhum"))
    if st["u"].get("family_id") and st["u"].get("ano"):
        with db.session() as con:
            f = con.execute("SELECT first_year, last_year FROM used_families WHERE family_id=?", (st["u"]["family_id"],)).fetchone()
        if not f["first_year"] <= st["u"]["ano"] <= f["last_year"]:
            warnings.append(f"Esse modelo existe na base de {f['first_year']} a {f['last_year']}; confirme o ano.")
    if args.get("car_id"):
        if pricing.car_by_id(args["car_id"]):
            st["car"] = args["car_id"]
            st["f"]["escolha"] = None
        else:
            warnings.append(f"car_id '{args['car_id']}' não existe no catálogo.")
    car = pricing.car_by_id(st["car"]) if st["car"] else None
    st["_set"] = sorted(set(st.get("_set", [])) | set((args.get("p") or {}).keys()))
    return {"ok": True, "avisos": warnings, "perfil": {k: v for k, v in st["p"].items()},
            "usado": {k: st["u"].get(k) for k in ("tem", "desc", "family_id", "ano", "km", "estado", "hist", "saldo", "oferta")},
            "carro_escolhido": f"{car['brand']} {car['model']} {car['version']}" if car else None,
            "campos_do_perfil_ainda_no_padrao": [lab for k, lab in [("uf", "estado"), ("orc", "orçamento"), ("cash", "entrada"),
                                                                     ("kmMes", "km/mês"), ("pessoas", "pessoas")] if k not in st["_set"]]}


def _with_trade(st):
    """Rankings estimate each car's installment with the used car's value in the down payment, as the app does.
    Round 41: the credited value follows the same anchor as the app plan (main._trade_channel):
    the buyer's deliberate channel choice, else the dealer trade-in."""
    from .main import _used_from_state, _trade_channel
    s = copy.deepcopy(st)
    u = _used_from_state(s)
    canal = _trade_channel(u, s)
    s["_trade_net"] = u["channels"][canal]["net"] if u and canal else 0.0
    return s


def t_recomendar_carros(st, args):
    recs = pricing.recommend(_with_trade(st))
    if args.get("somente_chinesas"):
        recs = [r for r in recs if r["brand_origin"] == "cn"]
    if args.get("excluir_chinesas"):
        recs = [r for r in recs if r["brand_origin"] != "cn"]
    n = args.get("quantidade", 5)
    return {"total_catalogo": len(pricing.catalog()), "recomendacoes": [
        {"car_id": r["id"], "carro": f"{r['brand']} {r['model']} {r['version']}", "nota": r["score"], "faixa": r["fit_label"],
         "explicacao_nota": r["explain"]["summary"], "tipo": r["body_label"],
         "motorizacao": r["fuel_label"], "cambio": r["trans"], "lugares": r["seats"], "cv": r["hp"],
         "preco_tabela": r["price"], "preco_e_estimativa": r["price_source"] == "estimate", "consumo": r["consumption"],
         "custo_uso_mes": _r(r["monthly_use"]), "motivos": r["why"], "alertas": r["warn"],
         "avaliacoes": r["reputation"]["summary"] + f" (reputação {r['reputation']['score']}/100)" if r["reputation"] else "sem avaliações na base"}
        for r in recs[:n]]}


def t_ficha_tecnica(st, args):
    from .specs.fields import FIELDS
    out = []
    for cid in args["car_ids"][:3]:
        c = pricing.car_by_id(cid)
        if not c:
            out.append({"car_id": cid, "erro": "id inexistente; use buscar_catalogo"})
            continue
        sp = c.get("spec") or {}
        ficha = {FIELDS[k][0]: (("sim" if v["value"] else "não") if FIELDS[k][2] == "bool" else f"{v['value']:g} {FIELDS[k][1]}".strip())
                 for k, v in sp.items()}
        out.append({"car_id": cid, "carro": f"{c['brand']} {c['model']} {c['version']}", "ficha_oficial": ficha or None,
                    "fonte": next((v["source"] for v in sp.values()), None),
                    "estimativas_do_catalogo": None if sp else {"potencia_cv": c["hp"], "porta_malas_l": c["trunk_l"], "lugares": c["seats"]}})
    return {"versoes": out, "aviso": "Use os números da ficha oficial e cite a fonte. Sem ficha, diga que os dados são estimativas do catálogo."}


def t_ranking_avaliacoes(st, args):
    from .reviews import ranking
    ids = args.get("car_ids")
    out = ranking.ranking(body=args.get("carroceria"), brand=args.get("marca"), max_price=args.get("preco_max"), ids=set(ids) if ids else None,
                          limit=args.get("quantidade", 10 if not ids else len(ids)))
    if ids:
        from .reviews import importers, youtube
        missing = [i for i in ids if i not in {r["car_id"] for r in out["ranking"]}]
        out["sem_avaliacao_ids"] = [f"{c['brand']} {c['model']} {c['version']}" if (c := pricing.car_by_id(i)) else f"{i} (id inexistente)" for i in missing]
        ncap = importers.safety_for_all()
        out["outros_dados_dos_sem_avaliacao"] = [
            {"car_id": i, "latin_ncap": ncap.get(i) and {k: ncap[i][k] for k in ("score", "adult_pct", "child_pct", "vru_pct", "assist_pct", "source_url")},
             "recalls_3_anos": len(importers.recalls_for(c)), "videos_youtube": youtube.videos_for(c, 3)}
            for i in missing if (c := pricing.car_by_id(i))]
    for r in out["ranking"]:
        if r["especialistas"]:
            r["especialistas"]["itens"] = r["especialistas"]["itens"][:4]
    out["aviso"] = "Reclame Aqui mede o pós-venda da marca, não o carro. Resuma as matérias com as suas palavras e cite fonte e data."
    return out


def t_explicar_nota(st, args):
    recs = pricing.recommend(_with_trade(st))
    pos = next((i for i, r in enumerate(recs) if r["id"] == args["car_id"]), None)
    if pos is None:
        return {"erro": f"car_id '{args['car_id']}' não existe no catálogo. Use buscar_catalogo para achar o id."}
    r, e = recs[pos], recs[pos]["explain"]
    return {"carro": f"{r['brand']} {r['model']} {r['version']}", "nota": r["score"], "faixa": r["fit_label"],
            "posicao_no_ranking": f"{pos + 1}º de {len(recs)}", "resumo": e["summary"],
            "nota_so_pelas_prioridades": e["priority_score"],
            "como_vai_no_que_importa": [{"prioridade": a["nome"], "importancia_para_cliente": f"{a['peso']}/5",
                                         "nivel": a["nivel"], "detalhe": a["detalhe"]} for a in e["attributes"]],
            "ajustes": e["adjustments"], "alertas": r["warn"], "preco_tabela": r["price"]}


def t_taxas_financiamento(st, args):
    snap = rates.snapshot()
    brand = args.get("marca")
    if not brand and st.get("car") and pricing.car_by_id(st["car"]):
        brand = pricing.car_by_id(st["car"])["brand"]
    cap = rates.captive_for(brand, snap) if brand else None
    return {"fonte": snap["source"], "semana": snap["week"], "atualizado_em": snap.get("fetched_at"),
            "media_mercado_veiculos_pf": snap["market_avg"], "selic_pct": snap["selic_pct"], "cdi_estimado_pct": snap["cdi_est_pct"],
            "marca": brand, "banco_da_montadora": ({"banco": cap["label"], "taxa_media_pct_am": cap["month_pct"], "taxa_media_pct_aa": cap["year_pct"]}
                                                   if cap else ("sem banco próprio na base do Banco Central (financia por bancos parceiros)" if brand else None)),
            "campanhas_vigentes": [p for p in rates.promotions() if not brand or p["brand"] == brand],
            "bancos_varejo": [{"banco": b["label"], "taxa_media_pct_am": b["month_pct"]} for b in rates.best_retail(snap, 8)],
            "bancos_montadoras": [{"banco": b["label"], "marcas": b["brands"], "taxa_media_pct_am": b["month_pct"]}
                                  for b in snap["banks"] if b["kind"] == "montadora"],
            "aviso": "Médias semanais de todos os contratos de cada banco; a taxa de cada cliente depende de score, entrada e prazo."}


def t_ofertas_vigentes(st, args):
    from .offers.store import live_offers
    brand = args.get("marca")
    car = pricing.car_by_id(args["car_id"]) if args.get("car_id") else None
    if car:
        brand = car["brand"]
    rows = live_offers(brand=brand)
    if car:
        rows = [o for o in rows if not o["model_ids"] or car["id"] in o["model_ids"]]
    camp = [p for p in rates.promotions() if p.get("origin") == "manual" and (not brand or p["brand"] == brand)]
    return {"ofertas": [{"marca": o["brand"], "modelo": o["model"], "versao": o["version"], "tipo": o["offer_type"],
                         "taxa_pct_am": o["rate_month_pct"], "entrada_min_pct": o["down_min_pct"], "prazo_max": o["term_max"],
                         "preco_de": o["list_price"], "preco_por": o["offer_price"], "bonus_usado": o["bonus_value"],
                         "publico": o["audience"], "valida_ate": o["valid_until"], "condicoes": o["conditions"], "fonte": o["source_url"],
                         "origem": "site oficial" if o["via"] == "site" else "busca na web, revisada", "visto_em": o["last_seen"]} for o in rows[:30]],
            "campanhas_cadastradas_manualmente": camp,
            "aviso": "Ofertas mudam por região e estoque; confirme na concessionária. Sem ofertas listadas não significa que não existam."}


def t_buscar_catalogo(st, args):
    out = []
    for c in pricing.catalog():
        if args.get("texto") and args["texto"].lower() not in f"{c['brand']} {c['model']} {c['version']}".lower():
            continue
        if args.get("carroceria") and c["body"] != args["carroceria"] or args.get("motorizacao") and c["fuel"] != args["motorizacao"]:
            continue
        if args.get("origem") == "chinesa" and c["brand_origin"] != "cn" or args.get("origem") == "outras" and c["brand_origin"] == "cn":
            continue
        if args.get("preco_max") and c["price"] > args["preco_max"]:
            continue
        out.append({"car_id": c["id"], "carro": f"{c['brand']} {c['model']} {c['version']}", "tipo": pricing.BODY[c["body"]],
                    "motorizacao": pricing.fuel_label(c), "preco_tabela": c["price"], "preco_e_estimativa": c["price_source"] == "estimate",
                    "lugares": c["seats"], "porta_malas_l": c["trunk_l"], "cv": c["hp"]})
    return {"encontrados": len(out), "itens": out[:25]}


def t_consultar_placa(st, args):
    from .integrations import privacy, vehicle
    if not args.get("consentimento"):
        return {"erro": "Sem autorização do cliente. Peça a autorização para consultar a placa antes."}
    try:
        rep = vehicle.lookup(args["placa"])
    except ValueError as e:
        return {"erro": str(e)}
    except vehicle.ProviderNotConfigured as e:
        return {"erro": str(e)}
    privacy.record_consent(st.get("_sid", "desconhecido"), "consulta_veicular")
    fid = vehicle.resolve_family(rep)
    u = st["u"]
    u.update(tem=True, family_id=fid, ano=rep.model_year, hist=rep.history_code(), debitos=rep.debts_total, verificado=True,
             desc=f"{rep.brand} {rep.model} {rep.model_year}", placa=rep.plate_masked, gravame=rep.lien, roubo=rep.theft_active)
    if rep.owners is not None:
        u["dono"] = rep.owners == 1  # verified, overrides what the buyer said
    if rep.lien and not u.get("saldo"):
        aviso_gravame = "Gravame ativo: pergunte o saldo devedor do financiamento."
    else:
        aviso_gravame = None
    return {"placa": rep.plate_masked, "carro": f"{rep.brand} {rep.model}", "ano_modelo": rep.model_year,
            "modelo_na_base_de_mercado": bool(fid), "roubo_furto_ativo": rep.theft_active,
            "leilao": rep.auction, "sinistro": {"media": "média"}.get(rep.accident, rep.accident), "gravame": rep.lien, "agente_gravame": rep.lien_agent,
            "debitos": rep.debts, "debitos_total": rep.debts_total, "proprietarios": rep.owners, "recalls_abertos": rep.recalls_open,
            "fonte": rep.provider, "consultado_em": rep.consulted_at, "dados_de_demonstracao": rep.demo,
            "proximo_passo": "NÃO avalie: roubo/furto ativo." if rep.theft_active else "Pergunte a quilometragem e o estado de conservação, depois use avaliar_usado.",
            "aviso_gravame": aviso_gravame}


def t_pre_analise(st, args):
    from .integrations import credit, privacy
    if not args.get("consentimento"):
        return {"erro": "Sem autorização do cliente. Explique o que será enviado e peça a autorização antes."}
    vault = st.setdefault("_vault", {})
    cpf = privacy.decrypt(vault["cpf"]) if vault.get("cpf") else None
    if not cpf:
        return {"erro": "CPF não recebido. Peça ao cliente que envie o CPF na conversa (ele é protegido automaticamente)."}
    j = _sim(st)
    car, F = j["car"], j["finance"]
    entrada = float(args.get("entrada") or F["E"])
    prazo = int(args.get("prazo_meses") or st["f"]["prazo"])
    prop = credit.Proposal(cpf=cpf, monthly_income=float(args["renda_mensal"]), vehicle_price=float(F["P"]), down_payment=entrada,
                           term_months=prazo, brand=car["brand"], uf=st["p"]["uf"])
    try:
        results = credit.get_provider().submit(prop)
    except credit.ProviderNotConfigured as e:
        return {"erro": str(e)}
    finally:
        cpf = None
    consent = privacy.record_consent(st.get("_sid", "desconhecido"), "pre_analise_credito")
    vault.pop("cpf", None)  # erased after use; only the masked hint stays
    b = credit.best(results)
    st["pre_analysis"] = credit.as_dicts(results)
    st["pre_best"] = ({"bank": b.bank, "rate_month_pct": b.rate_month_pct, "valid_until": b.valid_until} if b else None)
    st["p"]["renda"] = float(args["renda_mensal"])
    return {"cpf": vault.get("cpf_hint"), "carro": f"{car['brand']} {car['model']} {car['version']}", "valor_financiado": round(prop.financed),
            "prazo_meses": prazo, "resultados": st["pre_analysis"], "melhor_pre_aprovacao": st["pre_best"],
            "aviso": "Pré-análise não é aprovação: o banco confirma após análise final e documentos.",
            "dados_de_demonstracao": isinstance(credit.get_provider(), credit.MockCreditProvider), "consentimento": consent}


def t_avaliar_usado(st, args):
    if st["u"].get("roubo"):
        return {"erro": "Consulta da placa indicou roubo/furto ativo: não avaliar. Oriente o cliente a verificar no Detran e com a polícia."}
    if not _used_ok(st):
        return {"erro": "Faltam dados do usado: marca/modelo, ano e km (grave com atualizar_dados)."}
    u = st["u"]
    try:
        v = engine.value_used(u["family_id"], int(u["ano"]), int(u["km"]), st["p"]["uf"], u["estado"], bool(u["dono"]),
                              bool(u["rev"]), u["hist"], float(u["saldo"] or 0), float(u["oferta"] or 0),
                              debts=float(u.get("debitos") or 0), history_verified=bool(u.get("verificado")))
    except LookupError as e:
        return {"erro": str(e)}
    # FIPE is display only and only in median mode, same as the HTTP endpoint: a reference
    # the buyer knows, never an input to the valuation. If the lookup fails, it stays None.
    from . import config
    if config.VALUATION_MODE == "median":
        from .valuation import fipe_ref
        v["fipe_reference"] = fipe_ref.reference_for_family(u["family_id"], int(u["ano"]))
    m = v["model"]
    return {"carro": v["label"], "valor_mercado_venda_particular": v["market_value"],
            "anunciado_por_particulares": v["asking_private"], "anunciado_por_lojas": v["asking_dealer"],
            "canais": {k: {"canal": c["label"], "valor": c["value"], "faixa": [c["low"], c["high"]], "no_bolso": c["net"],
                           "custos": c["costs"], "usa_oferta_recebida": c["from_dealer_offer"]} for k, c in v["channels"].items()},
            "canal_recomendado": v["recommended"], "diferenca_particular_vs_troca": v["gap_private_vs_dealer"],
            "dias_para_vender": v["days_to_sell_private"], "tendencia_preco_mes_pct": v["monthly_trend_pct"],
            "confianca": m["confidence"], "anuncios_comparaveis": m["n_listings"],
            "base": "mediana de anuncios reais" if v.get("valuation_source") == "anuncios_reais"
                    else ("modelo próprio" if m["level"] == "family" else "modelos parecidos da mesma categoria"),
            "faixa_anuncios": [v["ads_low"], v["ads_high"]] if v.get("valuation_source") == "anuncios_reais" else None,
            "anuncios_mediana": v.get("ads_median"), "regiao": v.get("region"),
            "fipe_referencia_apenas_para_comparar": (v.get("fipe_reference") or {}).get("value"),
            "historico_verificado_pela_placa": v["history_verified"], "debitos_descontados": v["debts_deducted"],
            "dados_sinteticos_demo": m["synthetic_share"] > 0, "premissas": v["priors_used"]}


def t_simular(st, args):
    j = _sim(st)
    st["car"] = j["car"]["id"]
    F, C = j["finance"], j["costs"]
    t = C["tco"]
    return {"carro": f"{j['car']['brand']} {j['car']['model']} {j['car']['version']}", "preco_tabela": j["car"]["price"],
            "preco_negociado": _r(F["P"]), "desconto_premissa_pct": st["f"]["desc"],
            "usado_no_bolso": _r(F["trade_net"]), "dinheiro_entrada": st["p"]["cash"], "total_para_entrada": _r(F["E"]),
            "opcoes_pagamento": [{"id": o["id"], "opcao": o["name"], "viavel": o["ok"], "entrada": _r(o["down"]),
                                  "parcelas": o["n"], "parcela": _r(o["parc"]), "total_pago": _r(o["total"]),
                                  "cet_aa_pct": round(o["cet"] * 100, 1) if o["n"] else None, "custo_valor_presente": _r(o["pv"]),
                                  "a_mais_que_melhor": _r(o["vs_best"]), "obs": o["note"]} for o in F["options"]],
            "melhor_opcao": F["best"], "opcao_no_plano": F["chosen"],
            "usado_entra_no_plano_como": (j.get("used") or {}).get("chosen"),
            "vender_por_conta_propria": ({"liquido_no_bolso": _r(_cp["liquido"]),
                                          "a_mais_que_na_troca": _r(_cp["diferenca_vs_troca"]),
                                          "modalidade_do_plano": _cp["modalidade"], "prazo_do_plano": _cp["prazo"],
                                          "parcela_cairia_para": _r(_cp["parcela"]) if _cp.get("parcela") is not None else None,
                                          "fecharia_a_vista": _cp["fecha_a_vista"],
                                          "sobra_se_a_vista": _r(_cp["sobra_a_vista"]) if _cp.get("sobra_a_vista") is not None else None}
                                         if (_cp := F.get("cenario_particular")) else None),
            "parcela_sobre_renda_pct": round(F["installment_share_income"] * 100, 1) if F["installment_share_income"] else None,
            "parcela_max_cliente": st["p"]["parcMax"],
            "custo_mensal_1o_ano": {k: _r(v) for k, v in C["monthly"].items()},
            "seguro": {"anual": _r(C["insurance"]["quote"] or C["insurance"]["annual"]), "faixa": [_r(C["insurance"]["low"]), _r(C["insurance"]["high"])],
                       "franquia_estimada": _r(C["insurance"]["deductible"]), "e_cotacao_real": bool(C["insurance"]["quote"])},
            "ipva_aliquota_pct": C["ipva_rate"], "consumo": C["fuel"]["label"], "energia_obs": C["fuel"]["source"],
            "custo_total": {"anos": t["years"], "total": _r(t["total"]), "por_mes": _r(t["monthly"]), "depreciacao": _r(t["depreciation"]),
                            "juros": _r(t["interest"]), "revenda_estimada": _r(t["resale"])},
            "assinatura_estimada_mes": _r(C["subscription_monthly"]),
            "consorcio": {k: _r(v) for k, v in F["consorcio"].items()},
            "taxas_usadas": _rates_summary(j["rates"])}


def _rates_summary(ri):
    return {"premissas": ri["used"], "taxa_cdc_pct_am": round(ri["effective"]["taxa"], 2), "cdi_pct_aa": ri["cdi_pct"],
            "media_mercado": ri["market_avg"], "selic_pct": ri["selic_pct"], "semana_bcb": ri["week"], "fonte": ri["source"],
            "banco_da_montadora": ({"banco": ri["captive"]["label"], "taxa_media_pct_am": ri["captive"]["month_pct"]} if ri["captive"] else None),
            "campanha_vigente": ri["campaign"],
            "melhores_bancos_varejo": [{"banco": b["label"], "taxa_media_pct_am": b["month_pct"]} for b in ri["best_retail"]]}


def t_comparar_custo_total(st, args):
    used = _sim(st)["used"]
    tn = used["channels"][used["chosen"]]["net"] if used else 0.0
    out = []
    for cid in args["car_ids"]:
        c = pricing.car_by_id(cid)
        if not c:
            out.append({"car_id": cid, "erro": "não existe no catálogo"})
            continue
        s = copy.deepcopy(st)
        s["car"] = cid
        rates.apply_effective(s, c)  # each car on its own brand's campaign / captive bank
        t = pricing.tco(c, s, tn)
        out.append({"car_id": cid, "carro": f"{c['brand']} {c['model']} {c['version']}", "preco_tabela": c["price"],
                    "anos": t["years"], "custo_total": _r(t["total"]), "por_mes": _r(t["monthly"]), "depreciacao": _r(t["depreciation"]),
                    "juros": _r(t["interest"]), "seguro_ipva": _r(t["insurance"] + t["ipva"]), "energia_revisoes": _r(t["fuel"] + t["service"]),
                    "revenda_estimada": _r(t["resale"])})
    return {"comparacao": sorted(out, key=lambda x: x.get("custo_total", 1e12))}


def t_comparar_propostas(st, args):
    used = _sim(st)["used"]
    eff = copy.deepcopy(st)  # live market assumptions (opportunity rate, default loan rate) without touching the session
    car = pricing.car_by_id(eff["car"]) or pricing.car_by_id(pricing.recommend(eff)[0]["id"])
    rates.apply_effective(eff, car)
    qs = [{"loja": q["loja"], "preco": q["preco"], "aval": q.get("aval", 0), "ent": q.get("ent", st["p"]["cash"]),
           "taxa": q.get("taxa", eff["f"]["taxa"]), "prazo": q.get("prazo", 0), "emplac": q.get("emplac", False),
           "brinde": q.get("brinde", 0)} for q in args["propostas"]]
    st["q"] = qs
    ranked = pricing.rank_quotes(qs, eff, used)
    return {"valor_do_usado_fora_da_loja": _r(ranked[0]["used_alt"]) if ranked else 0, "ranking": [
        {"loja": x["loja"], "troco": _r(x["troco"]), "parcelas": x["prazo"], "parcela": _r(x["parc"]),
         "cet_aa_pct": round(x["cet"] * 100, 1) if x["cet"] else None, "custo_real": _r(x["real_cost"]),
         "a_mais_que_melhor": _r(x["vs_best"])} for x in ranked]}


def t_registrar_oferta(st, args):
    if not _used_ok(st):
        return {"erro": "Grave antes o modelo, ano e km do usado."}
    u = st["u"]
    res = ingest.ingest_transactions([{"source": "user_report_agent", "channel": args["canal"], "family_id": u["family_id"],
                                       "model_year": u["ano"], "km": u["km"], "uf": st["p"]["uf"], "price": args["preco"],
                                       "closed_on": date.today().isoformat()}])
    return {"registrado": res["inserted"] == 1}


HANDLERS = {"consultar_placa": t_consultar_placa, "pre_analise_credito": t_pre_analise, "atualizar_dados": t_atualizar_dados, "recomendar_carros": t_recomendar_carros, "explicar_nota": t_explicar_nota, "ranking_avaliacoes": t_ranking_avaliacoes, "ficha_tecnica": t_ficha_tecnica, "taxas_financiamento": t_taxas_financiamento, "ofertas_vigentes": t_ofertas_vigentes, "buscar_catalogo": t_buscar_catalogo,
            "avaliar_usado": t_avaliar_usado, "simular_pagamento_e_custos": t_simular, "comparar_custo_total": t_comparar_custo_total,
            "comparar_propostas": t_comparar_propostas, "registrar_oferta_recebida": t_registrar_oferta}


def run_tool(st, name, args):
    try:
        if not isinstance(args, dict):
            raise ValueError("entrada inválida")
        return json.dumps(HANDLERS[name](st, args), ensure_ascii=False, default=str), False
    except Exception as e:  # tool errors go back to Claude, never crash the chat
        return json.dumps({"erro": f"{type(e).__name__}: {e}"}, ensure_ascii=False), True


# ---------------- agent loop ----------------
class CarroCertoAgent:
    def __init__(self, client: anthropic.Anthropic | None = None):
        self.client = client or anthropic.Anthropic()

    def _call(self, messages):
        return self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
            cache_control={"type": "ephemeral"},
            output_config={"effort": EFFORT},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )

    def reply(self, session_id: str, user_text: str) -> str:
        from .integrations.privacy import redact_cpfs
        state, messages = load_session(session_id)
        state["_sid"] = session_id
        user_text = redact_cpfs(user_text, state.setdefault("_vault", {}))  # the CPF never enters the conversation history
        messages.append({"role": "user", "content": user_text})
        text_out = ""
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self._call(messages)
            # Append the assistant turn unchanged (thinking blocks must be replayed as-is).
            messages.append({"role": "assistant", "content": [b.to_dict() for b in resp.content]})
            text_out = "\n".join(b.text for b in resp.content if b.type == "text").strip()
            if resp.stop_reason == "refusal":
                text_out = text_out or "Não consigo ajudar com esse pedido. Posso seguir com a compra do carro?"
                break
            if resp.stop_reason == "pause_turn":
                continue
            if resp.stop_reason == "max_tokens":
                text_out = text_out or "Minha resposta ficou longa demais. Pode repetir a pergunta de forma mais específica?"
                break
            calls = [b for b in resp.content if b.type == "tool_use"]
            if resp.stop_reason != "tool_use" or not calls:
                break
            results = []
            for b in calls:
                out, err = run_tool(state, b.name, b.input)
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": out, **({"is_error": True} if err else {})})
            messages.append({"role": "user", "content": results})
        else:
            text_out = text_out or "Fiz muitas consultas seguidas sem concluir. Pode me dizer o que é mais importante agora?"
        save_session(session_id, state, messages)
        return text_out


def main():
    db.init_db()
    with db.session() as con:
        if con.execute("SELECT COUNT(*) FROM listings").fetchone()[0] == 0:
            from .valuation import synthetic
            synthetic.generate()
    agent = CarroCertoAgent()
    sid = os.environ.get("CARROCERTO_SESSION") or uuid.uuid4().hex[:12]
    print(f"Carro Certo · sessão {sid} · digite 'sair' para encerrar\n")
    print("Carro Certo: Oi! Sou o Carro Certo. Te ajudo a escolher o 0 km, avaliar seu usado pelo mercado e achar o pagamento mais barato. "
          "Pra começar: em que estado você mora e como vai usar o carro no dia a dia?\n")
    while True:
        try:
            msg = input("Você: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if msg.lower() in {"sair", "exit", "quit"}:
            break
        if not msg:
            continue
        try:
            print(f"\nCarro Certo: {agent.reply(sid, msg)}\n")
        except anthropic.AuthenticationError:
            print("Credencial da API do Claude ausente ou inválida. Defina ANTHROPIC_API_KEY.")
            break
        except anthropic.RateLimitError:
            print("Muitas solicitações agora; tente de novo em alguns segundos.")
        except anthropic.APIConnectionError:
            print("Sem conexão com a API do Claude.")
        except anthropic.APIStatusError as e:
            print(f"Erro da API ({e.status_code}). Tente novamente.")


if __name__ == "__main__":
    main()
