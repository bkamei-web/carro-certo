# Rodada 22 — "carro escolhido" só por escolha deliberada, nota com "/100" e sugestão de entrada

Data: 2026-12-08. Reportado pelo Breno testando no celular: num formulário
que abriu em branco (v6), o resultado abriu com a âncora "O carro que você
veio buscar — Você escolheu este carro." sobre um Renault Kwid Techno
(R$ 75.990, nota 9) — um carro que ele nunca escolheu, numa busca de
R$ 200 mil em BH para 3–4 pessoas. A investigação somente-leitura
(`~/workspace/carro-certo/probe_kwid/`) provou que o celular dele enviou
`car: rn-kwid-techno` no payload; a causa era da página, não do servidor.
Os quatro itens foram aprovados pelo Breno em 2026-12-08.

## Causa (itens 1 e 2)

- **Coroação automática:** ao fim de TODA simulação com sucesso a página
  fazia `S.car = R.state.car; save();`, e o `state.car` do servidor é "o
  `car` do payload, ou o `recs[0]`". O wizard re-simula sozinho durante o
  preenchimento (toques em chips, abertura da página): uma simulação
  intermediária, com o formulário pela metade, coroava o #1 dela como
  "carro escolhido", persistia no `localStorage`, e a simulação final
  apresentava esse carro como escolha deliberada — a âncora
  "Você escolheu este carro." (`app/main.py`, `_anchor`) só dispara a
  partir do campo `car` do payload.
- **"Ver" marcava escolha:** o handler de `data-pick` gravava `S.car` para
  botões rotulados tanto "Escolher" quanto "Ver este/Ver o X" (blocos
  destravar, segurança, melhor assinatura, alternativas, parcela).
- A nota "9" era genuína: 9/100 (cortes −25 por não ser eletrificado, −20
  câmbio manual × automático declarado, −1 categoria muito abaixo do teto,
  −1 segurança fraca). O problema era a exibição sem escala, que lê como
  "9 de 10".

## O que mudou

### Item 1 — "carro do plano" ≠ "carro escolhido" (correção de raiz)

- A página passa a ter dois campos: `S.car` é **só** uma escolha deliberada
  (toque em "Escolher", ou o fluxo de preferência declarada) e é o único
  enviado como âncora; `S.planoCar` é o carro cujo plano está na tela —
  `simulate()` o alimenta de `R.state.car` como antes, e "Ver" o define.
  Simulações intermediárias/automáticas, a simulação de abertura e os
  re-simulados por chip nunca criam nem alteram a escolha.
- `payloadState()` envia `{p, car: S.car, planoCar: S.planoCar, u, f, c}`.
- **Servidor (mudança mínima, estritamente necessária):** a etapa do plano
  só renderiza dados calculados pelo servidor para `R.car`, então "Ver"
  precisa que o servidor detalhe o plano do carro visto. A linha de seleção
  do carro do plano virou
  `car_by_id(st.planoCar) or car_by_id(st.car) or car_by_id(recs[0])`, e o
  `DEFAULT_STATE` ganhou `"planoCar": None`. O `_anchor` continua lendo
  **só** o `car` cru do request: sem `planoCar` no payload, o comportamento
  é byte-idêntico ao da rodada 21 (os testes vivos de âncora das rodadas
  19/21 passam sem alteração).
- **Migração dos estados salvos:** estados v6 gravados pela página antiga
  podem carregar um `S.car` "grudento" que ninguém escolheu — e não há como
  distingui-lo de uma escolha real. Na carga, qualquer `S.car` salvo é
  rebaixado para `S.planoCar` e a escolha começa vazia
  (`if(S.car){S.planoCar=S.car;S.car=null;save();}`). A chave de storage
  **não** foi trocada (sem novo reset para todo mundo); só um toque novo em
  "Escolher" volta a preencher `S.car`.
- `pickTop` continua incluindo à força o âncora `p.preferencia` e passou a
  incluir também o carro escolhido e o carro do plano entre os cards
  visíveis (só exibição).

### Item 2 — "Ver" só olha

- Cinco templates viraram `data-view`: alternativas ("Ver este"), destravar
  ("Ver o X"), chamada de segurança ("Ver o X"), alternativas do card da
  âncora ("Ver este") e bloco da parcela ("Ver o X").
- `data-pick` restou **apenas** nos dois botões "Escolher" (card do ranking
  e tabela completa). `pickCar(id)` marca escolha + plano; `viewCar(id)`
  marca só o plano, com a mesma navegação/resets do handler antigo — e
  nunca toca em `S.car`, nem mesmo depois de uma escolha já feita.

### Item 3 — nota sempre com a escala

Toda nota renderizada passou a mostrar "/100": card do ranking e sugestões
"Cabe no bolso" (`nota<span class="de100">/100</span>`, incluindo a
`nota_exibida` da rodada 20), explicação (nota de prioridade e nota final),
bloco de alternativas, tabela completa e comparação de versões. O número e
o `fit_label` não mudaram — só a escala ficou visível, para uma nota 9
nunca mais ler como "9 de 10".

### Item 4 — sugestão de entrada na hora de digitar (ideia do Breno)

