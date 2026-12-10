# Rodada 29 — A tela inicial explica e pergunta

Aprovada por Breno em 2026-12-10 depois de ele encontrar, no celular, a
landing clássica sem nenhum input: título, três promessas e dois botões,
com a cópia vencida "Responda 4 perguntas". A condição dele foi explícita:
**"a tela inicial precisa de alguma info sobre o app"**. Commit de código:
`f5f943e`. Mudança somente no cliente (`web/index.html`); API, nota,
ordem, âncoras e avaliação não foram tocados.

## O que é a primeira tela agora

O passo inicial renderiza **sempre** a entrada rápida — perfil novo,
parcial ou completo. `oLand()` foi removida, não apenas escondida: a
landing sem input, o CTA primário "Começar" e a frase das 4 perguntas não
existem mais na página.

Sob o título **"O carro novo que cabe na sua vida e no seu mês."**, a
abertura diz:

> Compare carros novos pelo custo real e comece com só 3 respostas. O
> resto você refina depois, se quiser — cada resposta melhora o ranking.

Logo abaixo, antes da primeira pergunta, uma faixa compacta 2×2 explica
o app com esta cópia exata:

- **Custo mensal completo** — Parcela, seguro, IPVA e combustível em um
  número.
- **Comprar ou assinar** — Os dois caminhos lado a lado, para comparar
  sem achismo.
- **Preço da montadora** — Tabela oficial e, quando houver, ofertas
  anunciadas por concessionárias.
- **Seu usado no mercado** — Avaliação a partir de anúncios reais de
  carros como o seu.

Não há contagens inventadas nem promessa de oferta para todo modelo: a
oferta é "quando houver". No celular, a faixa continua 2×2, o respiro do
topo cai de `10vh` para 10 px e título, abertura e espaçamentos encolhem;
a explicação vende sem empurrar o formulário para depois de uma longa
rolagem.

Depois vêm as mesmas 3 perguntas da rodada 28 — orçamento, tipo de carro
e cidade —, o opcional "Já tem um carro em mente?", **"Ver meus carros"**,
**"Prefiro responder o formulário completo"** e **"Ver um exemplo
pronto"**.

## Perfil salvo: respostas de volta, sem fingimento

Os chips agora são derivados do perfil, não de metadados velhos da UI:

- uma faixa de orçamento só acende quando `p.orc` é exatamente o valor
  dela; outro valor positivo aparece no campo exato, sem nenhum chip de
  faixa fingindo representá-lo;
- "Acima de R$ 350 mil", que não tem valor numérico no perfil, continua
  guardado como escolha explícita;
- uma família de carroceria declarada acende o chip correspondente
  (inclusive uma seleção mais estreita do formulário completo, como SUV
  médio); "Sem preferência" explícito continua explícito;
- uma seleção mista do formulário completo, como SUV + hatch, **não é
  achatada** num chip único que o comprador nunca escolheu — o estado é
  preservado se ele simplesmente seguir;
- UF, cidade e carro em mente voltam preenchidos pelos campos salvos.

Quem estava num passo posterior continua exatamente nele ao recarregar.
A rodada muda o que o início é; não puxa ninguém de volta para ele nem
liga refino de surpresa em resultados do formulário completo.

## Cromo honesto nos resultados

O selo **"Ranking inicial — com 3 respostas"** e o medidor **"Perfil X%
completo"** só aparecem enquanto uma pergunta de refino está realmente em
aberto e sendo perguntada.

- Perfil salvo completo, mesmo sem nenhum metadado da rodada 28, passa
  por "Ver meus carros" e vê resultados limpos: sem selo inicial, sem
  medidor e sem cartão de refino.
- Perfil parcial recebe selo, medidor e somente as perguntas que faltam,
  uma por vez, na ordem da rodada 28: troca → entrada/parcela →
  lugares/câmbio → uso → renda.
- Se todas as perguntas restantes forem dispensadas, sobra apenas a barra
  fina "Continue refinando"; o ranking não continua sendo chamado de
  inicial e nenhum medidor fica cobrando respostas.
- Ao completar a última pergunta, o refresh remove o bloco de refino em
  vez de deixar um nó velho na tela.
- As regras das rodadas 26–27 continuam por construção: campo não
  respondido não gera afirmação sobre renda, limite ou teto.

## Verificação

- **Testes novos**: `tests/test_round29.py` (7), executando em node as
  funções da própria página: início novo com a explicação antes da
  primeira pergunta; perfil parcial salvo pré-preenchido a partir do
  perfil mesmo com metadados de chip deliberadamente velhos; faixa exata,
  valor exato, "acima", sem preferência e carroceria mista; passo
  posterior preservado; perfil completo sem selo/medidor/refino; parcial
  só com as perguntas faltantes na ordem; dispensas sem cromo inicial;
  landing/cópia aposentadas e layout compacto fixados.
- **Suite local completa**: **820 verdes, 25 pulados** (813 da rodada 28
  + 7 novos).
- **Suite viva**: **25/25 antes do push e 25/25 depois do deploy**.
- **Pré-deploy**: nenhuma coleta ou varredura em andamento — usados e
  0 km com última corrida `ok` e finalizada, varredura de concessionárias
  `ok` e finalizada em 2026-12-08.
- **Gate de integridade (duro)**: captura pós-deploy das 18 personas + 5
  sondas + 16 valuations e diff profundo contra `rodada28_raw/` —
  **39 arquivos, passou limpo**: nenhuma diferença fora `updated_at`;
  #1 (id+nota), top-3, âncora, carro do plano e valuations idênticos.
- **Produção conferida**: página servida com a faixa `appinfo`, sem
  `oLand`, e `/api/health` ok. Árvore remota verificada no push com
  **0 `secrets.json`**.
- Personas não foram pontuadas: é mudança de UX, e o gate prova que o
  ranking não se moveu.
