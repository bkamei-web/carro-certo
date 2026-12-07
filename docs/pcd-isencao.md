# Isenção PcD na compra de 0 km — regras implementadas

Pesquisa em fontes oficiais, acesso em 2026-12-06. O app não modela IPI/ICMS
separadamente (o catálogo só tem o preço de tabela), então a isenção é uma
**estimativa** calculada sobre o preço de tabela, com os tetos — que são regras
duras — aplicados exatamente. Nada aqui é consultoria jurídica: o comprador
confirma os valores com a concessionária.

## Regras em vigor (dezembro de 2026)

### IPI — Lei 8.989/1995 (alterada pela Lei 14.287/2021)

- Veículo novo, nacional, de passageiros, preço de venda ao consumidor
  **até R$ 200.000,00** (com tributos).
- Beneficiários: pessoa com deficiência física, visual, auditiva ou mental
  severa ou profunda, e pessoa com transtorno do espectro autista, diretamente
  ou por representante legal.
- Pedido à Receita Federal pelo Sisen, **antes** da compra; a autorização
  vale 270 dias.
- O veículo não pode ser vendido antes de **3 anos** (2 anos para taxista):
  vender antes obriga a pagar o imposto isento, salvo exceções legais.
- **A isenção de IPI produz efeitos só até 31/12/2026.** A partir de 2027
  valem as regras da reforma tributária (LC 214/2025, alterada pela LC
  227/2026): alíquota zero de IBS/CBS, veículo até R$ 200 mil, benefício
  limitado à parcela de até R$ 100 mil da operação, intervalo de 3 anos
  entre compras. O procedimento de 2027 ainda depende de regulamentação.
