# Rodada 41 — Plano ancorado na troca (D1) e fator de realização ×0,95 no particular (D2)

**Data:** 2026-12-23 · **Autorização:** Breno aprovou o pacote como
recomendado pelo Agente Breno, com ajustes (23/12/2026): *"Aprovo como
recomendado, com ajustes. E o particular deveria aparecer por
transparência. Vale sim para o motor inteiro"*. Origem:
`avaliacao-pacote-plano-troca-realizacao-2026-12-23.md` (vereditos
"aprovaria com ajustes" para as duas decisões + medição de impacto por
persona na API de produção). Escopo: motor inteiro (wizard web e agente
WhatsApp compartilham simulate/valuation). Nenhuma coleta, sweep,
integração de terceiros ou decisão de negócio foi tocada. A execução
parou no gate de integridade, antes do push, e o relatório de diffs foi
apresentado ao Breno nos moldes da Rodada 37; **Breno autorizou o push
em 2026-12-23** ("Sim", 09:35), incluindo o item de higiene que o gate
registrou: `secrets.json` entra no `.gitignore` neste mesmo push.

**Heads:** backup `caeac40` (tag `backup-2026-12-23-caeac40`) → código
`1501eb8` → docs (este commit).

## As decisões (Breno, 2026-12-23)

- **D1 — o plano ancora na troca.** Entrada, saldo, parcelas, `prazo_cabe`,
  texto `nao_cabe` e julgamentos de enquadramento do `/api/simulate`
  derivam do **valor de troca** (canal `dealer_tradein`, líquido, após
  débitos) quando há usado na troca — não mais do canal recomendado da
  avaliação (que, na prática, era o líquido a particular). Motivo: o plano
  é a promessa que vira o snapshot da reserva e o dossiê da loja; "caber"
  só via venda particular prometia o que a transação na loja não entrega.
- **D2 — realização no particular.** O canal `private_sale` da avaliação
  (caminho da mediana, o de produção) ganha **fator de realização ×0,95**
  sobre a mediana de anúncios: a mediana continua sendo a referência de
  anúncio exibida (`market_value`/`ads_median`/`asking_private`
  inalterados); o valor do canal vira **estimativa de fechamento**,
  rotulada como tal. Calibração: estudo FIPE × banco do projeto
  (2026-12-06) — lado da transação ≈ −5% em média, 9 de 11 linhas abaixo
  da FIPE. **O fator NÃO é "alinhamento à FIPE"**: a FIPE continua
  display-only e nunca entra no cálculo. Canais de troca (×0,82) e compra
  instantânea (×0,79) inalterados (fatores sobre a mediana de anúncio).
- **Ajuste do Breno — transparência.** O cenário a particular aparece
  **sempre** que há troca, como cenário alternativo: líquido a particular
  (já com o ×0,95) e a consequência na parcela **no mesmo critério de
  prazo do plano** ("vendendo por conta própria, a parcela cai para X");
  nos casos à vista, a consequência equivalente nomeada (fecha à vista,
  com a sobra nomeada).

## Backup (antes de qualquer alteração)

- origin/main conferido em `caeac408` (código `eec83bba`) — não havia
  andado; árvore remota `4417662769d137aa269e113c670d970eeff04b9e`.
- Tag `backup-2026-12-23-caeac40` criada e verificada via API do GitHub.
- Arquivo local `backups/carro-certo-codigo-2026-12-23-caeac40.tar.gz`
  (223 arquivos + `MANIFEST.txt`), SHA-256
  `21e1e1c5f59f4e83e2d45ffc9c1d975cc1725f200a17905bf2acf486f24d9f62`.
- `secrets.json`: **0 ocorrências**, verificado de três formas (árvore
  recursiva remota via API, `git ls-files` de clone fresco, listagem do
  tar). Registrado em `backup-codigo.md`.

## Implementação

### `app/valuation/median.py` (D2)

- Nova constante `PRIVATE_REALIZATION_PRIOR = 0.95`, com comentário
  registrando a fonte da calibração (estudo FIPE × banco, 2026-12-06) e
  que não é alinhamento à FIPE.
- `ratios`: `private_sale` passa de `(1.0, "median")` para
  `(0.95, "prior")`; `market` passa a ser `asking_private` (a mediana),
  de modo que `market_value`/`ads_median`/`asking_private` seguem a
  mediana de anúncio e só o canal muda. `net = value − custos`;
  `low`/`high` do canal escalam pelo mesmo fator; `gap_private_vs_dealer`
  e `recommended` recalculam mecanicamente.
