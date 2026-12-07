# Rodada 19 — resumo

Data: 2026-12-07. Lista: os 6 itens do relatório `rodada-18.md` (seção
"Para a rodada 19"), aprovados por Breno um a um no chat — o item 6 com a
decisão explícita dele: *"podemos deixar o mais próximo de 240 mil como #1
e dar destaque para 'Super oferta' se 140 mil"*. A execução aguardou a
regra da concessionária mais próxima pousar (mesmos arquivos); a regra da
rede e os dados de lojas **não foram tocados**.

## Resultado por item

| Item | Status | Commit |
|---|---|---|
| 1. Rafael: display (não cabe em nenhum prazo + contexto do nº 1) | FEITO — só exibição, nenhuma nota ou ordem muda | `968a5b4` |
| 2. Lucas: assinatura do 208 (dado oficial ou rótulo de estimativa) | FEITO — recaptura + importação; sem oficial para o 208, o cartão rotula a estimativa | `968a5b4`, `74dc3cb` |
| 3. Botão "Cabe no bolso" | FEITO — dispara para o Rafael ao vivo (2 sugestões que cabem); não aparece para o Lucas | `968a5b4` |
| 4. Renata: preferência declarada como campo do perfil | FEITO — wizard → `p.preferencia` → simulate; ancora pelo perfil sozinho; caminho do carro escolhido intacto | `968a5b4` |
| 5. João: explicação da versão de entrada na âncora | FEITO — só exibição | `968a5b4` |
| 6. Paulo: regra de faixa (o mais próximo de R$ 240 mil lidera; o de R$ 140 mil vira Super oferta) | FEITO — ao vivo dispara **só para o Paulo** entre as 18 personas | `968a5b4` |

## Item 1 — Rafael (display)

- `nao_cabe` (em `pricing.recommend`): o cartão de qualquer carro que não
  cabe em **nenhum** prazo no limite do comprador carrega a linha — a
  condição exata é limite declarado + algo a financiar + `prazo_cabe`
  nulo. Ao vivo, no Tracker dele: *"Não cabe em nenhum prazo no seu limite
  de R$ 2.200: nem em 72x, a parcela seria R$ 2.232."*
- `orc_contexto`: quando um corte de bolso (despesa mensal × renda,
  parcela no limite, prazo maior) segura a nota do nº 1 **e** ele cabe em
  algum prazo, o cartão do nº 1 diz que ele é o melhor que cabe no bolso.
  Ao vivo, no Onix Turbo AT (70): *"…72x de R$ 2.057, dentro do seu limite
  de R$ 2.200. A nota pesa o aperto no orçamento, não a qualidade do
  carro."* O corte de teto de preço fica fora de propósito (o
  `orc_explicacao` já cobre esse caso) e uma entrada de 0 pontos (rodada
  18, item 9) não conta — o nº 1 do Anderson não ganha a linha.

## Item 2 — Lucas (assinatura)

- Recaptura de 07/12/2026 (`scripts/collect_subscriptions.py`): Unidas
  Livre com os mesmos 23 modelos — **nenhum Peugeot** — e VW Sign&Drive
  com 12 linhas. Para o 208 (e C3, Mobi) **não existe cotação oficial** em
  nenhuma das duas fontes; nada foi inventado.
- Importação em produção pelo caminho existente
  (`POST /api/admin/subscriptions/import`): **33 importadas**, 2
  rejeitadas (BYD Atto 2 e Hyundai i20, fora do catálogo — as mesmas de
  06/12). Mudanças de preço: Taos Highline VW R$ 4.529 → R$ 4.279.
  `data/subscription_prices_new.csv` atualizado no commit `74dc3cb`.
