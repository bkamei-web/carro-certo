# Desconto de venda direta (CNPJ / MEI / produtor rural)

Fonte de dados: `data/vd_discount_ranges.csv` — faixas publicadas na imprensa
por modelo/versão e tipo de comprador, com `source_url` e `source_date` em
cada linha. O app nunca inventa um %: sem linha publicada para aquela
versão e comprador, não há faixa documentada.

## Um só % em toda a resposta (rodada 15, item 1)

Regra decidida na rodada 15 e implementada em `app/pricing.py`
(`vd_detail` / `vd_pct` / `vd_card`):

- comprador deixa o % em branco → **meio da faixa documentada** (ou o valor
  exato, quando a faixa é um número só);
- comprador digita um % → **min(digitado, máximo documentado)**;
- esse único valor vale no cartão do ranking (`vd` / `preco_efetivo`), no
  financiamento (`neg_price`) e no bloco CNPJ (`desconto_pct` /
  `desconto_aplicado`).

O aviso do % digitado aparece no cartão (sempre no carro escolhido; em
todos os cartões quando o comprador digitou um %), não só no bloco CNPJ.
Sem faixa documentada, o plano aplica 0% (regra da rodada 14, restaurada na
rodada 16, item 1) e avisa que não há faixa publicada para o modelo — e, se
houver uma faixa publicada próxima, o cartão mostra essa faixa como
referência com rótulo claro (rodada 17, item 6), sem aplicar o desconto.

## Hilux: o que foi encontrado (2026-12-06)

A faixa antiga do CSV só cobria "Hilux (Chassi/CS/Power Pack)" a 23%
(A Tarde, 2026-09-26) — para SRV/SRX o app devolvia `documentado: null`.

Pesquisa de 2026-12-06 (rodada 15, item 1) encontrou preços publicados:

- **SRV e SRX para CNPJ, 9,6%** — Mundo do Automóvel para PcD, nov/2026
  (preços consultados em 10/11/2026 por consultor de vendas diretas da
  Toyota Toyolex, Natal-RN): SRV público R$ 316.700 → CNPJ R$ 286.367,90;
  SRX público R$ 349.320 → CNPJ R$ 315.669,90. Linhas adicionadas ao CSV.
- **SR para CNPJ, 23,5%** — mesma fonte: público R$ 312.100 → CNPJ
  R$ 238.769,30. Linha adicionada.
- **SR para produtor rural, 22,6%** — UOL Carros, 18/11/2026 (Black Friday):
  de R$ 310.090 por R$ 239.990. Linha adicionada.

**Sem fonte publicada: Hilux SRV e SRX para produtor rural.** Nenhuma fonte
encontrada dá um % de venda direta para o produtor comprar SRV/SRX — o
Aegro cita "Hilux Cabine Dupla (5%)" para produtor sem versão nem preço, e
o UOL cita a SRV só no varejo à vista (−14,2%, sem venda direta). O app
mantém o comportamento honesto para o produtor na SRV/SRX: usa o % digitado
e avisa que não há faixa publicada. É o caso do Valdir (produtor, SRV em
4º no ranking da rodada 14).

## Rodada 15, fase 3: Corolla Cross, Haval H6, Taos, Kicks (2026-12-07)

Pesquisa de 2026-12-07 (item 8) encontrou preços CNPJ publicados para
quatro dos seis modelos que faltavam; as linhas entraram no CSV com a
faixa calculada sobre os preços publicados:

- **Corolla Cross, 6,0%–16,0%** — Mundo do Automóvel para PcD, nov/2026
  (preços de novembro): XR R$ 164.041,50 (16,0%), XRE R$ 175.311 (11,1%),
  XRX Flex R$ 190.611 (11,0%), XRX Hybrid R$ 212.600,50 (6,0%). Atenção:
  o artigo traz na tabela o XR a R$ 159.153,80, que daria 18,5% — mas o
  próprio texto diz que o desconto do XR é de R$ 31.278,50, o que bate com
  R$ 164.041,50; a faixa usa o valor do texto (o conservador). Não foi
  usada a oferta de Black Friday da Mobiauto (XR a R$ 147.990, −23,8%):
  é preço de campanha até 30/11, não a tabela de venda direta.
- **Haval H6, 10,0%** — Mundo do Automóvel para PcD, 29/11/2026: 10% em
  todas as versões (HEV2 R$ 202.500, PHEV19 R$ 225.000, PHEV35 R$ 261.000,
  GT R$ 293.400). Ressalva: a compra por CNPJ exige pedido de **2 a 5
  unidades** — quem compra uma só unidade pode não ter o desconto; o app
  não modela esse mínimo (a faixa vale para o pedido dentro da regra).
