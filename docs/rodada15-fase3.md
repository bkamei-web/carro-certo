# Rodada 15 — fase 3 (itens 4, 7, 8 + destravar na taxa do plano)

Última fase da rodada 15: rede por UF e "comprar em SP" (item 4), melhor
assinatura em destaque (item 7), faixas de venda direta documentadas e
comparação com frota (item 8), e o follow-up do destravar, que usava a taxa
de mercado enquanto o cartão usa a taxa do plano. Itens 1–3 (fase 1,
c32d2c8) e 5, 6, 9, 10 (fase 2, 4f1c2a2) não foram tocados.

## Item 4 — rede por UF + comprar em SP

`data/dealer_network_uf.csv` só tinha linhas da BYD (27 UFs, mar/2025).
Levantamento de 2026-12-07 (fontes e ressalvas em
`docs/dealer-network.md`):

| Marca | UF | Pontos | Cidades |
|---|---|---|---|
| Ford | AM | 1 | Manaus |
| Toyota | AM | 1 | Manaus |
| Fiat | AM | 3 | Manaus |
| Citroën | PE | 2 | Recife; Jaboatão dos Guararapes |
| Fiat | PE | 17 | Recife; Jaboatão; Olinda; Caruaru; Garanhuns; Palmares; Timbaúba; Arcoverde; Salgueiro; Serra Talhada |
| Renault | PE | 12 | Recife; Jaboatão; Caruaru; Petrolina; Carpina; Garanhuns; Olinda |
| Volkswagen | PE | 6 | Recife; Petrolina |

Total nacional da Ford entrou em `dealer_network.csv`: 284 (SEGS,
nov/2026). Fiat e Citroën seguem sem total nacional publicado e
verificado — o app usa o nível de referência (`ampla`/`media`).

Decisões que fecharam na pesquisa:

- **Toyota AM = 1, não 2.** A lista de correspondentes Stellantis traz a
  Toyolex também na Av. Torquato Tapajós 2651, mas o site da Toyolex, os
  licenciamentos do IPAAM e o Taxi Day de nov/2026 só mostram uma unidade
  (Av. Constantino Nery 2075). Contado 1; se a Torquato Tapajós for ponto
  de vendas, vira 2.
- **Volkswagen PE = 6.** GranVia Imbiribeira é VW (granvia.com.br) e a
  Meira Lins Imbiribeira também (listagem ativa) — somam com Bremen ×2,
  Autobrasil ×1 e Petromol ×1 (Petrolina).

**Comprar em SP (`comprar_sp`, `app/main.py::_comprar_sp`):** o preço de
tabela é nacional, então **não há economia de preço em SP** — o bloco
mostra tabela + frete estimado para a UF do comprador (a mesma estimativa
de `frete`: R$ 6.800 para uma picape média no Norte) e a diferença, que é
o próprio frete. Só vale por estoque/versão (ou desconto da loja de SP,
que não está na conta). Traz a presença local das marcas do top 6 e
avisa que a loja local também pode cobrar frete à parte. `null` em SP ou
sem frete conhecido. É estimativa, com as premissas na tela.

Verificação ao vivo: ver seção no fim deste documento.

## Item 7 — melhor assinatura (opção b, sem boost)

Decisão: **destacar, não impulsionar**. O bloco `melhor_assinatura` (topo
da resposta de `/api/simulate`) nomeia, entre os 6 primeiros com preço
oficial e veredito "assinar", o de maior economia (limite − mensalidade),
com carro (id, nome, posição), programa, mensalidade, limite mensal,
economia/mês, veredito e texto. Sem preço oficial em nenhum dos 6, é
`null` — sem estimativa no destaque.

Motivos (documentados em `docs/subscription-prices.md`):

- o sinal `interesses: [..., "assinatura"]` só é enviado no pedido
  (`POST /api/orders`) e nunca chega ao `simulate` — um boost
  condicionado a ele seria código morto;
- um boost distorceria a ordem que o comprador vê (a nota é o critério do
  ranking; a assinatura é uma forma de pagar, não um atributo do carro).

