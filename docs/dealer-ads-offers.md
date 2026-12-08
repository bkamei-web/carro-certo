# Dealer-ads: extração de ofertas (preço e condições) — 2026-12-08

Pedido do Breno (2026-12-08): a varredura de anúncios de concessionárias
(Instagram/Ad Library) existe para **ver se existe algum anúncio corrente
diferente dos preços e condições que o app traz**. Para isso os anúncios
precisavam de preço e condições como dado — até aqui a base guardava só
o texto livre, sem nenhum campo de preço.

## O que foi feito

- **`app/dealer_ads/offers.py`** — função pura `extract_offer(ad_text,
  title, cta_text, attribution_ok=...)` que lê a oferta do texto:
  - `preco_anunciado`: "de R$ A por R$ B" (preço = B, `preco_de` = A),
    "a partir de R$ X", "por (apenas) R$ X", "R$ X à vista", ou valor
    solto ≥ R$ 10 mil não reivindicado por outra regra.
  - `parcela_anunciada` + `prazo_parcelas`: "parcelas de R$ X",
    "Nx de R$ X", "R$ X/mês" — parcela **nunca** vira preço.
  - Condições: `taxa_zero` ("taxa zero", "taxa 0%", "0% a.m.", "juros
    zero", "sem juros" — "taxa 0,99%" **não** casa), `bonus_rs` (valor
    junto de "bônus"), `ipva_gratis`, `emplac_gratis`.
  - Valores de entrada/desconto/brinde não viram preço nem parcela.
  - **Piso de R$ 10 mil para preço à vista** (em qualquer padrão,
    de/por e a-partir incluídos): abaixo disso o valor é rifa
    ("concorra a um Kwid por R$ 4,99" — páginas de sorteio apareceram
    na base da varredura 1), acessório ou taxa, nunca o carro. Os
    valores abaixo do piso ficam em `valores_extraidos` para auditoria.
  - **Endurecimento sobre a base real** (mesma leva, depois de ler os
    anúncios de verdade): "entradas a partir de R$ X" não é preço;
    "supervalorização de R$ X no seu usado" e "seu usado vale R$ X a
    mais na troca" são bônus; o papel de um valor é por valor, não por
    ocorrência — se o corpo diz "R$ 13.000 de desconto", o título com
    "R$ 13.000 OFF" não vira preço.
  - **`provavel_usado`**: a busca da Ad Library mistura seminovos e
    leilões com os anúncios de 0km. Quem anuncia "seminovo", "leilão",
    "lance", "repasse" ou um ano de carro até 2024 ganha a marca — o
    preço é real, mas é de carro usado, e o relatório de divergências
    o mantém fora da comparação com a tabela de 0km (seção própria).
  - E os dois últimos ruídos da base real: "R$ X OFF" de páginas de
    captação de leads é valor de desconto, não preço; e preço de
    **peça** ("Motor Firefly por R$ 11.990 — garanta uma peça
    original", anúncio da área de peças de uma concessionária) não é
    preço do carro.
  - **Guarda de ambiguidade (nunca chutar em silêncio):** mais de um
    preço à vista distinto sem resolução por de/por ou a-partir →
    `preco_anunciado` fica NULL, `preco_confianca="baixa"` e todos os
    valores ficam em `valores_extraidos` (JSON) para auditoria. Preço
    cuja atribuição de modelo não é confirmada pelo texto do anúncio
    (o teste de menção primária do F6, rodada 23) também é guardado com
    `preco_confianca="baixa"` — é a armadilha Zeekr: anúncio arquivado
    como "Zeekr X" vendendo o 7X (fora do catálogo) trazia R$ 378 mil,
    que não pode ser lido como preço do X (tabela R$ 298 mil).
- **Colunas novas em `dealer_ads`** (aditivas, nullable, migração no
  `init_db` no padrão das anteriores): `preco_anunciado`, `preco_de`,
  `parcela_anunciada`, `prazo_parcelas`, `taxa_zero`, `bonus_rs`,
  `ipva_gratis`, `emplac_gratis`, `preco_confianca`,
  `valores_extraidos`. O `store_ads` já grava a extração na coleta.
- **`local_inferido`** (mesma leva, pedido do Breno): preço e condição
  variam por concessionária e por região, então cada anúncio guarda o
  local **inferido** — cidade/UF lidos do nome da página anunciante
  ("Zeekr Center Goiânia", "Fiat Sinal BH") ou do texto, contra a base
  IBGE de municípios. É inferência, nunca fato verificado: sem local
  legível, fica NULL ("sem local identificado"). Função pura
  `offers.infer_local`, conservadora (nome de cidade de uma palavra só
  casa quando é capital ou palavra longa e incomum).
- **`POST /api/admin/dealer-ads/extract`** — backfill idempotente:
  re-roda a extração sobre todos os anúncios guardados e devolve
  `{processed, com_preco, com_parcela, com_condicoes}`. É o que dá os
  campos novos à base da varredura 1 (2026-12-06).
- `GET /api/admin/dealer-ads` passa a incluir os campos de oferta nos
  anúncios recentes.
- Testes: `tests/test_dealer_offers.py` (extração pura com textos em
  formato real + storage + backfill + endpoint).

## Relatório de divergências

A comparação anúncio × app (preço anunciado confiante × faixa de tabela
do modelo no catálogo; taxa zero/bônus/IPVA como divergência de condição,
porque o app mostra tabela + financiamento a taxa de mercado) sai em
`~/workspace/carro-certo/divergencias-anuncios.md`, gerado a cada
varredura nova a partir da base em produção.