- **Taos, 17,0%** — Mundo do Automóvel para PcD, 19/11/2026 (atualização):
  17% nas duas versões (Comfortline R$ 165.991,70; Highline R$ 178.026,70),
  preços enviados por consultor de vendas diretas VW de São Paulo. No
  início de novembro era ~15%; a faixa usa o valor mais recente.
- **Kicks, 3,5%–17,0%** — Mundo do Automóvel para PcD, 06/11/2026 (preços
  consultados no site oficial, válidos até 02/12): Sense R$ 132.790
  (17,0%), Advance R$ 141.090 (17,0%), Exclusive R$ 173.690 (3,5%),
  Platinum R$ 183.290 (3,5%). A tabela de parceiros Nissan de maio/2026
  (AOJESP) mostrava % diferentes (14%/13%/6%/6%) — a faixa usa a de
  novembro, mais recente. A linha vale para o Kicks novo (1.0 turbo); o
  Kicks Play (geração anterior, ainda em linha) não tem linha própria.

**Sem fonte publicada (o app mantém "sem faixa documentada"):**

- **BYD Song Plus** — o desconto encontrado (−6%, R$ 234.990 na Song
  Friday de novembro/2026) é de varejo e **exclui expressamente a venda
  direta** ("não se aplica às modalidades de venda direta, como frotas,
  táxis, locadoras e produtores rurais"). Nenhum preço CNPJ publicado foi
  encontrado para o Song Plus.
- **Jeep Compass** — todos os descontos encontrados são de varejo para
  pessoa física (Sport R$ 137.990, −21,1%, lote de 100 unidades até
  01/12/2026; Longitude R$ 164.990). Nenhum preço CNPJ/venda direta
  publicado foi encontrado para o Compass.

## Rodada 16, fase 2: re-pesquisa (2026-12-07) — nenhuma faixa nova

Pesquisa de 2026-12-07 refez as três lacunas da rodada 15 (Hilux SRV/SRX
para produtor, Compass, Song Plus) em Mundo do Automóvel para PcD, UOL
Carros, A Tarde, Quatro Rodas, imprensa automotiva e páginas de
montadora/concessionária. **Nenhuma linha nova entrou no CSV** — os três
modelos continuam sem faixa documentada, e o app mantém o comportamento
honesto ("sem faixa"). Os quase-achados, e por que não contam:

- **Hilux SRV/SRX para produtor rural — sem fonte publicada.** O artigo
  do Mundo do Automóvel para PcD sobre a Hilux (25/11/2026, preços
  consultados em 10/11/2026 na Toyolex, Natal-RN) é só CNPJ — SRV 9,6%
  e SRX 9,6% já estão no CSV como `cnpj`, e o texto não traz preço de
  produtor. A lista de Black Friday do UOL Carros (18/11/2026) cita a
  SRV a R$ 269.990 (−14,2% sobre R$ 314.690), mas é **varejo à vista**,
  sem restrição de venda direta — e a SRX nem aparece na lista. Uma
  oferta de concessionária da SRX Plus a R$ 299.990 (dez/2026) também é
  varejo. O Grupo Saga lista SRV/SRX como elegíveis para produtor, sem
  preços. O Aegro cita "Hilux Cabine Dupla (5%)" para produtor sem
  versão nem preço — vago demais para virar faixa. Usar o −14,2% do
  varejo como faixa de venda direta seria desonesto: ele é maior que os
  9,6% de CNPJ da mesma versão, o que mostra que são canais diferentes.
  É o caso do Valdir (produtor, SRV): com a restauração da regra da
  rodada 14 (item 1 da rodada 16), a SRV passa a receber 0% em vez dos
  23% digitados — até que um preço de produtor seja publicado.
- **Jeep Compass para CNPJ — sem fonte publicada.** A lista do UOL
  Carros (18/11/2026) é definitiva: o Compass aparece só como varejo PF
  (Sport R$ 137.990, −21,1%; Longitude R$ 164.990, −17,5%), táxi
  (Longitude R$ 129.290, −35,4%) e PcD (Sport R$ 133.690, −23,6%) —
  nenhuma linha CNPJ. Os preços PcD (Mundo do Automóvel para PcD,
  nov/2026: Sport R$ 133.690, Longitude R$ 146.990) são isenção de
  impostos, não desconto de venda direta, e **não** podem virar faixa
  `cnpj`. Não existe artigo "Compass para CNPJ" no Mundo do Automóvel
  para PcD nem na A Tarde. É o caso do Dr. Paulo (CNPJ Presumido, com
  um Compass 2021 na troca): o Compass novo continua sem desconto
  documentado.
- **BYD Song Plus para CNPJ — sem fonte publicada.** Só apareceu a
  campanha de varejo Song Friday (Song Plus 1.5T R$ 234.990, −6%),
  que exclui expressamente a venda direta, e guias de assinatura PJ sem
  preços. Nenhum preço CNPJ publicado foi encontrado.

**Taos, 17% — verificado (não é faixa nova).** A linha `cnpj` 17% já
estava no CSV desde a rodada 15, fase 3, mas nunca tinha sido verificada
no ranking de ninguém. Nesta rodada, `vd_range` devolve a linha para o
comprador CNPJ (e para MEI, via o fallback `cnpj`; para produtor rural
devolve nada — a linha é só CNPJ) e uma sonda local com o perfil do
Dr. Paulo (CNPJ Presumido; com o filtro de carroceria estreitado para SUV
médio/grande, pois com o `corp` dele o Taos fica em 18º) confirma os 17%
aplicados no cartão do Taos Highline (preço efetivo R$ 174.217 sobre
R$ 209.900). Teste em `tests/test_round16_push_b.py`. A verificação ao
vivo fica para depois do push.

## Rodada 17, item 6: re-pesquisa (2026-12-07) — nenhuma faixa nova; referência no cartão

Pesquisa de 2026-12-07 refez as três lacunas (Hilux SRV/SRX para produtor,
Compass para CNPJ, Song Plus para CNPJ). **Nenhuma linha nova entrou no CSV**
— os quase-achados são os mesmos da rodada 16, e continuam não contando:

- **Hilux SRV/SRX para produtor rural — sem fonte publicada.** O varejo de
  novembro/2026 (SRV R$ 269.990 à vista, −14,2% sobre R$ 314.690, até
  30/11/2026; SRX Plus R$ 299.990, −16,7%) é oferta de varejo, não venda
  direta — e é maior que os 9,6% de CNPJ da mesma versão, o que mostra que
  são canais diferentes. O Grupo Saga lista SRV/SRX como elegíveis para
  produtor, sem preços.
- **Jeep Compass para CNPJ — sem fonte publicada.** Só PcD (Sport
  R$ 133.690, Longitude R$ 146.990 — isenção de impostos, não desconto) e
  varejo PF (Sport R$ 137.990, −21,1%). O Commander tem preço CNPJ publicado
  (até R$ 75,8 mil de desconto, dez/2026), mas é outro modelo — não vira
  faixa do Compass.
- **BYD Song Plus para CNPJ — sem fonte publicada.** Só a Song Friday de
  varejo (Song Plus 1.5T R$ 234.990, −6%), que exclui expressamente a venda
  direta, e o Premium com −15% de varejo.

**Fallback escolhido (a): a faixa da versão vizinha como referência, com
rótulo claro** — implementado em `app/extras.py::vd_reference` e exibido no
cartão via `vd_card()["referencia"]` (e em `web/index.html`). A ordem é:
mesma versão para outro tipo de comprador, depois versão vizinha para o
mesmo tipo; linha de marca inteira não é referência (não nomeia versão).
O ponto que decide a ordem: a SRV tem a SUA faixa CNPJ publicada (9,6%) —
mostrar a faixa de produtor da SR (22,6%) como referência da SRV induziria
o comprador ao erro, porque as versões diferem de verdade (CNPJ: SR 23,5%,
SRV 9,6%). Por isso a SRV de um produtor mostra "a mesma versão tem 9,6%
publicado para CNPJ — sem faixa publicada para produtor rural", e não a
faixa da SR. A referência nunca entra no preço: o desconto aplicado continua
0% (`vd_detail`/`vd_pct` não a veem). Compass e Song Plus continuam sem
nada — não há linha publicada perto o bastante para referenciar.

## Frota: teto de break-even, sem preço publicado (rodada 15, fase 3)

Nenhum preço publicado de locação de frota **por modelo** foi encontrado:
locadoras (Localiza, Unidas, Movida) e frotistas só cotam por CNPJ, prazo
e km. O bloco `frota` do CNPJ usa o mesmo teto da comparação com
assinatura (`subscribe_break_even`, mesmas premissas: contrato, sem
entrada, sem revenda no fim) e diz isso na tela: alugar sai mais barato
que comprar se a mensalidade ficar abaixo desse teto. Não foi usado
nenhum valor de licitação como preço de frota (os valores públicos são
de contratos governamentais por categoria genérica — ex. Fiat Argo
R$ 2.625,83/mês e Strada R$ 2.810/mês no pregão MT 003/2026 — e não
representam a cotação comercial de um modelo).
