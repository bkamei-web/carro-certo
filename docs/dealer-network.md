# Rede de concessionárias por UF

Fonte de dados: `data/dealer_network.csv` (total nacional por marca) e
`data/dealer_network_uf.csv` (pontos por UF e lista de cidades), lidos por
`app/extras.py` (`network` / `network_all`). O app nunca inventa um ponto:
sem linha para a UF, o bloco da UF fica com 0 pontos e sem cidades.

## O que foi levantado (rodada 15, fase 3 — 2026-12-07)

Até então o arquivo por UF só tinha linhas da BYD (27 UFs, mar/2025).
Levantamento de 2026-12-07 para os estados dos personas da rodada 14:

| Marca | UF | Pontos | Cidades | Fonte |
|---|---|---|---|---|
| Ford | AM | 1 | Manaus | poidata.io, ago/2025 (1 de 355 no país) |
| Toyota | AM | 1 | Manaus | toyolex.com.br, dez/2026 |
| Fiat | AM | 3 | Manaus | lista de correspondentes Stellantis, jun/2026 |
| Citroën | PE | 2 | Recife; Jaboatão dos Guararapes | citroenpigalle.com.br, dez/2026 |
| Fiat | PE | 17 | Recife; Jaboatão; Olinda; Caruaru; Garanhuns; Palmares; Timbaúba; Arcoverde; Salgueiro; Serra Talhada | lista de correspondentes Stellantis, jun/2026 |
| Renault | PE | 12 | Recife; Jaboatão; Caruaru; Petrolina; Carpina; Garanhuns; Olinda | lista de correspondentes Renault, out/2026 |
| Volkswagen | PE | 6 | Recife; Petrolina | busca de concessionárias VW + sites das lojas, dez/2026 |
| Ford | MT | 5 | Cuiabá; Rondonópolis; Primavera do Leste; Sinop; Tangará da Serra | sites das lojas (Disbrava + Fancar), dez/2026 |
| Toyota | MT | 15 | Cuiabá (×2); Várzea Grande; Rondonópolis; Sinop; Sorriso; Água Boa; Primavera do Leste; Barra do Garças; Lucas do Rio Verde; Tangará da Serra; Nova Mutum; Pontes e Lacerda; Juína; Cáceres | sites dos grupos (Canopus + Kampai + Rodobens), dez/2026 |

Total nacional da Ford entrou em `dealer_network.csv`: **284** (SEGS,
nov/2026 — "A Rede Ford hoje é formada por 284 concessionárias"). Não
foram adicionados totais nacionais de Fiat e Citroën: não há número atual
publicado e verificado; o app segue usando o nível de referência
(`ampla` para Fiat, `media` para Citroën).

> **Corrigido na rodada 18 (2026-12-07):** o 284 estava errado — reciclava
> a rede de 2021, anterior à reestruturação da Ford no Brasil. O total
> passou a **~150** (ABRADIF 151 lojas, set/2026; localizador oficial 147
> endereços, nov/2026). Ver a seção "Correções dos totais nacionais" abaixo.

## Ressalvas por linha

- **Ford AM, 1 ponto.** O poidata (ago/2025) conta 1 concessionária Ford
  no Amazonas, de 355 listadas no país — o total nacional dele superconta
  (a rede oficial é de ~150, ver correção da rodada 18 abaixo). A AutoPapo dizia 2 em AM em 2021, dado
  desatualizado. A loja é a América Ford (Grupo Parvi), em Manaus.
- **Toyota AM, 1 ponto.** Só a Toyolex, Av. Constantino Nery 2075,
  Manaus. A lista de correspondentes Stellantis (jun/2026) traz a Toyolex
  também na Av. Torquato Tapajós 2651, Manaus, sob outro CNPJ — mas não
  há evidência de que seja um segundo ponto de vendas (o site da Toyolex
  e os licenciamentos do IPAAM só mostram a Constantino Nery; o Taxi Day
  de nov/2026 lista "Toyolex Manaus" como uma unidade). Contado como 1;
  se a Torquato Tapajós for ponto de vendas, a linha vira 2.
- **Fiat AM, 3 pontos.** Via Marconi ×2 (Av. Recife 2358 — o site da
  loja diz Av. Mário Ypiranga 2358 — e Av. Castelo Branco 602) + Fiori ×1
  (Av. Constantino Nery 5272), todos em Manaus. A lista Stellantis traz a
  Via Marconi da Av. Recife duas vezes sob CNPJs diferentes (mesma loja):
  contados endereços distintos, não CNPJs.
- **Citroën PE, 2 pontos.** Pigalle Imbiribeira (Recife) + Pigalle Piedade
  (Jaboatão dos Guararapes), segundo o site da Pigalle. O "Citroën Pigalle
  Afogados" que aparece em guias é a Peugeot Pigalle, não Citroën; a
  terceira loja da Pigalle (Edson Queiroz) fica em Fortaleza, não em PE.
