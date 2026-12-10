# Rodada 30 — Cabe no bolso, menos palavras, letras maiores

Ajustes pedidos por Breno em 2026-12-10 depois de testar a rodada 29 no
celular e enviar a captura da tela inicial. Ele pediu três coisas: trocar
o título, aumentar as letras dos quatro quadrantes — pequenas demais
para muitas pessoas — e reduzir a quantidade de palavras para abrir
espaço para a tipografia maior. Commit de código: `55763ba`. Mudança
somente no cliente (`web/index.html`); API, nota, ordem, âncoras e
avaliação não foram tocados.

## Cópia entregue

O título é exatamente o que Breno escreveu, com a exclamação dele:

> **O carro novo que cabe na sua vida e no seu bolso!**

A abertura ficou:

> Compare pelo custo real, com só 3 respostas. O resto você refina depois.

E os quatro quadrantes, na mesma grade 2×2 da rodada 29:

- **Custo mensal completo** — Parcela + seguro + IPVA + combustível.
- **Comprar ou assinar** — Lado a lado, sem achismo.
- **Preço da montadora** — Tabela oficial. Ofertas quando houver.
- **Seu usado no mercado** — Valor por anúncios reais.

Todas as afirmações continuam verdadeiras: o custo mensal soma os quatro
itens; comprar e assinar são comparados lado a lado; o preço-base é a
tabela oficial, com oferta anunciada só quando existe uma qualificada; e
a avaliação do usado nasce de anúncios reais. Nenhuma contagem foi
inventada. O título e as frases longas da rodada 29 não renderizam mais
em lugar nenhum da página — os testes procuram a cópia antiga inteira,
não só o fragmento "no seu mês".

## Tipografia

Medida na CSS entregue (raiz do navegador em 16 px):

| Elemento | Rodada 29 | Rodada 30 |
| --- | --- | --- |
| Título do quadrante — desktop | 17,3 px | **19,2 px** (`1.2rem`, entrelinha 1.08) |
| Corpo do quadrante — desktop | 13,8 px | **16 px** (`1rem`, entrelinha 1.2) |
| Título do quadrante — celular | 15,7 px | **18,4 px** (`1.15rem`, entrelinha 1.05) |
| Corpo do quadrante — celular | 12,8 px | **16 px** (`1rem`, entrelinha 1.15) |

O corpo cumpre o piso de 16 px equivalentes no celular e no desktop, e
os títulos ficam proporcionalmente maiores (20% no desktop, 15% no
celular). A cópia mais curta paga o aumento: no celular, o preenchimento
interno de cada quadrante cai de 9 px para 7 px na vertical, o respiro
título/corpo de 2 px para 1 px e as entrelinhas apertam — a faixa 2×2
não fica mais alta que a da rodada 29 e a primeira pergunta continua
alcançável sem rolagem longa. Os testes analisam a CSS entregue com
expressões regulares e conferem os pisos numericamente, em vez de
confiar em comentários.

## Verificação

- **Testes da tela**: `tests/test_round29.py` estendido (7 testes em
  node, executando as funções da própria página): título exato, abertura
  e quadrantes novos presentes, cópia antiga ausente de toda a página e
  pisos de tipografia conferidos na CSS. Todos os testes da rodada 29
  (início novo/parcial/completo, pré-preenchimento, cromo honesto)
  continuam valendo sem alteração de comportamento.
- **Suite local completa**: **820 verdes, 25 pulados**.
- **Suite viva**: **25/25 antes do push e 25/25 depois do deploy**.
- **Pré-deploy**: nenhuma coleta ou varredura em andamento — usados e
  0 km com última corrida `ok` e finalizada, varredura de
  concessionárias `ok` e finalizada em 2026-12-08.
- **Gate de integridade (duro)**: captura pós-deploy das 18 personas + 5
  sondas + 16 valuations e diff profundo contra `rodada28_raw/` —
  **39 arquivos, passou limpo**: nenhuma diferença fora `updated_at`;
  #1 (id+nota), top-3, âncora, carro do plano e valuations idênticos.
- **Produção conferida**: página servida já com o título novo, a
  abertura curta e a CSS de 16 px; `/api/health` ok. Árvore remota
  verificada no push com **0 `secrets.json`**.
- Personas não foram pontuadas: é ajuste de cópia e tipografia, e o gate
  prova que o ranking não se moveu.
