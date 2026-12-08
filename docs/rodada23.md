# Rodada 23 — as correções da verificação de 2026-12-08 (11 dos 12 achados)

Data: 2026-12-08. A verificação completa do sistema
(`~/workspace/carro-certo/verificacao-2026-12-08.md`) encontrou 12 achados
(0 altos, 4 médios, 8 baixos) com a suíte toda verde — defeitos que os
testes existentes não cobriam. O Breno aprovou os 12 e, no mesmo dia,
**retirou o F3**: a lógica de "hoje" da avaliação (`MAX(listed_on)`)
**não muda** — ela se autocorrige quando a coleta diária voltar. Esta
rodada executa os outros 11 (F1, F2, F4–F12). Numeração = a do relatório
de verificação.

## F3 — RETIRADO por decisão do Breno (não é trabalho pendente)

Nada foi alterado em `median.py`, `engine.py` ou `depreciation.py`: o
"hoje" das janelas de frescor continua sendo `MAX(listed_on)`, e o `as_of`
exibido também. A medição de impacto do F3 não foi feita porque o item
foi retirado antes da execução.

## Médios

### F1 — `/api/simulate` valida `p`/`f`/`c` (422 nomeando o campo)

Só o bloco `u` era validado; `p`/`f`/`c` eram fundidos crus no estado e
tipos errados viravam 500 dentro do pricing (string numérica
`p.renda="15000"`, null explícito em `f.prazo`/`f.tarifas`/`f.descVista`/
`c.anos`/`c.emplac`/`c.seg`/`c.kwh_pub`, `corp` como string ou fora do
catálogo, `p` malformado). Novo `_validate_simulate_state` em
`app/main.py`, chamado no início do `simulate`: espelha exatamente o que
a página envia (`payloadState`) — campo que a API completa por padrão é
**ausente** quando não respondido, então null explícito nele é erro;
campos que são null por desenho (taxa/promo/cdi, preços de combustível
"não informados", bônus, `vd`...) continuam aceitando null. Erro =
`422 "Campo inválido: <campo>"`. Os payloads reais da página (incluindo
as omissões) seguem com 200 byte-idênticos — pinado em teste com os dois
formatos de `tests/test_empty_defaults.py`.

### F2 — preço de combustível ≤ 0 = "não informado" (o achado alcançável pelo usuário)

`c.gas=0` digitado sobrevivia ao bloco de defaults (que só tratava
`None`) e dividia por zero em `pricing.fuel_cost` (`eta/gas`) → 500.
Agora, no bloco de combustíveis do `simulate`, preço não-positivo conta
como não informado, igual ao campo vazio: vale a média ANP do estado (ou
o preço de referência). Defesa simétrica na origem: `fuel_cost` trata
`gas` ausente/não-positivo com o preço de referência em vez de dividir.

### F5 — `classify_version` com fronteiras de palavra

As listas de palavras-chave agora são normalizadas como a entrada e
casadas como **frases de tokens inteiros** (fronteiras dos dois lados).
Antes: `"pro-4x"` nunca casava (o `norm()` troca `-` por espaço, e a
palavra de entrada `"pro"` vencia → Frontier Pro-4X = "entrada"), e o
sufixo sem fronteira direita fazia "GT Line" e "1.5 Crossover" virarem
"topo" via `"gt"`/`"cross"` (e "Kwid Techno" via `"tech"`). O par
`gt line` é juntado antes do casamento (é um nome de acabamento só);
`GT` puro continua "topo". Quatro nomes reais de versão que o casamento
por prefixo alcançava por acidente viraram palavras-chave deliberadas no
mesmo nível de antes — `comfortline`, `advanced`, `exclusive`
(intermediária) — e `techno` entrou como intermediária de propósito (é o
nível real do Techno da Renault; o "topo" antigo era o acidente).

**Impacto medido (censo sobre as 187 versões do catálogo):** só 4
mudanças — Nissan Frontier PRO-4X `entrada → topo`; Renault Kardian
Techno, Boreal Techno e Kwid Techno `topo → intermediaria`. A
classificação só afeta a mediana filtrada por versão (quando o comprador
informa a versão do usado); nenhum outro caminho usa o nível.

## Baixos

### F4 — a versão do cache se move em UPDATE/DELETE também

`engine.data_version` era `MAX(id)` das duas tabelas: só INSERT movia a
versão, e os caches `lru_cache` (fit, razões de canal, depreciação)
serviam o dado velho após uma reatribuição (UPDATE) ou um expurgo
(DELETE) até um insert qualquer acontecer. Nova tabela `data_epoch`
(contador de escrita): `db.bump_data_epoch(con)` é chamado por
`ingest_listings`/`ingest_transactions` (quando inserem),
`purge_synthetic` (quando remove) e `reattribute_listings` (quando move),
e `data_version` dobra o contador na chave. Bancos sem a tabela leem
época 0 (comportamento antigo até a primeira escrita).

### F6 — anúncios de concessionárias atribuídos pelo próprio texto

`normalize_ad` carimbava em cada anúncio a marca/modelo da **consulta**,
mas a busca por palavra-chave da Ad Library casa frouxo: varredura de
"Corolla" guarda anúncios de Corolla Cross como Corolla. Novo
pós-filtro em `dealer_ads/collect.py` (`attribute_row`): com título +
corpo do anúncio, a menção primária (a primeira, com o nome mais longo
vencendo cada posição — "corolla cross" conta para o Cross, o token
"2008" conta para o 2008) decide entre o modelo da consulta e seus
irmãos de nome (mesma marca, um nome estende o outro: Corolla/Corolla
Cross, Dolphin/Dolphin Mini, Onix/Onix Plus, HB20/HB20S, Kwid/Kwid
E-Tech, EX5/EX5 EM-i). Sem menção a irmão, fica a atribuição da consulta
— o texto não prova o contrário — e nenhum anúncio é descartado pelo
filtro. O schema gravado não muda; a coluna `query` continua sendo a
consulta que encontrou o anúncio.