- **Fiat PE, 17 pontos.** Contagem de endereços distintos de franquia
  Fiat na lista Stellantis: Italiana 4, Viasul/Intervia 4, Fiori 3, GVEL 2,
  Disvesa 1 (Timbaúba), Ivel 1 (Arcoverde), Nocarvel 1 (Salgueiro), Servel
  1 (Serra Talhada). O total bate com o levantamento Novovarejo de
  dez/2023 (Pernambuco, 17). Excluídos: Bari (só Jeep), Colinas Motor de
  Garanhuns (marca incerta) e Disvesa Carpina/Goiana e Servel Araripina
  (no cadastro acOmprod, mas fora da lista Stellantis — uma só fonte).
- **Renault PE, 12 pontos.** Contagem das entradas da lista oficial
  Renault (out/2026): Eurovia 6, Regence 3, Autovia 1 (Petrolina), Vivant
  1 (Carpina), JPN 1 (Garanhuns). Ressalvas: as duas Eurovia da Av.
  Mascarenhas (2100 e 2160, Imbiribeira) podem ser uma só loja; e a
  Regence Caxangá (Av. Caxangá 2477, Recife) não está na lista (talvez
  seminovos) — os dois efeitos se compensam e o total fica 12.
- **Volkswagen PE, 6 pontos.** Bremen ×2 (Imbiribeira, Av. Antônio Torres
  Galvão 158; Afogados, R. João Ivo da Silva 220), GranVia ×1 (Imbiribeira,
  Av. Mal. Mascarenhas 1801), Meira Lins ×1 (Imbiribeira, Av. Mal.
  Mascarenhas 1043), Autobrasil ×1 (Arruda, Av. Prof. José dos Anjos
  1775), Petromol ×1 (Petrolina, Av. Mons. Angelo Sampaio 218). A
  GranVia é VW (granvia.com.br) e a Meira Lins também (listagem ativa);
  a Av. Mal. Mascarenhas 1043 aparece na lista Stellantis como Ford
  (ADTSA) — é uma rua de concessionárias com mais de uma loja no mesmo
  número.