Pesquisa de 2026-12-07: Unidas Livre e VW Sign&Drive seguem os únicos
**programas nacionais com preços públicos**. Novidade: a **Parvi
Assinatura – Flua** (Jeep, Recife/PE) publica preços — Compass Longitude
a partir de R$ 3.649/mês, Série S R$ 3.789/mês, Renegade Longitude MHEV
R$ 3.719/mês, Commander Limited MHEV R$ 6.659/mês — mas é um programa
**regional de um grupo de concessionárias**, não nacional: entrar no
coletor exigiria um coletor por grupo e mapeamento por praça. Candidato
para depois, não incluído aqui. Bremen Sign&Drive é o mesmo programa VW
(páginas de concessionária). Awto Meses não publica preços. Localiza/Meoo,
Fiat, Renault, Kinto e Porto seguem sem preço público.

Para a Bianca, pela economia: Polo Sense R$ 1.044/mês (limite R$ 3.031 −
R$ 1.987), depois Onix Premier R$ 1.038, HB20 R$ 946, Onix ECO R$ 489,
T-Cross R$ 33.

## Item 8 — venda direta + frota

Quatro faixas novas em `data/vd_discount_ranges.csv`, todas com fonte de
nov/2026 (detalhes em `docs/venda-direta-descontos.md`):

| Modelo | Faixa CNPJ | Fonte |
|---|---|---|
| Corolla Cross | 6,0%–16,0% | Mundo do Automóvel para PcD, 30/11/2026 |
| Haval H6 | 10,0% | Mundo do Automóvel para PcD, 29/11/2026 |
| Taos | 17,0% | Mundo do Automóvel para PcD, 19/11/2026 |
| Kicks | 3,5%–17,0% | Mundo do Automóvel para PcD, 06/11/2026 |

Ressalvas: o Haval H6 exige pedido CNPJ de **2 a 5 unidades** (o app não
modela o mínimo); a faixa do Corolla Cross usa o valor do texto do
artigo (XR 16,0%) — a tabela do mesmo artigo traz R$ 159.153,80, que
daria 18,5%, mas o texto diz que o desconto do XR é de R$ 31.278,50, o
que bate com R$ 164.041,50; a oferta Black Friday do XR (R$ 147.990,
−23,8%) é campanha, não tabela de venda direta.

**Sem fonte publicada (o app mantém "sem faixa documentada"):**

- **BYD Song Plus** — o desconto encontrado (−6%, R$ 234.990 na Song
  Friday) é de varejo e **exclui expressamente a venda direta**.
- **Jeep Compass** — só descontos de varejo para pessoa física (Sport
  R$ 137.990, −21,1%, lote de 100 unidades).

**Frota (`frota` no bloco CNPJ):** nenhum preço publicado de locação de
frota **por modelo** existe — locadoras só cotam por CNPJ, prazo e km.
O bloco mostra o teto de break-even mensal: o mesmo limite da comparação
com assinatura (`subscribe_break_even`, mesmas premissas: contrato, sem
entrada, sem revenda no fim). Alugar sai mais barato que comprar se a
mensalidade ficar abaixo dele. Sem preço inventado; o texto diz que é
estimativa e manda pedir a cotação.

## Destravar — a taxa do plano, não a do mercado

`app/insights.py::unlock()` usava `_rate(st)` (CDC de mercado, ~1,97%/mês)
para toda a conta, enquanto o cartão (`parc_est`/`parc_72x`, em
`recommend()`) usa a taxa do plano de cada carro
(`pricing._plan_rate`: mínimo entre mercado, banco da montadora e
campanha). O destravar agora usa a mesma `_plan_rate`, com o mesmo
`snapshot()`/`promotions()` do `recommend()` — por carro, inclusive na
escolha de quem cabe em 72x.

| | Antes (mercado) | Depois (plano) | Cartão |
|---|---|---|---|
| Rafael, HB20 Limited 72x | R$ 2.829 ("nem em 72x") | R$ 2.111 (cabe) | R$ 2.111 |
| Rafael, extra p/ 48x | R$ 38.634 | R$ 23.426 | — |
| Anderson, HB20S Limited 72x | R$ 2.662 ("nem em 72x") | R$ 1.986 (cabe) | R$ 1.986 |

## Testes

13 testes novos em `tests/test_round15_push_c.py` (rede AM/PE, comprar_sp,
melhor_assinatura com e sem preço oficial, as 4 faixas + os 2 sem fonte,
frota = limite da assinatura, destravar 72x/extra iguais ao cartão para
Rafael e Anderson, e um teste determinístico com um Onix em que a taxa
do plano é a do Banco GM). Suíte completa: **333 passed**.