### F7 — termos de busca sem marca duplicada

`queries.py` montava `f"{brand} {model}"` e o catálogo já traz a marca
em 4 modelos: as buscas saíam "Omoda Omoda 5", "Omoda Omoda 7",
"Jaecoo Jaecoo 5", "Jaecoo Jaecoo 7" (que não casam com quase nada).
Agora o termo é o modelo quando ele já começa com a marca **como
palavra inteira** — o "Rampage" da Ram só começa com as letras R-a-m e
continua "Ram Rampage". A lista completa dos 98 termos está pinada em
teste.

### F8 — `/api/entrada-sugerida` à prova de não-finitos

`parcela=inf`/`nan` atravessava `pricing.entrada_sugerida` e quebrava a
serialização JSON (500); `prazo=999999999` era aceito. A função agora
rejeita qualquer entrada não-finita (retorna `None` → entrada null com
HTTP 200, e o endpoint nem ecoa o valor não-finito na resposta) e o
endpoint limita `prazo` a 1–96 via `Query(ge=1, le=96)` (fora da faixa
→ 422).

### F9 — o rebaixamento `S.car → planoCar` roda UMA vez

A migração da rodada 22 rodava em **toda** carga da página: uma escolha
deliberada nunca sobrevivia a um reload, e o rebaixamento podia
sobrescrever em silêncio o carro em tela. Agora o estado carrega o
marcador `v:2` (DEF/EXEMPLO já nascem com ele e o `save()` o persiste):
só um estado **sem** o marcador pode ser anterior à rodada 22 e é
migrado — e mesmo esse só é rebaixado quando ainda não tem `planoCar`
(um estado com carro em tela veio de uma página em que `S.car` só é
escolha deliberada; os dois campos ficam como salvos). Testes node: o
estado antigo migra; o estado atual com escolha deliberada sobrevive à
recarga; o carro visto nunca é sobrescrito.

### F10 — `pickTop` reserva slots distintos por prioridade

Cada `forceIn` sobrescrevia `first[2]`: com carro escolhido, preferência
declarada e carro em tela todos distintos, só a preferência (a última
forçada) entrava nos cards visíveis. Agora as inclusões forçadas seguram
slots distintos, por prioridade **escolhido > preferência > visto**: quem
já está visível (ou entra trocando a versão do mesmo modelo) **segura** o
slot, e a inclusão seguinte só desloca um carro que ninguém forçou. Os
demais comportamentos (preferência enterrada entra, troca de versão do
mesmo modelo, ordenação final pelo ranking) estão intactos.

### F11 — `/api/used/valuation` valida a UF

UF inválida caía no fallback silencioso `REGION.get(uf, "SE")` e
devolvia 200 precificado pela região errada, enquanto o simulate dá 422
e `/api/municipios` 404 na mesma entrada. `UsedIn.uf` ganhou um
validador: normaliza para maiúsculas e rejeita o que não está na tabela
de IPVA → 422.

### F12 — Places: o tipo `car_dealer` vence o nome

`_is_dealer` aplicava o filtro de nome **antes** dos tipos: uma
concessionária de verdade com palavra de autopeças no nome fantasia
seria descartada mesmo tipada `car_dealer`. Agora o tipo vence o nome —
**exceto** nome inconfundível de autopeças (o nome fantasia **começa**
com "Autopeças"/"Auto Peças"), que continua perdendo. Sem tipo de
concessionária, valem as regras da rodada 21 (tipo de peça/oficina
rejeita; sem evidência de tipo, julga o nome). Todo descarte ganha uma
linha de log `warning` com nome e motivo, para revisão posterior. Os
casos mockados da rodada 21 seguem passando.

## Testes

- `tests/test_round23.py` (novo): a bateria do F1 (17 payloads → 422
  nomeando o campo + os payloads reais da página → 200), F2, F4
  (versão se move em UPDATE de reatribuição e em DELETE de expurgo),
  F5 (14 textos reais + o censo do catálogo), F6 (menção primária,
  irmãos fundidos/prefixados, sem-menção), F7 (os 98 termos pinados),
  F8, F9/F10 (node, a página como embarcada), F11, F12.
- `tests/test_dealer_ads.py`: a asserção do termo da watchlist foi
  atualizada para a regra do F7 (era o único teste que pinava a
  construção antiga).
- `tests/test_live_anchor.py`: +4 testes vivos da rodada 23 (F1, F2,
  F8, F11 — os comportamentos observáveis em produção; F9/F10 são da
  página e ficam nos testes node).

Suíte local completa: **712 testes verdes** (655 da rodada 22 + 57
novos, incluindo a suíte golden de personas). Suíte viva: **19/19**
(15 + 4 novos). Verificação comportamental
pós-deploy com curl: bateria F1/F2/F8/F11 refeita contra a produção
(422/200 onde era 500), classificação F5 nas versões reais da Frontier,
e os spot checks de personas da verificação (Rafael, Lucas, Paulo,
Irene, Sônia) conferidos — detalhes no relatório da rodada.