- Fontes: texto da Lei 8.989/1995
  (https://anttlegis.antt.gov.br/action/ActionDatalegis.php?acao=detalharAto&tipo=LEI&numeroAto=00008989&seqAto=000&valorAno=1995&orgao=NI&nomeTitulo=codigos&desItem=&desItemFim=&cod_modulo=420&cod_menu=7145);
  resumo das regras e do fim da vigência em 31/12/2026
  (https://www.aprovadetran.com.br/blog/impostos-em-carros-no-brasil).

### ICMS — Convênio ICMS 38/2012 (alterado pelo Convênio ICMS 147/2023)

- Veículo automotor **novo**, preço de venda ao consumidor sugerido pelo
  fabricante, incluídos os tributos, **até R$ 120.000,00**.
- Até R$ 70.000,00: isenção **integral** do ICMS.
- De R$ 70.000,01 a R$ 120.000,00: isenção **parcial, limitada à parcela da
  operação no valor de R$ 70.000,00** — o ICMS sobre o restante continua
  devido.
- Acima de R$ 120.000,00: sem isenção de ICMS.
- O teto usa o preço **sugerido** (tabela): desconto de campanha que baixe
  o preço final não traz o carro para dentro do teto.
- A isenção de ICMS só vale para operação amparada por isenção de IPI.
- Prorrogado até 31/12/2027 pelo Convênio ICMS 133/2026.
- Fontes: texto consolidado do Convênio 38/2012
  (https://app1.sefaz.mt.gov.br/Sistema/Legislacao/legislacaotribut.nsf/07fa81bed2760c6b84256710004d3940/13c27af62d849094842579dc0069139d?OpenDocument);
  implementação em MG, Decreto 48.730/2023
  (https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/decretos/2023/d48730_2023.html);
  prorrogação até 2027 e as duas faixas
  (https://portaln10.com.br/automoveis/isencao-de-icms-para-carros-pcd-e-prorrogada-ate-2027-veja-os-limites-358416/).

### IPVA em MG — Lei 14.937/2003, art. 3º, III; Decreto 43.709/2003

- Isento para pessoa com deficiência física, visual, mental severa ou
  profunda, síndrome de Down ou autista; um único veículo; teto de
  **R$ 120.000,00** (o mesmo do convênio do ICMS) no preço sugerido.
- Depende de reconhecimento: pedido pelo SIARE em até 90 dias da emissão
  dos documentos, para valer desde o fato gerador do ano.
- Fontes: https://leisparapcd.com.br/isencao-ipva-pessoa-com-deficiencia-minas-gerais.html
  e dúvidas frequentes da SEF-MG
  (https://www.fazenda.mg.gov.br/empresas/legislacao_tributaria/ipva/duvidas_frequentes/).

## Como o app calcula (estimativa)

- **Tetos testados no preço de tabela** (`price` do catálogo), nunca no preço
  com desconto: é o preço sugerido que a lei usa.
- **IPI: 7%.** É a alíquota da TIPI (NC 87-4, Decreto 11.158/2022) para
  automóvel flex até 1.000 cm³ — a menor alíquota documentada para flex
  (1.0–1.5: 11%; 1.5–3.0: 18%; híbridos e elétricos seguem a NC 87-6 por
  eficiência energética e massa, 5,27%–15,05%). Usar 7% para todos é
  conservador: para motores maiores o IPI real é maior, então o desconto
  real tende a ser maior que o mostrado — nunca o contrário, salvo o
  corte de 18,5% do Decreto 10.979/2022, que reduziria a alíquota efetiva
  (ex.: 7% → 5,7%); a diferença é de ~1 ponto no total e está coberta
  pelo rótulo de estimativa. O catálogo não tem cilindrada nem massa,
  então não dá para calcular a alíquota exata por versão.
- **ICMS: 12%.** É a alíquota aplicada à saída de veículos em MG
  (SEF-MG/CEJAM: "a isenção do imposto estadual na saída de veículos,
  cuja alíquota é de 12%"). É também a alíquota efetiva usual para
  veículos em outros estados (18% com redução de base). Em outros estados
  a alíquota pode diferir — o app usa 12% em todas as UFs e diz que é
  estimativa.
- **Fórmula:** preço sem IPI = preço × (1 − 7%); depois tira o ICMS:
  integral (tabela ≤ R$ 70 mil) = sem-IPI × (1 − 12%); parcial
  (R$ 70 mil < tabela ≤ R$ 120 mil) = sem-IPI − 12% × R$ 70.000
  (R$ 8.400); sem ICMS (tabela > R$ 120 mil) = sem-IPI.
- **IPVA:** zero só em MG e só quando a tabela é ≤ R$ 120 mil. Em outras
  UFs as regras variam e o app mantém a alíquota normal.
- **Exemplo:** T-Cross Sense, tabela R$ 119.990 → sem IPI R$ 111.591 −
  R$ 8.400 (ICMS parcial) = **R$ 103.191** (estimativa), IPVA zero em MG.
  Virtus Sense AT, tabela R$ 135.690 → só IPI: **R$ 126.192**.
  Onix 1.0 MT, tabela R$ 102.890 → **R$ 87.287**.

## O que o app NÃO aplica (de propósito)

- **IOF do financiamento** (Lei 8.383/1991, art. 72): a isenção é só para
  deficiência física, só para carro até 127 cv e com outras condições —
  estreita demais para aplicar a todo comprador PcD. O financiamento
  continua com IOF.
- **IPVA fora de MG:** cada estado tem regra e teto próprios; sem fonte
  oficial por UF, o app não inventa.
- **Usado:** a isenção é só para 0 km. A comparação com seminovo continua
  pelo preço de mercado, sem isenção.
- **Regras de 2027 (IBS/CBS):** o procedimento ainda depende de
  regulamentação; o app mostra o aviso de que o IPI vale até 31/12/2026.

## O guia de processo na resposta do `/api/simulate` (rodada 15, item 2)

A resposta traz `pcd_guia` (só quando o comprador é PcD) com os passos do
processo — Sisen antes da compra, 3 anos sem vender, tetos de R$ 120 mil
(ICMS) e R$ 200 mil (IPI), IPI só até 31/12/2026, IPVA em MG pelo SIARE.
A fonte única dos textos é `app/pricing.py` (`PCD_GUIA_PASSOS`); o
`web/index.html` (`oPcdGuia`) renderiza o bloco da API. Antes da rodada 15
o guia existia só no HTML e nunca aparecia no payload.

## Divergência encontrada nas fontes

Uma fonte (Orlandi & Sanches) diz que o IPI pode ser usado "uma vez a
cada 2 anos"; outras (AprovaDETRAN, texto da Lei 8.989/1995 art. 2º)
dizem que o veículo PcD fica **3 anos** sem poder ser vendido. O app usa
**3 anos** (a leitura com base legal direta) e cita a divergência aqui.