- **Ford MT, 5 pontos.** Disbrava ×3 (Cuiabá, Av. Fernando Corrêa da
  Costa 3010; Sinop, R. Colonizador Ênio Pipino 2333; Tangará da Serra,
  Av. Lions Internacional 751 W) + Fancar ×2 (Rondonópolis, R. Fernando
  Corrêa da Costa 3244; Primavera do Leste, R. do Comércio 2129), segundo
  os sites dos grupos (disbravaford.com.br, ford.fancar.com.br), dez/2026.
  A Disbrava Cuiabá é confirmada como ponto atual pela própria Ford
  (finalista do desafio nacional de técnicos, out/2026: "Disbrava,
  Cuiabá (MT)"). O poidata conta 4 em MT (ago/2025) — a contagem dele é
  anterior à confirmação da Disbrava Cuiabá e o total nacional dele
  superconta (355 contra ~150 da rede atual); aqui vale a contagem por
  endereço confirmado, 5. As lojas pré-reestruturação de 2021 (Saga Ford
  Cuiabá, Citavel Várzea Grande, Motomagazine Sinop) não têm evidência
  atual — a Saga hoje é Hyundai — e não entram na conta.
- **Toyota MT, 15 pontos em 14 cidades.** Canopus ×7 (Cuiabá, Av.
  Fernando Corrêa da Costa 1800; Várzea Grande, Av. da FEB 1555; Tangará
  da Serra; Nova Mutum; Pontes e Lacerda; Juína; Cáceres) + Kampai ×1
  (Cuiabá, Av. República do Líbano 2280 — inaugurada em 20/12/2024,
  ABRADIT News jan–mar/2025) + Rodobens ×7 (Rondonópolis; Sinop; Sorriso;
  Água Boa; Primavera do Leste; Barra do Garças; Lucas do Rio Verde),
  segundo os sites dos três grupos (toyotacanopus.com.br,
  mt.kampaitoyota.com.br, automoveistoyota.rodobens.com.br), dez/2026.
  Cuiabá tem 2 pontos (Kampai + Canopus) — o poidata também conta 2 em
  Cuiabá, mas 14 no estado (ago/2025); a diferença de 1 é a segunda loja
  de Cuiabá, posterior ao retrato dele. Sorriso, onde mora o Valdir, tem
  ponto Toyota (Rodobens) e nenhum da Ford.

## Correções dos totais nacionais (rodada 18 — 2026-12-07)

Verificação dos 11 totais de `data/dealer_network.csv` contra dados
públicos (relatório `rede-verificacao.md`, 2026-12-07: Fenabrave,
declarações das marcas e contagem de endereços nos localizadores oficiais
pelo Guia Carros, nov/2026). Só os **números** foram corrigidos — a regra
de exibição da rede não mudou. Resultado: 4 conferiam (Toyota, Hyundai,
GWM, Geely), 6 estavam desatualizados e 1 divergia (Ford).

| Marca | Era | Passou a | Fonte do novo valor |
|---|---|---|---|
| Ford | 284 (SEGS, nov/2026) | **~150** | ABRADIF 151 lojas (set/2026); localizador oficial 147 endereços (nov/2026). O 284 reciclava a rede de 2021, pré-reestruturação. Com 150 pontos, o `nivel` da Ford cai de `media` para `menor` (a régua de faixas não mudou). |
| Omoda | 100 (jul/2026) | **115** | Rede **compartilhada** com a Jaecoo: ~115 lojas (declarações da marca, 28/nov/2026; 112 em 19/nov). |
| Jaecoo | 100 (jul/2026) | **115** | Mesma rede da Omoda. As duas linhas guardam o mesmo total da rede única, com nota "não somar" — somar as linhas contaria uma rede de ~115 como 230. |
| Renault | 250 (out/2025) | **300** | ABRARE "cerca de 300 lojas" (set/2026); localizador 300 (nov/2026). |
| BYD | 200 (out/2025) | **233** | Site da BYD + localizador oficial (Guia Carros, nov/2026). Ver abaixo a contagem ao vivo de dez/2026. |
| Chevrolet | 565 (set/2025) | **554** | Fenabrave, 30ª pesquisa anual (out/2026). Alternativa: 532 (localizador, nov/2026). |
| Volkswagen | 443 (set/2025) | **465** | VW do Brasil (abr/2026). Alternativa: 463 (localizador, nov/2026). |
| Toyota | 300 (abr/2026) | **304** | Localizador oficial (Guia Carros, nov/2026). Dentro da tolerância. |
| GWM | 131 (mar/2026) | **130** | GWM oficial (fim de 2025, reafirmado mai/2026). Dentro da tolerância. |
| Hyundai | 240 | 240 (sem mudança) | Confere com o localizador (nov/2026). |
| Geely | 60 (nov/2026) | 60 (sem mudança) | Confere (Geely do Brasil, nov/2026). |

### BYD por UF — atualização pendente (não inventar números)

As 27 linhas da BYD em `data/dealer_network_uf.csv` continuam as de
**mar/2025** (total 165) — desatualizadas como conjunto, porque o total
nacional já é 233. Não há fonte pública com a decomposição atual por UF:
o localizador oficial (byd.com/br/find-store) é uma página dinâmica sem
filtro por UF, e a contagem por UF precisa ser derivada contando as
linhas renderizadas pelo estado do endereço.

O que já se sabe da contagem ao vivo (2026-12-07, filtro **Vendas** do
localizador oficial): **252 pontos de vendas** no país (o Guia Carros
contou 233 em nov/2026 — a diferença é data e crescimento da rede, não
erro: a rede BYD abre lojas toda semana); por UF, contados **MG 27** e
**SP 55**. Falta a contagem completa das 27 UFs para reescrever o arquivo.

**Ressalva de MG (não resolvida):** a Vitória Motors (Grupo Águia Branca)
declara **31 concessionárias só em MG** (out/2026, com a abertura de Patos
de Minas), mas a contagem do localizador achou 27 linhas de endereço
terminando em Minas Gerais. As duas contagens usam definições que podem
diferir (a lista de Vendas do localizador pode não incluir pontos só de
serviço ou showrooms; o número do grupo pode contá-los). Não escrever
MG = 27 por cima do 31 do grupo sem reconciliar — falta conferir se as
lojas da Vitória Motors estão todas na lista do localizador e se o
filtro **Serviço** muda a contagem. Até lá, as linhas por UF da BYD ficam
como estão (mar/2025) e o total nacional usa 233 (nov/2026).

## Comprar em SP e trazer (rodada 15, item 4)

O bloco `comprar_sp` da resposta de `/api/simulate` (função
`_comprar_sp` em `app/main.py`) compara, para o carro escolhido:

- o preço de tabela nacional (o mesmo em SP e na região do comprador —
  **não há economia de preço em SP**);
- o frete estimado SP → UF do comprador (`pricing.freight_estimate`, a
  mesma estimativa de `frete`: R$ 6.800 para uma picape média no Norte);
- o total em SP (tabela + frete) e a diferença — que é o próprio frete.

A conclusão é honesta: comprar em SP custa o frete a mais. Só vale a
pena por estoque/versão (ou por um desconto da loja de SP, que não está
na conta). O bloco traz a presença local das marcas do top 6 na UF do
comprador (de `rede`) e avisa que a concessionária local também pode
cobrar frete à parte — aí a diferença diminui. O bloco é `null` quando o
comprador já está em SP ou quando o frete para a UF dele é desconhecido.
É estimativa: o frete real varia por concessionária e rota, e muitas
marcas já incluem o frete no preço de tabela.

## Limitação conhecida (não corrigida nesta fase)

`extras.network()` mostra, no bloco da UF, a data e a fonte da **primeira**
linha da marca no arquivo, não da linha da UF. Hoje isso não distorce
nada: cada marca tem uma só fonte por UF (BYD: um release; Fiat: uma
lista Stellantis). Se uma marca ganhar linhas de fontes diferentes por
UF, o bloco deve passar a usar a data/fonte da linha da UF — e o
`redeMarca` do front precisa aceitar `data`/`fonte` nulos (hoje ele chama
`redeMes(u.data)` sem checar, o que quebraria quando a UF não tem linha).