- Rótulo: sem preço oficial, o bloco de assinatura dos top 6 ganha
  `estimativa_mensalidade` (preço nacional × `ESTIMATE_RATE` — a mesma
  fórmula de `subscribe.options()`) e o cartão mostra *"estimativa de
  R$ 2.256/mês (sem cotação oficial) — compensa até R$ 2.266/mês"* (208
  Active do Lucas, 5º). Com oficial, nada muda (HB20 dele: Unidas
  R$ 2.097,99/mês).

## Item 3 — Cabe no bolso

- Gatilho: entre os **3 primeiros modelos distintos** do ranking (a lista
  curta que a página mostra primeiro), menos de 3 são do tipo pedido **e**
  cabem na parcela em algum prazo. Contar a lista inteira não separa
  ninguém (19–28 carros cabem em algum lugar dela para Rafael e Lucas);
  a janela do pódio separa: Rafael conta 2 ao vivo, Lucas conta 3.
- Sugestões: outros tipos de carroceria que cabem (prazo no cartão),
  ordem do ranking, no máximo 3, um por modelo. Requisitos duros nunca
  violados: lugares (e 7 lugares), elegibilidade PcD no caminho PcD,
  combustível declarado, câmbio automático quando pedido, picape só para
  comprador de trabalho que pediu picape; versão de frota/PcD nunca é
  sugerida a comprador de varejo.
- Ao vivo (Rafael): **Onix Plus LT** (sedã, 72x de R$ 2.105) e **HB20S
  Comfort** (sedã, 60x de R$ 2.003); o Onix Plus 1.0 MT é excluído pelo
  câmbio automático que ele pediu. Lucas: seção ausente.
- Nota do fixture local: com as taxas offline do fixture, nenhum carro de
  outro tipo cabe nos R$ 2.200 do Rafael localmente (o sedã mais barato
  fica em R$ 2.593 em 72x), então a seção fica corretamente escondida lá —
  um botão sem nenhuma sugestão que caiba mentiria. A lógica
  (gatilho + filtros) está travada em `tests/test_round19.py` com recs
  fabricados; o comportamento ao vivo, em `tests/test_live_anchor.py`.

## Item 4 — Renata (preferência no perfil)

- `p.preferencia` ancora com o mesmo peso do carro escolhido (+40), com o
  motivo *"É o carro que você tem em mente — você o declarou no seu
  perfil."* Se os dois campos nomeiam o mesmo carro, não conta em dobro;
  se nomeiam carros diferentes, cada um compete com seus +40. A exceção da
  regra de versão (nunca sobrepor um carro nomeado) vale também para a
  preferência.
- Wizard: seletor "Tem algum modelo em mente? (opcional)" no passo do
  perfil, alimentado pelo novo `GET /api/catalogo` (as 187 versões).
- Ao vivo: a Renata ancora a **Spin Premier pelo payload do perfil
  sozinho** (`car=None`); o Tiggo 8 Pro segue nº 1 e primeira alternativa.
  O caminho do carro escolhido continua idêntico (prova local na fixture
  `__renata_chosen__` e prova ao vivo em `tests/test_live_anchor.py`).
  Expectativas da suíte dourada atualizadas deliberadamente (o teste
  `test_renata_anchor_is_the_spin_she_chose` virou
  `test_renata_anchor_is_the_spin_she_declared`).

## Item 5 — João (âncora)

- Quando a regra de versão (rodada 18, item 2) mostra a versão de entrada
  e uma versão irmã empatada na âncora pontua igual ou mais, o cartão da
  âncora ganha `versao_explicacao`. Ao vivo: *"Mostramos a versão de
  entrada (SR 2.8 Diesel 4x4): é a versão que você compraria na troca. As
  outras versões do mesmo modelo estão no ranking, cada uma com a sua
  nota — a âncora é a sua versão, não a de maior nota."* Se a entrada é
  estritamente a melhor das empatadas, não há o que explicar e a linha
  não aparece.

## Item 6 — Paulo (regra de faixa)

Calibração (a guarda que o Breno pediu — o lift da Hilux da rodada 16
virou 12 dos 18 nº 1 e foi rejeitado):

