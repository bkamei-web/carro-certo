# Rodada 28 — Fluxo rápido (3 perguntas + refino progressivo) e alerta de oferta/preço

Itens **2 e 4** das sugestões "como consumidor" apresentadas em 2026-12-09,
aprovados por Breno no mesmo dia ("Manda bala"). Contrato:
`especificacao-fluxo-rapido-e-alerta.md` (fora do repo). Commits: `1a8bb9c`
(código) e `2be5209` (ajuste: a superfície de auditoria dos alertas).

## Item 4 — Fluxo rápido (só `web/index.html`; API e nota não mudam)

- **Entrada**: quem não tem perfil salvo cai numa tela única — orçamento
  (chips "Até 120 mil / 120–180 / 180–250 / 250–350 / Acima de 350 mil"
  ou valor exato opcional), tipo de carro (Hatch / Sedã / SUV / Picape /
  Sem preferência — sem preferência omite a chave), cidade (UF + cidade,
  mesmo autocomplete IBGE do assistente) e o opcional "Já tem um carro
  em mente?" (mesmo seletor de catálogo da rodada 19 → âncora por
  preferência declarada, com a doutrina de hoje). Botão **"Ver meus
  carros"**; link discreto **"Prefiro responder o formulário completo"**
  leva ao assistente de 7 passos com o que já foi respondido.
- **Quem tem perfil salvo cai exatamente como hoje** — o modo rápido só
  liga para estado novo (ou após "Recomeçar"). As duas portas escrevem
  o MESMO objeto de estado; nenhuma lógica é duplicada.
- **Resultados em modo inicial** com o selo visível **"Ranking inicial —
  com 3 respostas"** e o medidor **"Perfil X% completo"**. O payload
  continua omitindo o que não foi respondido (comportamento da rodada
  21): os defaults do servidor entram no cálculo, nunca como resposta.
- **Refino progressivo** sobre os resultados, uma pergunta por vez, na
  ordem de impacto do contrato: (1) **troca** — mini-formulário
  marca/modelo/ano/km, a avaliação entra nos planos; (2) **entrada +
  parcela máxima**; (3) **lugares + câmbio**; (4) **uso** — km/mês,
  trabalho com o carro, PcD; (5) **renda**. Responder recalcula na hora
  e o cartão mostra o efeito real (ex.: a parcela do #1 com a entrada
  informada; o valor do usado no plano; a isenção PcD). **"Agora não"**
  dispensa a pergunta para sempre naquele perfil: ela vai para a barra
  fina de refino e não interrompe mais. O medidor some quando o perfil
  completa ou tudo foi dispensado.
- **Regra das rodadas 26–27 por construção**: em modo rápido, campo não
  respondido não gera afirmação — sem % da renda sem renda, sem
  linguagem de limite sem parcela máxima, sem teto sem orçamento.

## Item 2 — Alerta de oferta/preço (`app/alerts.py`, aditivo)

- **Captura em 1 clique** nos cards do ranking, no carro âncora/escolhido
  e no bloco do plano: "Avisar quando surgir oferta ou o preço cair" —
  e-mail + botão, sem conta nem senha. O alerta é por modelo (família e
  versão exibidas), com a cidade/UF do perfil guardadas para a
  prioridade regional.
- **Tabela `price_alerts`**: e-mail, família/versão, cidade/UF, token de
  descadastro, flag ativa, e o **snapshot** dos fatos no momento da
  assinatura (preço da oferta qualificada vigente — só enquanto a
  varredura está fresca, mesma regra C3 da exibição — e o menor preço
  do modelo na base 0km).