Quando o comprador informa a parcela máxima (`p.parcMax`) e deixa a
entrada (`p.cash`) vazia, a etapa Orçamento sugere uma entrada:

- **Preço de referência:** o teto/orçamento (`p.orc`) se informado; senão o
  preço do carro escolhido ou da preferência declarada (via `R.recs` — o
  `/api/catalogo` não tem preço); sem nenhum dos dois, **não há sugestão**
  (nunca se inventa um preço).
- **Conta:** `entrada = preço − parcela × ann_pv(taxa, n)` — o mesmo fator
  de valor presente que o `fin_options` usa para precificar o plano, com a
  taxa de referência do app (`rates.base_rate`: referência varejo 0 km
  publicada, senão a média de mercado do Banco Central) e o prazo que o
  comprador escolheu no passo de financiamento (ou o padrão de 48x). É a
  contraparte, na hora da digitação, da matemática de entrada extra do
  destravar: as mesmas convenções de taxa e prazo.
- **Endpoint:** `GET /api/entrada-sugerida?preco=&parcela=&prazo=` devolve
  `{entrada, preco, parcela, prazo, taxa}`; sem preço ou sem parcela,
  `entrada: null`. A função pura é `pricing.entrada_sugerida(...)`.
- **Apresentação:** texto rotulado como estimativa — "Estimativa: com
  parcela de R$ X em Nx, para um carro de R$ Y, a entrada fica em torno de
  R$ Z." — com o botão "Usar R$ Z de entrada", que preenche o campo (o
  comprador pode editar depois). Bordas: entrada ≤ 0 → "cabe financiado por
  inteiro — você não precisa de entrada"; entrada ≥ preço → "praticamente o
  preço todo… aumente a parcela ou o prazo". A sugestão **nunca** preenche
  sozinha e nunca vira valor de payload sem o toque em "Usar" ou uma
  entrada digitada (0 digitado conta como informado e suprime a sugestão).

## Testes

- Novos: `tests/test_round22.py` (12 testes) — semântica do `planoCar` no
  servidor via TestClient (detalha o plano sem ancorar e sem o +40; o
  `car` deliberado ancora exatamente como antes; `planoCar` não rouba a
  âncora de um `car` deliberado); matemática da entrada (pino da fórmula,
  concordância exata com o `loan()` do `fin_options` e com a parcela-alvo a
  menos do gross-up de IOF/tarifas, bordas ≤ 0 e ≥ preço, ausência sem
  referência); endpoint com a taxa fixada; e testes de página em node com o
  código da própria página — o cenário do Kwid do Breno (estado em branco →
  simulação intermediária com o Kwid no topo → o payload final **não**
  carrega escolhido nenhum, só o carro do plano), `pickCar`/`viewCar`, a
  migração do estado salvo, DEF/EXEMPLO com `planoCar`, e as invariantes
  estáticas (2× `data-pick`, 5× `data-view`, "/100" nos caminhos de render).
- Novo teste vivo em `tests/test_live_anchor.py`:
  `test_live_plano_car_nao_ancora_mas_o_escolhido_sim` (só pode passar
  depois do deploy — antes dele, o servidor em produção ignora `planoCar`).
- Suíte completa local antes do push: **655 passed, 15 skipped** (os 15
  pulados são a suíte viva sem `CARROCERTO_LIVE=1`) — 643 da rodada 21 +
  os 12 testes novos desta rodada, incluindo a suíte golden.
- Suíte viva antes do push: 14/15 — os 14 testes das rodadas anteriores
  verdes; a única falha é o teste novo de `planoCar`, que por desenho só
  passa com o código novo no ar (em produção, `car.id` ainda era o #1 do
  ranking, `byd-dolphinmini-gs`).

## Verificação pós-deploy (2026-12-08)

- Push: commit `03241fb` sobre `3884aab`; árvore remota com 195 entradas e
  **0 `secrets.json`**.
- `/api/health`: 200, 59.649 anúncios, `synthetic_share` 0.
- Página servida contém `carrocerto.v6`, `payloadState`, `planoCar`,
  exatamente 5× `data-view`, o span `/100`, a fiação de `entrada-sugerida`
  e a linha de migração `S.planoCar=S.car`.
- Probes com curl (payloads da investigação, `probe_kwid/`):
  - **A** (sem `car`): idêntico à resposta pré-rodada-22 — plano e âncora
    no Dolphin Mini GS pelo sinal de combustível, #1 e nota inalterados.
  - **B** (`car: rn-kwid-techno`): âncora no Kwid com o motivo exato
    "Você escolheu este carro." — o caminho deliberado não mudou.
  - **C** (`planoCar: rn-kwid-techno`, sem `car`): o plano é detalhado
    para o Kwid (`car.id` = Kwid), a âncora continua no Dolphin Mini GS
    (nada de "você escolheu") e a nota do Kwid é a mesma com e sem
    `planoCar` (10) — sem o +40 de escolhido.
- `GET /api/entrada-sugerida?preco=200000&parcela=3000` →
  `entrada` R$ 107.416,36, `prazo` 48, `taxa` 1,97 — exatamente
  200.000 − 3.000 × ann_pv(1,97%, 48).
- Suíte viva completa pós-deploy: **15/15** (os 14 das rodadas anteriores
  + o novo do `planoCar`).