`tests/test_subscribe.py` atualizado (mudança de comportamento esperada):
o Corolla Cross agora tem faixa documentada (6–16%), então o teste do
"sem faixa" passa a usar o Compass como exemplo sem fonte; e a comparação
de `limite_pct` no Lucro Real passa a comparar com o Simples no mesmo %
digitado (10%), porque o % em branco agora aplica o meio da faixa (11%)
e derruba o break-even por baratear a compra.

## Verificação ao vivo

Deploy `ad49e5c` (2026-12-07, após o push). Script
`~/workspace/carro-certo/rodada15_after.py`, saídas em
`rodada15_raw/after/`. Antes em `rodada15_raw/before/`.

**João (Manaus AM, picape):** rede Ford 1, Toyota 1, Fiat 3 pontos —
todos em Manaus, `na_cidade: true`. `comprar_sp`: frete R$ 6.800,
total R$ 281.700 (Ranger R$ 274.900 + frete), diferença R$ 6.800,
`estimativa: true`, texto "Comprar em SP não sai mais barato no preço".

**Josefa (Caruaru PE):** Citroën 2 (Recife; Jaboatão), Fiat 17
(`na_cidade: true`, Caruaru incluída), Renault 12 (`na_cidade: true`),
Volkswagen 6. `comprar_sp` com frete R$ 4.200 (Nordeste), total
R$ 100.340 (HB20 Comfort R$ 96.140 + frete).

**Bianca (São Paulo SP):** `melhor_assinatura` = Volkswagen Polo Sense
170 TSI AT (3º lugar), Unidas Livre, R$ 1.987/mês, limite R$ 3.031,
economia R$ 1.044/mês, veredito "assinar". Top 6 sem mudança de ordem:
T-Cross Sense VW R$ 2.969 (#1), Onix ECO Unidas R$ 2.120 (#2), Polo
Sense R$ 1.987 (#3), Onix Premier R$ 2.120 (#4), HB20 R$ 2.098 (#5),
Tracker sem preço oficial (#6).

**Ricardo (CNPJ, Lucro Real):** `cnpj.desconto_pct = 11.0` — meio da
faixa 6–16% do Corolla Cross, com fonte (Mundo do Automóvel para PcD,
30/11/2026) e aviso "Você não informou desconto: o plano usa 11%".
No ranking: Corolla Cross XRX Hybrid 11,0% (preço efetivo R$ 199.173),
Haval H6 HEV2 10,0% (R$ 200.700); Altis, Civic e GS4 a 0% (sem faixa —
correto). `referencias.desconto_vd` traz a linha do Corolla Cross
6–16% (antes era só a linha genérica da marca). `frota`: teto
R$ 3.878/mês = `subscribe.limite_mensal`, `estimativa: true`.

**Dr. Paulo (CNPJ, Lucro Presumido):** `cnpj.desconto_pct = 0.0` —
o carro dele (T-Cross Sense) não tem faixa documentada, correto.
No ranking: Kicks Sense 10,25% (meio de 3,5–17%, R$ 143.591) e Kicks
Advance 10,25% (R$ 152.566); T-Cross, Tiggo 7, Tiggo 5X e Nivus a 0%.
`frota`: teto R$ 2.307/mês = `subscribe.limite_mensal`. O Taos (17%)
não aparece no top 6 de nenhum dos dois — faixa verificada em teste,
não ao vivo.

**Rafael (destravar):** "O Hyundai HB20 cabe no seu limite de R$ 2.200
em 72x (R$ 2.111); para a parcela caber em 48x:" — 60x R$ 2.402,
72x R$ 2.111 (`cabe: true`), extra R$ 23.426. Igual ao cartão
(`parc_72x` R$ 2.111) e ao `prazo_primeiro` do Onix (72x R$ 2.057).
Antes: "nem em 72x (R$ 2.829)", extra R$ 38.634.

**Anderson (destravar):** "O Hyundai HB20S cabe no seu limite de
R$ 2.200 em 72x (R$ 1.986); para a parcela caber em 48x:" — 60x
R$ 2.259, 72x R$ 1.986 (`cabe: true`), extra R$ 17.277. Igual ao
cartão (`parc_72x` R$ 1.986, `prazo_cabe` 72) e ao `prazo_primeiro`
(72x R$ 1.986). Antes: "nem em 72x (R$ 2.662)".