- **Avaliação** roda no fim da varredura de anúncios (depois da
  recomputação da qualificação, inclusive no reprocessamento manual) e
  no fim de uma coleta 0km. Dispara **só com fato novo** contra o
  snapshot: (a) surge oferta qualificada onde não havia; (b) a oferta
  cai **≥ max(3%, R$ 1.000)** contra o último preço avisado; (c) o menor
  preço do modelo na base 0km muda. **Teto: 1 e-mail por
  assinante/modelo/semana.** O snapshot só anda **quando o e-mail sai**
  (falha de envio não consome o fato). E-mail via Brevo
  (`app/notify.send_email`), com o fato, a data da varredura, o link do
  anúncio/modelo e o **descadastro em 1 clique**
  (`GET /api/alerts/unsubscribe?token=…`, sem login).
- **Auditoria**: `GET /api/admin/alerts` (token de admin) lista os
  assinantes, snapshots e status.
- **Dependência honesta**: o mecanismo entra no ar agora; o disparo
  depende das varreduras e coletas ao vivo, **cuja cadência é decisão
  separada, pendente para 2026-12-14**. Nenhum agendamento muda nesta
  rodada — a coleta diária segue pausada e a última varredura é a de
  2026-12-08.

## Bugs que os testes da rodada pegaram (todos no código novo)

1. `subscribe` montava o INSERT com 14 valores para 13 colunas —
   corrigido antes de qualquer disparo.
2. A barra de refino se contradizia (pergunta dispensada contava como
   resolvida e a barra nascia vazia) — separada a resolução por estado
   da resolução por dispensa/resposta.
3. `unsubscribe` devolvia a linha de antes do UPDATE (ativa=1) —
   passou a reler a linha depois de desativar.

## Verificação

- **Testes novos**: `tests/test_round28.py` (19) — node sobre as funções
  da própria página (entrada rápida renderiza e monta payload só com o
  respondido; selo do modo inicial; ordem das perguntas do refino,
  dispensa permanente para a barra, regras de não-afirmação; caixa de
  captura do alerta) e pytest do alerta (persistência e silêncio na
  assinatura; cada gatilho dispara e não dispara nas fronteiras — queda
  de 2,5% não dispara, 3,1% dispara; teto semanal bloqueia e libera;
  falha de envio não move o snapshot; descadastrado nunca dispara) +
  roundtrip dos endpoints (422 e-mail inválido, 404 família
  desconhecida, descadastro real, auditoria admin).
- **Suite local completa**: 813 verdes, 25 pulados (os vivos) — e de
  novo após o ajuste do endpoint de auditoria.
- **Suite viva**: 25/25.
- **Gate de integridade (duro)**: diff profundo das 18 personas + 5
  sondas + 16 valuations contra `rodada27_raw/` — **passou limpo**:
  nenhuma diferença fora `updated_at`; #1 (id+nota), top-3, âncora,
  carro do plano e valuations idênticos. (A rodada não toca o
  `/api/simulate`.)
- **Walkthrough de UX** (sem nota de persona — a rodada muda UX, não
  ranking): roteiro node + API real com 3 perfis contrastantes —
  Rafael (SP, sem troca): 3 respostas → ranking com selo; refino de
  entrada/parcela → efeito "a parcela do Fiat Argo fica em 48× de
  R$ 2.709". João (Manaus, com troca): refino de troca → "Seu usado
  entra no plano por ~R$ 175.338 (venda para particular)". Sônia (BH,
  PcD): refino de uso → "Isenção PcD aplicada aos preços como
  estimativa" e o carro do plano carrega a estimativa PcD. **Tudo
  passou.**
- **Teste de fumaça do alerta em produção**: assinatura com endereço de
  teste → linha conferida na auditoria → descadastro pelo link real →
  linha inativa. Nenhum e-mail enviado (sem varredura, nenhum gatilho
  pode disparar) e nenhum resíduo além da linha inativa, que é o rastro
  normal de um descadastro.
- Pré-deploy: nenhuma coleta nem varredura em andamento (última coleta
  2026-12-07, última varredura 2026-12-08, ambas `ok`); árvore remota
  com 211 arquivos e **0 `secrets.json`** após o push.
