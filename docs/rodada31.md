# Rodada 31 — Onda 1: transparência (metodologia do selo, premissas do custo, alerta com contexto, valor das condições, validade do usado)

Primeira onda da proposta de fluxos (`avaliacao-fluxos-e-proposta.md`,
Parte 3), aprovada por Breno em 2026-12-13 ("Pode seguir com a onda
1"). Os cinco itens são de transparência sobre números que o app já
produz: nenhum cálculo, premissa, fator de canal, nota, ordem, âncora
ou avaliação muda; nada de camada de transação (Ondas 2 e 3 fora).
Commit de código: `d63cfcc`. Arquivos: `app/main.py`, `app/alerts.py`,
`web/index.html`, `tests/test_round31.py` (11 testes novos).

**Fora desta rodada, registrado como frente separada pendente:** o
item "conteúdo SEO/vídeo como canal permanente" da Onda 1 não é
código do app e não foi executado aqui — fica como frente editorial
própria, a agendar com Breno.

## Item 1 — Metodologia pública do selo de oferta

O bloco "O que as concessionárias estão anunciando" ganha, no fim, um
detalhe expansível discreto (mesmo padrão visual dos ajustes da
página):

> **Como uma oferta entra aqui** — A gente lê os anúncios públicos
> das concessionárias e só mostra preço quando ele se confirma: pelo
> menos 3 concessionárias anunciando o mesmo modelo por valores
> próximos (até 5% de diferença entre elas), com anúncios dos últimos
> 30 dias. Desconto muito grande — mais de 35% abaixo da tabela — só
> aparece com 5 ou mais lojas anunciando parecido, e o preço é
> cruzado com os anúncios 0 km da nossa base. Anúncio isolado, de uma
> loja só, não vira oferta aqui. Coleta mais recente: [data da
> varredura].

E o cabeçalho do bloco "Oferta que pode te fazer mudar" (passo
Carros) ganha a versão curta da mesma regra:

> Só entram ofertas confirmadas por 3 ou mais concessionárias
> anunciando preços próximos (até 5% entre elas), com anúncios dos
> últimos 30 dias.

Os números citados são exatamente os da qualificação vigente
(`app/dealer_ads/qualify.py`: cluster ≥ 3 em ±5%, recência de 30 dias
decidida por Breno na rodada 24, teto de sanidade de 35% com exceção
a partir de 5 lojas, cruzamento com a base 0 km). Nenhum parâmetro
mudou.

## Item 2 — Decomposição auditável do custo mensal

A primeira seção de "Seguro, custos e comparação" ganha o bloco
expansível **"Premissas e fontes deste cálculo"**, montado somente
com campos que a resposta do `/api/simulate` já carrega — nenhum
número novo é calculado no cliente:

- **Parcela**: a opção de financiamento escolhida (rótulo, prazo,
  parcela, entrada) com a `note` do próprio motor ("Taxa 1,97% a.m.
  sobre R$ …; IOF de R$ … e tarifas embutidos") e a fonte da campanha,
  quando existe. À vista, a linha diz que não há parcela nem juros.
- **Taxas de referência**: fonte e semana do bloco `rates` (Banco
  Central), média de mercado e a taxa efetivamente usada no plano.
- **Seguro**: se o comprador informou cotação, a linha diz "Cotação
  que você informou"; senão, rotula como estimativa do Carro Certo,
  com a faixa e a franquia já exibidas na página, e avisa: "Não é
  cotação de seguradora".
- **IPVA**: alíquota, UF e regra (`ipva_rate`/`ipva_regra`) e o valor
  anual já usado no custo mensal. Com alíquota zero (ex.: isenção), a
  linha diz "alíquota zero para o seu caso" em vez de um valor — a
  doutrina das rodadas 26/27 (campo vazio/zero não gera afirmação)
  vale aqui também: o bloco nunca menciona renda.
- **Combustível/energia**: consumo e fonte já exibidos, km/mês do
  perfil e os preços efetivos (`costs.precos`), rotulados "que você
  informou" quando o comprador digitou preços, ou "médios da ANP
  (ANP, semana de …)" a partir de `costs.precos_uf`.
- **Revisões**: a estimativa anual do modelo na quilometragem do
  comprador, rotulada como estimativa do app.

O bloco é defensivo por construção: qualquer componente ausente
simplesmente não vira linha, e o bloco nunca derruba a página de
custos (ver "Ajuste de percurso" abaixo).

## Item 3 — Alerta com contexto

O e-mail de alerta (`app/alerts.py`) passa a dizer o tamanho de cada
fato, não só o fato:

- **Oferta caiu**: "caiu de R$ 100.000 para R$ 90.000 (varredura de
  13/12/2026) — **queda de R$ 10.000 (10,0%)**".
- **Oferta nova**: ganha o desconto contra a tabela do registro —
  "(25,0% abaixo da tabela)".
- **Menor preço da base mudou**: "— caiu R$ D (P%)" ou "— subiu
  R$ D (P%)", conforme o sinal.
- **Contexto de mediana (novo)**: quando a base 0 km do próprio
  modelo sustenta, o e-mail compara o preço do fato com a mediana
  dos anúncios 0 km do modelo nos últimos 90 dias:

  > Para comparar: a mediana dos anúncios 0 km do BYD Dolphin Mini
  > na nossa base, nos últimos 90 dias, é R$ 100.000 (12 anúncios) —
  > o preço de agora está 10,0% abaixo dela.

  A mediana é computada por `median_new_price_90d()` sobre os
  anúncios reais (`condition='new'`, `synthetic=0`) da família, na
  janela de 90 dias até o anúncio 0 km mais recente da própria base
  (o mesmo relógio `MAX(listed_on)` da avaliação do usado), e exige
  **no mínimo 10 anúncios** na janela. Abaixo disso, a comparação é
  omitida — nunca inventada — e o e-mail sai só com o contexto do
  próprio fato (de → para, R$ e %). Os dois ramos estão cobertos por
  teste. **Limitação registrada:** a elegibilidade é por modelo e
  avaliada no momento do envio; modelos com base 0 km rala na janela
  (a base tem 12.737 anúncios 0 km reais em 72 famílias, mas a
  densidade por família varia) recebem o e-mail sem a linha da
  mediana, como desenhado. Nenhum gatilho, teto semanal ou regra de
  snapshot do alerta mudou.

## Item 4 — Valoração monetária das condições anunciadas

As condições qualificadas do bloco do plano ganham valor de
referência **somente na exibição** (`valor_ref`/`economia_juros` em
`ofertas.plano.condicoes`, e a soma em `ofertas.plano.beneficios_total`):

- **IPVA grátis** → o IPVA anual estimado do próprio carro do plano
  nas regras da UF do comprador (o mesmo `a["ipva"]` do custo
  mensal). Sem IPVA devido (ex.: isenção PcD), nenhum valor é
  exibido.
- **Emplacamento grátis** → **R$ 400** (constante
  `EMPLAC_VALOR_REF`: taxa de primeiro registro do Detran-MG de
  R$ 141,85 após o corte de 50% de jun/2026 + par de placas Mercosul
  de R$ 100–350 na pesquisa do governo de jun/2026), rotulado na tela
  como "(taxa do Detran + placas; referência de MG)".
- **Taxa zero** → mantém a recomputação de parcela existente e ganha
  `economia_juros` = (parcela CDC − parcela a 0%) × prazo: "R$ X a
  menos em juros no prazo".
- **Bônus** → já era exibido pelo valor anunciado; entra na soma.

Na tela, cada condição mostra o seu valor e o bloco fecha com:
"Somando os benefícios anunciados acima, são ≈ **R$ X** em valores de
referência. Confirme cada condição com a concessionária."

**Invariância (o ponto duro do item):** os valores novos vivem só
dentro de `ofertas.plano`; o bloco de troca (B3) continua disparando
só pela parcela (≥ R$ 150/mês ou ≥ 8%) e nem lê as condições do carro
do plano. Prova em três camadas: (1) teste unitário chama
`_ofertas_display` com e sem o IPVA do plano e exige igualdade total
da saída removidas apenas as chaves novas — `troca` e `por_carro`
idênticos; (2) o gate de integridade abaixo passou limpo; (3) nas
capturas reais, a Renata (que dispara pelo taxa zero) mostra
`economia_juros = 51.792`, que é exatamente (3.015 − 1.936) × 48 — a
conta da parcela conferida à mão na revisão da rodada 24.

Exemplos reais das capturas pós-deploy: Fernanda — IPVA grátis
≈ R$ 5.536 + emplacamento ≈ R$ 400 = **R$ 5.936**; Sr. José — R$ 4.152
+ R$ 400 = **R$ 4.552**; Renata — taxa zero **R$ 51.792** em juros no
prazo.

## Item 5 — Faixas do usado com validade declarada

A seção de avaliação do usado (quando há avaliação por anúncios)
ganha, logo após o cabeçalho:

> Base desta avaliação: **N anúncios comparáveis**, o mais recente de
> [data]. **Referência válida por 7 dias a partir de hoje (até
> [data])** — os anúncios mudam toda semana; depois desse prazo, rode
> o plano de novo para atualizar os valores.

Os dados (`used.model.n_listings`, `used.model.as_of`) já vinham na
resposta; a data-limite é calculada no cliente a partir de hoje. É
moldura de exibição: nenhuma promessa de número firme de parceiro
(isso é Onda 2), e a matemática da mediana, a janela de 120 dias e os
fatores de canal (troca ×0,82, compra instantânea ×0,79) não mudam —
o gate abaixo cobre os 16 valuations.

## Ajuste de percurso (transparência)

A primeira corrida completa da suíte local falhou em 3 testes
antigos de node (rodadas 24, 25 e 26): os harnesses deles fatiam
`oOferta()`/`oCustos()` da página por marcadores e as duas funções
novas (`metodologiaOfertas`, `premissasCustos`) tinham ficado fora
das fatias. Correção **sem tocar em nenhum teste antigo**: as duas
funções foram reposicionadas na página para dentro dos intervalos
que as fatias já capturam (logo após a função que as chama), e
`premissasCustos` ganhou guardas defensivas (sem `finance`/`rates`/
`precos` na resposta, a linha correspondente simplesmente não
aparece). Os 3 testes voltaram a passar com as asserções originais.

## Verificação

- **Testes novos**: `tests/test_round31.py`, 11 testes — valores de
  referência das condições e soma sem mudar disparos (servidor),
  mediana de 90 dias (janela, âncora e piso de 10 anúncios) e os três
  formatos de e-mail com/sem contexto (servidor), e as renderizações
  de metodologia/valores, premissas auditáveis (incl. cotação
  informada × estimativa, IPVA zero e ausência de qualquer menção a
  renda) e validade do usado (node, executando as funções da própria
  página).
- **Suite local completa**: **831 verdes, 25 pulados** (base da
  rodada 30: 820/25; +11 da rodada).
- **Suite viva**: **25/25 antes do push e 25/25 depois do deploy**.
- **Pré-deploy**: nenhuma coleta ou varredura em andamento — coleta
  de usados nº 9 `ok` (2026-12-07), coleta 0 km nº 6 `ok`
  (2026-12-06), varredura de concessionárias nº 2 `ok` (2026-12-08).
  Nenhuma coleta ou varredura foi disparada nesta rodada.
- **Gate de integridade (duro)**: baseline pré-rodada capturado antes
  do deploy (`rodada31_pre/`) e captura pós-deploy (`rodada31_raw/`),
  39 arquivos (18 personas + 5 sondas + 16 valuations), diff profundo
  removendo `updated_at` e apenas as chaves novas de exibição dentro
  de `ofertas.plano` — **passou limpo**: nenhuma outra diferença; #1
  (id+nota), top-3, âncora, carro do plano e valuations idênticos. As
  chaves novas apareceram em 5 arquivos (Fernanda ×2, Sr. José,
  Renata ×2), com os valores conferidos acima.
- **Produção conferida**: `/api/health` ok (59.649 anúncios, 187
  versões do catálogo, `synthetic_share` 0); a página servida contém
  os cinco textos novos. Árvore remota verificada no push com
  **0 `secrets.json`** (216 arquivos).
- Personas não foram pontuadas: rodada de transparência; o gate prova
  que ranking, âncoras e avaliações não se moveram.