- Dispara só com o nº 1 a **≤ 65%** do orçamento **declarado no payload
  bruto** (o default neutro de R$ 150 mil de um campo não respondido nunca
  dispara). Paulo: 58%. O próximo, Ricardo, está a 75% (R$ 223.790 de
  R$ 300 mil) e **não** dispara; os demais estão a 72%+.
- O nº 1 **nunca** é rebaixado quando é a própria âncora do comprador:
  o King GL do Marcos está a 57% do teto dele, mas é a âncora da
  preferência declarada — promover outro carro por cima brigaria com a
  preferência que a âncora existe para honrar.
- Quem lidera é a **melhor nota dentro da faixa [80%, 105%]** do
  orçamento, entre os carros dentro do perfil (desempate: preço mais
  perto do teto, depois a ordem do ranking) — não a proximidade crua de
  preço. Ao vivo, o Corolla Cross XRX Hybrid (83, R$ 223.790 = 93% do
  teto) vence; o Kicks Platinum e o T-Cross Highline (84) ficam 1 ponto à
  frente mas **abaixo** da borda de 80% (R$ 192 mil) — é a borda que faz o
  vencedor ser "o mais próximo de 240 mil" nas palavras do Breno.
- O antigo nº 1 ganha `super_oferta` com a economia mensal e o selo no
  cartão; o promovido ganha o selo "Na faixa do seu orçamento".
- **Verificação ao vivo nas 18 personas: a regra dispara SÓ para o
  Paulo.** Nº 1 novo: Corolla Cross XRX Hybrid (R$ 223.790, 83); Tiggo 7
  Sport em 2º como Super oferta, **R$ 859/mês a menos** para ter. No
  fixture local o vencedor da faixa é o Corolla Cross XRE (as medianas
  sintéticas pontuam o XRE acima) — pinado em `LOCAL_NUMBER_ONE`.
- Um teste antigo da rodada 14 (`test_displayed_score_orders_the_list`)
  afirmava ordenação por nota para um comprador sintético de teto
  R$ 200 mil cujo nº 1 custa R$ 119.990 (60% do teto): é um caso genuíno
  de faixa e a regra dispara para ele também (promove o HR-V EX,
  R$ 166.400). O teste foi atualizado com a exceção documentada, como o
  da suíte dourada para o Paulo — a invariante passa a valer da 2ª
  posição em diante quando a regra dispara.

## Suíte e heads

- Suíte completa (`tests/`, sem o arquivo live): **617 testes passando,
  0 falhas** — incluindo a suíte dourada (173) e os 12 testes novos de
  `tests/test_round19.py`. Antes do push do código, a golden (173) e os
  unitários novos (12) já passavam; a suíte completa foi rodada de novo
  depois do push e apontou um único ajuste, o teste da rodada 14 acima,
  corrigido e incluído no commit deste documento.
- Ao vivo (`tests/test_live_anchor.py`, `CARROCERTO_LIVE=1`): **8/8** —
  João (âncora SR + explicação), Renata (perfil sozinho + caminho do
  carro escolhido), Anderson (âncora e nota da rodada 18 intactas),
  Rafael (não cabe + contexto + Cabe no bolso), Lucas (sem botão + 208
  com estimativa rotulada), Paulo (faixa + Super oferta) e Ricardo (não
  dispara).
- Heads: código `968a5b4`, dados `74dc3cb`; a atualização do teste da
  rodada 14 e este documento vão no commit seguinte. Árvore remota
  conferida: 0 ocorrências de `secrets.json`.

## O que continua aberto

- O teste de personas da rodada 19 roda separadamente (agente principal).
- Fora de escopo, como definido: cobertura de lojas Chevrolet (bloqueio
  Akamai — precisa de navegador ao vivo) e o conflito de definição da
  Renault (227 pontos no localizador × ~300 da ABRARE).