- Texto de `priors` reescrito sem contradição: o desconto de fechamento
  que o texto antigo admitia ("a venda costuma fechar um pouco abaixo do
  anunciado") sem aplicar vira o fator aplicado e declarado ("estimada em
  95% dessa mediana… desconto de fechamento de 5%, calibrado pelo estudo
  FIPE × banco de 2026-12-06").
- Vale para as bases `version` e `family` (o fator é do canal, não da
  base). Caminho `_offer_only` intocado (particular é `na` ali).
- **Não tocados de propósito:** `app/valuation/engine.py` (regressão —
  os canais vêm de `channel_ratios()` ajustado sobre transações fechadas,
  outro mecanismo) e `CHANNEL_PRIORS["private_sale"]=0.94` de
  `app/config.py` (prior ask→closed do próprio ajuste de regressão).

### `app/main.py` (D1 + cenário)

- `_trade_channel(used, st)`: sem escolha deliberada do comprador, o
  canal do plano passa de `used["recommended"]` para **`dealer_tradein`**
  (docstring registra a decisão). A escolha deliberada (botão "Usar no
  plano", qualquer canal, inclusive particular/instantânea) continua
  mandando — doutrina "quem escolhe é o comprador". O fallback de
  segurança para `recommended` (canal obsoleto) permanece. Os dois pontos
  de uso (estimativa pré-ranking `_trade_net` e `trade_net` do plano)
  passam pela mesma função: ranking, `prazo_cabe`, `nao_cabe`,
  financiamento, TCO, limites de assinatura e insights derivam da troca.
  `/api/orders` já forçava `dealer_tradein` com troca — inalterado.
- Caso com saldo devedor (tipo Anderson): o líquido da troca já sai da
  avaliação líquido de débitos; o plano ancora nele, como o Ramo B da
  spec do WhatsApp desenhava.
- Novo `finance.cenario_particular`, calculado no `simulate` quando há
  troca avaliada, a âncora não é o particular e o canal particular existe
  (avaliação só-ofertas não gera cenário — nenhum número inventado):
  `{liquido, diferenca_vs_troca, modalidade, prazo, parcela,
  fecha_a_vista, sobra_a_vista}`. A consequência usa `fin_options` com o
  líquido a particular e casa a opção de **mesmo id** da escolhida do
  plano (mesma modalidade e mesmo critério de prazo): plano financiado →
  `parcela` no mesmo prazo; plano à vista (ou o dinheiro particular
  fechando à vista) → `fecha_a_vista` com a sobra assinada nomeada
  (negativa = ainda falta, no caso "à vista completando").

### `app/agent.py` (WhatsApp)

- `_with_trade` passa a reutilizar `main._trade_channel` (fonte única da
  regra; de quebra, some o KeyError possível sobre avaliações sem valor).
- `t_simular` ganha `usado_entra_no_plano_como` (= `used.chosen`) e
  `vender_por_conta_propria` (o cenário em chaves pt-BR:
  `liquido_no_bolso`, `a_mais_que_na_troca`, `modalidade_do_plano`,
  `prazo_do_plano`, `parcela_cairia_para`, `fecharia_a_vista`,
  `sobra_se_a_vista`). A descrição da ferramenta `simular_pagamento_e_custos`
  declara a âncora na troca e instrui apresentar os dois números deixando
  claro que o plano usa a troca.

### `web/index.html`

- Novo helper `cenarioPartTxt(cp)` e a linha do cenário dentro do cartão
  **"Seu usado"** do plano, sempre que `finance.cenario_particular`
  existe: financiado — "Vendendo o usado por conta própria, ele renderia
  R$ L no bolso — R$ D a mais que na troca. Na mesma modalidade e prazo
  do plano, a parcela cairia para R$ P em Nx."; à vista — fecha à vista
  com a sobra nomeada (ou o que ainda faltaria). O resumo compartilhável
  (`resumoTxt`) ganha a cláusula do particular. O rótulo "Base:" do canal
  particular no caminho da mediana passa a "mediana dos anúncios reais,
  com desconto de fechamento (estimativa)". A chamada de fechamento segue
  `used.chosen` (agora a troca, por padrão). Regras de apresentação da
  Rodada 38 e semântica da Rodada 39 preservadas.

### `bolso_ef` e a referência T (Rodada 39) sob a nova âncora — declaração

`bolso_ef` de cada carro = parcela que o comprador pagaria de fato (menor
prazo que cabe no limite; senão 72x) + operação mensal estimada. Como a
parcela deriva da entrada, **a troca de âncora eleva o `bolso_ef` de
todos os carros** de quem tem troca (menos entrada → saldo maior →
parcela maior em cada prazo). A referência **T** (o `bolso_ef` do melhor
carro pré-regra que cabe na parcela) é congelada num passe prévio sobre a
**mesma** âncora nova — T também sobe. Consequências esperadas e
observadas no gate: (1) os alívios se redistribuem (carros cuja parcela
passa do limite mas cujo `bolso_ef ≤ T` seguem sem corte, com o motivo
nomeando a referência); (2) **qual corte de bolso domina pode inverter**
— o teto efetivo de preço também cai com a entrada menor, e um carro pode
cruzar a linha de 115% do teto, ligando o fator 0,25 do corte de preço
(caso medido: Corolla Cross XRX HEV do Eduardo, abaixo). Nada disso é
efeito colateral acidental: é a mesma regra da Rodada 39 operando sobre a
âncora que o Breno escolheu; o gate enumera cada ocorrência.

## Testes

**Novos — `tests/test_round41.py` (9 testes):**

- D2 na mediana, via `valuate_listings` e via endpoint HTTP (com
  `VALUATION_MODE=median`): base `family` (Toro: mediana R$ 117.000 →
  particular R$ 111.150 = ×0,95, ratio_source `prior`, líquido
  R$ 110.700; troca R$ 95.940 e instantânea R$ 92.430 inalterados;
  `market == ads_median == asking_private`) e base `version`
  (`version_level=intermediaria`, amostra só-Freedom: mediana R$ 122.000
  → particular R$ 115.900). Asserções relacionais dentro da mesma
  resposta; `priors` declara "95%" e "fechamento".
- D1 no simulate (payloads golden): Bianca ancora em `dealer_tradein`
  (antes `private_sale`), `trade_net` = líquido da troca e cenário com
  parcela no mesmo prazo; caso à vista construído (Bianca com caixa
  alto): cenário `fecha_a_vista`, sem parcela, e
  `sobra_cenario − sobra_plano == diferenca_vs_troca`; Anderson (débito
  de R$ 15.000): líquido da troca = valor − 15.000 e âncora nele; Rafael
  (sem troca): cenário `None`, `trade_net` 0; Bianca com escolha
  deliberada `canal=private_sale`: âncora fica no particular e o cenário
  some (não se duplica a âncora). Agente: `t_simular` da Bianca expõe
  `usado_entra_no_plano_como=dealer_tradein` e o cenário.
- Lição aplicada ao escrever os testes: desfechos de persona são
  sensíveis ao estado compartilhado da suíte — os testes novos afirmam
  **relações**, não desfechos absolutos de persona.

**Pins atualizados com o motivo registrado no próprio teste (5):**

1. `test_listings_valuation.py::test_channels_are_labelled_estimates` —
   `ratio_source` do particular: `"median"` → `"prior"` (D2).
2. `test_golden_personas.py::test_joao_ranger_top10_hilux_top15_and_freight`
   — pin "Hilux no top 15" aposentado (posição local ~140 sob D1);
   preservado o que a rodada deve garantir: Ranger no top 10, **âncora
   do João continua a Hilux SR**, frete presente.
3. `test_persona_fixes.py::test_order_with_trade_in_recomputes_payment`
   — a premissa inverteu: o plano já ancora na troca; o pedido confirma a
   âncora (entrada igual à do plano, `valor_liquido` = líquido da troca)
   em vez de mudá-la.
4. `test_round15_push_c.py::test_comprar_sp_joao` — a Ford sai das
   marcas do bloco `comprar_sp` (limitado à shortlist; a Ranger cai para
   9ª); pin estrutural no lugar do específico da Ford.
5. `test_round16_push_c.py::test_joao_economia_stays_pooled` — a
   comparação pooled (o objeto do teste) **não se move**; rank/nota exatos
   (13/65) viram a afirmação relacional da nova mecânica (corte dominante
   = parcela, nota < 65).
   `test_round16_push_c.py::test_eduardo_hybrids_not_buried_by_over_limit_cut`
   — a dominância inverte (ver gate); asserções reescritas para a
   mecânica pós-rodada, inclusive o rabo do teto: o XRX agora está
   **acima** de 115% do teto (o fator 0,25 passa a disparar para o
   Eduardo).

**Suíte completa (estado canônico, única medição válida):**

- Antes dos pins: **918 passed / 5 failed / 25 skipped** — as 5 falhas
  são exatamente os pins acima, todos rastreados à mecânica pretendida.
- Depois dos pins: **923 passed / 0 failed / 25 skipped** (914 da Rodada
  40 + 9 novos). Ambiente: venv local `~/workspace/carro-certo/venv`
  (o python do sistema está sem as dependências após reset da VM).

## Gate de integridade (replay local pré × pós, estado canônico)

Método: TestClient sobre o app local no ambiente canônico da suíte
(`CARROCERTO_SYNTHETIC=1`, `VALUATION_MODE=regression`), 18 personas +
5 sondas + avaliação de cada usado, capturas pré tomadas **antes** da
mudança de código e pós sobre **cópia byte a byte do mesmo banco** —
todo diff é atribuível ao código. São 112.086 diffs-folha em 39
arquivos, quase todos números derivados por carro (parcela estimada,
`bolso_ef`, textos de explicação de ~200 carros × 16 personas com
troca); abaixo, a enumeração por persona nos campos que importam.

**Limite de escopo do gate local (declarado):** o gate roda em modo
regressão, onde o D2 não se aplica (o fator é do caminho da mediana) —
por isso os arquivos `_valuation` têm **0 diffs**, como desenhado. O D2
fica pinado pelos testes de mediana nas duas bases (acima). O gate
cobre o efeito completo do D1 (planos, ranking, enquadramento).

### Resultado por persona (pré → pós)

| Persona/sonda | Canal do plano | trade_net | Plano (carro/opção) | #1 / âncora / carro-plano | Notas que mudaram | Cenário particular |
|---|---|---|---|---|---|---|
| anderson | troca → troca | 21.321 → 21.321 | Onix Turbo AT, cdc 48x R$ 2.765 (igual) | iguais | 0 | novo: parcela cairia p/ R$ 2.641 (48x) |
| bianca | particular → **troca** | 37.423 → 33.149 | Tracker, cdc 48x R$ 2.328 → 2.470 | iguais | 46 | R$ 2.328 (48x) |
| camila | particular → **troca** | 54.656 → 48.674 | Tracker, cdc 48x R$ 1.251 → 1.451 | iguais | 20 | R$ 1.251 (48x) |
| cicero (+sonda strada) | troca → troca | 26.524 → 26.524 | iguais | iguais | 0 | novo: R$ 2.438 / R$ 1.611 (48x) |
| eduardo | particular → **troca** | 47.497 → 43.122 | Jaecoo 5, cdc 48x R$ 2.492 → 2.638 | iguais | 14 | R$ 2.492 (48x) |
| fernanda (+sonda city) | particular → **troca** | 73.310 → 66.368 | City EX, cdc 48x R$ 909 → 1.141 | iguais | 6 | R$ 909 (48x) |
| irene | particular → **troca** | 63.807 → 56.686 | Toro Volcano, cdc 48x R$ 2.642 → 2.880 | iguais | 17 | R$ 2.642 (48x) |
| joao | particular → **troca** | 175.338 → 155.992 | Montana LT, à vista (igual) | #1 e âncora iguais; ver abaixo | 24 | à vista, sobra R$ 69.998 |
| jose | particular → **troca** | 85.088 → 76.027 | City EX: **à vista → cdc 48x R$ 151** (cabe) | iguais | 26 | fecharia à vista, sobra R$ 5.738 |
| josefa | troca → troca | 29.090 → 29.090 | Kwid Zen, cdc 48x R$ 1.207 (igual) | iguais | 0 | novo: R$ 1.084 (48x) |
| lucas | particular → **troca** | 37.423 → 33.149 | HB20 Comfort, cdc 48x R$ 1.197 → 1.340 | #1 igual; **top-3 troca #3** (abaixo) | 49 | R$ 1.197 (48x) |
| marcos | particular → **troca** | 81.233 → 73.044 | King GL, à vista (igual) | iguais | 5 | à vista, sobra R$ 12.293 |
| paulo | particular → **troca** | 120.196 → 107.746 | Corolla Cross XRE, à vista (igual) | iguais | 1 | à vista, sobra R$ 25.883 |
| rafael | — (sem troca) | 0 → 0 | idêntico | iguais | 0 | — |
| renata (+2 sondas) | particular → **troca** | 66.534 → 59.769 | Commander, cdc 48x R$ 4.154 → 4.379 | iguais | 7 | R$ 4.154 (48x) |
| ricardo | particular → **troca** | 111.546 → 99.543 | Corolla Cross XRX HEV, à vista (igual) | iguais | 0 | à vista, sobra R$ 61.423 |
| sonia | — (sem troca) | 0 → 0 | idêntico | iguais | 0 | — |
| valdir | particular → **troca** | 149.671 → 133.215 | Ranger XLS, à vista (igual) | iguais | 1 | à vista, sobra R$ 18.080 |

Invariantes globais: **nenhum #1 mudou** (id e nota), **nenhuma âncora
mudou**, **nenhum carro-plano mudou**; `eduardo_rs`: IPVA RS idêntico,
`trade_net` segue o Eduardo. Personas já ancoradas na troca no estado
local (anderson, cicero, josefa) têm o plano byte-idêntico — o único
diff é a linha nova do cenário. Sem troca (rafael, sonia): respostas
idênticas fora `updated_at`.

### Os dois movimentos grandes (atribuídos à mecânica do D1)

1. **João — Hilux SR: posição 13 → ~140, nota 65 → 29.** A entrada cai
   R$ 19.346 (gap particular × troca do usado dele). Antes, a parcela da
   Hilux cabia exatamente em 60x (R$ 3.000 = limite); depois, não cabe em
   prazo nenhum (48x estimada R$ 4.048; corte de parcela −43, dominante)
   e o teto efetivo cai junto (R$ 305.266). A Ranger XLS vai de 6ª para
   9ª (segue no top 10). A Hilux **continua na frente dele pela âncora**
   (carro de preferência declarada, inalterado) — é o caso local extremo
   do efeito que a avaliação previu para limites apertados (no envelope
   de produção o João alongava o prazo 36→60; no fixture local o mesmo
   empurrão passa do último prazo).
2. **Eduardo — Corolla Cross XRX HEV: posição 63 → 109, nota 30 → 19,
   com inversão do corte dominante.** Antes: corte de parcela dominante
   (−45) e corte de preço absorvido (0). Depois: teto R$ 196.771 →
   R$ 192.396 (entrada R$ 82.497 → R$ 78.122); o XRX (R$ 223.790) cruza
   115% do teto → fator 0,25 dispara → **corte de preço dominante (−57)**
   e corte de parcela absorvido (0, com a nota de soma única da Rodada
   16). É a interação D1 × Rodada 39 declarada acima, não um defeito:
   `bolso_ef` e T foram recalculados sobre a âncora nova em todos os
   carros.
3. **Lucas — top-3:** Onix LT (80) e Onix Base (79) trocam a 3ª posição
   (pós: Base 79 em 3º, LT 79 em 4º) — reordenação por 1 ponto entre
   carros cujas parcelas estimadas subiram com a âncora; #1 (HB20
   Comfort, 84) e #2 (Polo Track, 81) intactos.

### Comparação com o envelope da avaliação (medição em produção)

- **José à vista → financiado cabendo**: reproduzido localmente (cdc 48x
  R$ 151). **Paulo e Valdir** viraram financiados na medição de produção,
  mas **seguem à vista no fixture local** — os líquidos locais
  (regressão) são relativamente maiores frente aos carros-plano deles; a
  mecânica é a mesma (entrada menor → saldo), o cruzamento do zero
  depende dos números de cada estado. Declarado, não é divergência de
  código.
- **Alongamento de prazo (Eduardo/Renata/Josefa/João)**: em produção,
  vinha do `prazo_cabe` por carro; localmente as parcelas estimadas
  subiram em todos os carros afetados, mas o **prazo escolhido do
  carro-plano** não precisou alongar (Eduardo/Renata seguem 48x com
  parcela maior; Josefa já estava ancorada na troca; João segue à
  vista).
- **Anderson**: em produção a parcela subiu e seguiu não cabendo;
  localmente ele já estava ancorado na troca (o `recommended` local da
  avaliação dele já era `dealer_tradein`) → plano idêntico, só o cenário
  é novo. Diferença de estado, declarada.
- **Nenhum persona virou cabe → não cabe** (nem local, nem no envelope):
  o único caso é o do protótipo (Dolphin Mini), que não é persona e já
  estava estabelecido na avaliação.
- **Diff não atribuível: nenhum.** Todo diff observado decorre de (a)
  `trade_net`/canal (D1 direto), (b) números derivados da entrada
  (parcelas, `bolso_ef`, T, teto, TCO, limites), (c) a chave nova
  `cenario_particular` (ajuste do Breno) ou (d) scores/ordem via esses
  mesmos derivados. Avaliações standalone: 0 diffs (modo regressão).

## Verificações finais (pré-push)

- Árvore remota intocada: `origin/main` segue em `caeac408` (nada foi
  publicado nesta execução).
- Árvore que seria publicada (working tree via índice temporário,
  **excluído o `secrets.json` local**, como faz o caminho de publicação
  das rodadas anteriores): 225 arquivos, **0 `secrets.json`**.
- **Risco registrado:** neste clone o `secrets.json` (chave do cofre
  interno do app, modo 600) está **não rastreado e fora do `.gitignore`**
  — um `git add -A` comum o varreria para dentro do commit. As rodadas
  anteriores ficaram limpas porque a publicação monta a árvore por lista
  explícita de arquivos (API Git Data). Recomendado: adicionar
  `secrets.json` ao `.gitignore` numa próxima rodada e manter a
  verificação tripla do backup como está. **Resolvido neste push:** o
  Breno foi informado do achado na mensagem do gate e autorizou o push
  com a inclusão — `secrets.json` entrou no `.gitignore` no commit de
  código desta rodada (única alteração além do que foi gateado).
- Protótipo Space do WhatsApp, coleta/sweeps e integrações: intocados.

## Publicação e verificação ao vivo (2026-12-23)

- **Autorização:** o relatório de diffs do gate foi apresentado ao Breno
  nos moldes da Rodada 37 e ele autorizou o push ("Sim", 2026-12-23
  09:35), com o item de higiene (`.gitignore`) incluído.
- **Suíte final no estado publicado** (venv local, estado canônico):
  **923 passed / 0 failed / 25 skipped** — idêntica à do gate.
- **Push (Git Data API, lista explícita de arquivos):** commit de código
  `1501eb88f6a7eb2f4b5d450f635aaefbe2a97cc2` (11 arquivos: `.gitignore`,
  `app/agent.py`, `app/main.py`, `app/valuation/median.py`,
  `web/index.html`, 5 testes com pins atualizados e
  `tests/test_round41.py`) → este commit de docs. Árvore remota final:
  225 arquivos, **0 `secrets.json`**, `docs/rodada41.md` presente.
- **Health de produção (pós-deploy):** ok — 59.649 anúncios, 208
  versões de catálogo, 7.570 transações, `synthetic_share` 0,
  `as_of` 2026-11 (idêntico à Rodada 40, como esperado: a rodada não
  toca dados).
- **Valuation ao vivo (cenário do protótipo — Argo 2019 "Drive 1.0",
  70 mil km, MG):** mediana de anúncios R$ 52.182 (inalterada) →
  particular **R$ 49.572** (×0,95, `ratio_source` "prior"), líquido
  **R$ 49.122**; troca **R$ 42.789** (inalterada); instantânea
  R$ 41.223; FIPE display R$ 49.499. D2 no ar.
- **Simulate ao vivo (mesmo cenário, com troca):** `used.chosen` =
  `dealer_tradein`, `trade_net` = **R$ 42.789** — o plano ancora na
  troca. O **Dolphin Mini GL não cabe em prazo nenhum**: nota 22,
  `prazo_cabe` nulo e o texto honesto da API — *"Não cabe em nenhum
  prazo no seu limite de R$ 2.000: nem em 72x, a parcela seria
  R$ 2.115."* A recomendação passa a ser o **Renault Kwid E-Tech**
  (R$ 99.990, nota 58), que cabe em 48x de R$ 1.645,54 (promo Banco
  RCI). O cenário a particular aparece como desenhado:
  `cenario_particular` = líquido R$ 49.122 (+R$ 6.333 sobre a troca),
  mesma modalidade/prazo do plano, parcela cairia para R$ 1.470.
- **Simulate de controle (sem troca):** `trade_net` 0,
  `cenario_particular` nulo, `used` nulo — estrutura inalterada.

## Pendentes (fora desta rodada)

- Atualização do protótipo Space do WhatsApp e do roteiro da simulação
  com os números novos (o cenário principal muda de ramo: o Dolphin
  Mini GL vira o caso "não cabe na parcela") — passo seguinte, separado,
  já aprovado pelo Breno.
- Conferência pontual ao vivo de João (Hilux pela âncora) e Eduardo
  (XRX) com os payloads golden, se o Breno quiser — o gate local cobriu
  os dois com atribuição completa.
