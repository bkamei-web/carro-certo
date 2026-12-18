# Rodada 39 — Alívio do custo total no corte de parcela (referência B)

**Data:** 2026-12-18. **Publicada e verificada em produção.**
**Heads:** código `0b7c7b8` (sobre `36f5bed`, docs da R38); este documento segue em commit próprio.
**Backup pré-rodada:** tag `backup-2026-12-18-36f5bed` + arquivo local
`backups/carro-certo-codigo-2026-12-18-36f5bed.tar.gz`
(SHA-256 `71b1c1fe56299fa8dba9b19e0e05e9031a0433c6e4eed743bc8f06cd6516541d`,
219 arquivos + MANIFEST, 0 secrets.json), registrado em `backup-codigo.md`.

## 1. A decisão do Breno

Após a Rodada 38 (que corrigiu a apresentação dos três números mensais do
card), o Breno decidiu a direção (2026-12-18 12:51, verbatim):

> "Acho que devemos manter mas levarmos em consideração o custo total
> mensal caso um outro veículo se enquadre no mesmo orçamento podendo ter
> um custo maior de financiamento mas um custo de operação menor"

Ou seja: o objetivo do usuário **continua** sendo o limite de parcela
(`parcMax`; a pergunta do fluxo não muda), mas o enquadramento passa a
pesar também o **custo total mensal**: um carro com parcela acima do
limite e operação barata pode caber no mesmo orçamento total de um carro
cuja parcela cabe — e não deve ser penalizado só pela parcela.

Faltava definir o que é "o mesmo orçamento" (o teto T). Três regras foram
apresentadas (A: menor custo total entre os que cabem — quase nunca
dispara; **B: custo total do melhor carro que cabe na parcela**; C: menor
custo total dentro do mesmo grupo). O Breno escolheu (2026-12-18 12:59):
**"B"**.

## 2. Veredito do Agente Breno (etapa de formulação)

A formulação foi validada pelo Agente Breno antes da execução: leitura
fiel da decisão; esqueleto da regra aprovado com ajustes incorporados —
(i) o alívio é fator **1,0** quando dispara (precedente da Rodada 18:
enquadramento real → sem perda; fator parcial seria número inventado);
(ii) o motivo na tela **nomeia a referência** e rotula a operação como
estimativa; (iii) a referência é calculada no ranking pré-regra e
congelada na requisição; (iv) a referência precisa ela mesma caber na
parcela, sem estourar o teto de preço nem o corte de 35% da renda. O
agente recomendou a referência B, que o Breno escolheu.

## 3. A regra implementada (`app/pricing.py`, só este arquivo de código)

- Por carro, `bolso_ef` = parcela que o comprador realmente pagaria
  (menor prazo que cabe no limite — `parc_prazo_cabe`, noção da Rodada
  17; senão a parcela em 72x) + operação mensal estimada (seguro, IPVA,
  combustível e revisões — o mesmo `run_m` por trás do `bolso_mes`).
- Com `parcMax` informado, `recommend()` faz uma **passada pré-regra**
  (`_run(..., coleta=...)`) e congela a referência: o primeiro carro do
  ranking sem a regra que (a) cabe na parcela em algum prazo, (b) está
  sob o teto `limite_preco` e (c) não sofre o corte de 35% da renda.
  `T = bolso_ef` dele. Sem elegível, **não há alívio** e a passada
  pré-regra é o resultado final (uma passada só, como antes).
- No ramo do corte de parcela (`parc_est > parcMax`), se o carro não é a
  própria referência, não tem enquadramento por prazo maior (`fit_n`,
  Rodada 18 — que mantém precedência) e `bolso_ef ≤ T`: o corte vira
  **(1,0, motivo, "caber no custo total")**, com o motivo na forma
  aprovada: *"A parcela em Nx passa R$ X do seu limite, mas o custo total
  estimado no mês (parcela + seguro, IPVA, combustível e revisões) fica
  em R$ Y — o mesmo orçamento do [referência], que cabe na sua parcela e
  custa R$ T no total."*
- `"caber no custo total"` entrou em `SOFT_CUTS`: o alívio **não** bloqueia
  o "cabe em tudo" e segue na bolsa única de cortes de bolso (só o pior
  corte move a nota) — um carro aliviado pode continuar perdendo pontos
  por outro corte pior (renda/teto), como se vê no replay (item 5).
- A re-execução do fallback do Google Places recebe a mesma referência
  congelada. **Intocados:** corte de 35% da renda, teto `limite_preco`,
  números exibidos, a pergunta do fluxo, e todo o comportamento quando
  `parcMax` não é informado (passada única, byte a byte como antes).

Interação registrada: um carro aliviado sem prazo que caiba mantém também
a linha da Rodada 19 ("Não cabe em nenhum prazo no seu limite…") — as
duas afirmações são verdadeiras (parcela × custo total) e a convivência
foi deixada como está.

## 4. Testes

`tests/test_round39.py` — 8 testes, relacionais (a referência é lida da
própria mensagem do carro aliviado, porque a identidade dela depende do
ranking pré-regra, que muda legitimamente entre estados — lição da R37):

1. o cenário do Breno: BYD Dolphin Mini GS (nenhum prazo cabe; total
   cabe) é aliviado com 0 pontos e o motivo nomeando a referência;
2. a referência é o melhor que cabe: T citado = `bolso_ef` dela; só
   carros aliviados podem ficar acima dela no ranking final; ela mesma
   não carrega o texto do alívio;
3. Chevrolet Spin LTZ (estoura a parcela **e** o total) mantém o corte;
4. precedência do `fit_n`: quem cabe num prazo maior mantém a mensagem
   da Rodada 18, nunca o texto do alívio;
5. sem nenhum carro cabendo na parcela (parcMax R$ 1.000) → sem
   referência → sem alívio;
6. referência inválida pelo corte de renda (renda R$ 10.000): a antiga
   referência some das mensagens e o Dolphin perde o alívio;
7. referência inválida pelo teto de preço (teto forçado a R$ 1.000) →
   sem alívio em nenhum carro;
8. sem limite informado → sem alívio.

**Suíte completa, estado canônico: 908 passed / 0 failed / 25 skipped**
(900 da R38 + 8 novos). Nenhum pin de persona precisou mudar: no estado
canônico (fixture offline) nenhum cenário de persona dispara o alívio de
forma a mover os pins dourados. (Primeira corrida: 904/4 — os 4 eram
pins absolutos dos meus próprios testes, calibrados no estado
standalone; reescritos de forma relacional e a suíte fechou verde.)

## 5. Gate de integridade (replay ao vivo × baseline pré-deploy)

Baseline `rodada39_pre/` (18 personas + sondas, capturada antes do push)
× `rodada39_post/`. Atribuição mecânica por id de carro:

- **13 pares carro×persona aliviados** em 4 arquivos: anderson (8),
  cicero (2), cicero_strada_chosen (2), eduardo (1 — GAC Aion V).
- **Toda** mudança de nota do replay pertence a um carro aliviado
  (anderson: Dolphin Mini GL/GS 31→82, Geely EX2 Pro 32→70, EX2 Max
  32→52, Spark EUV 17→28, JAC E-JS1 17→38; cicero: Dolphin GS 13→26,
  Ora 03 Skin 12→22; eduardo: Aion V 21→46). **Zero** mudança de nota sem
  alívio. Dois carros aliviados em anderson (Dolphin GS, Ora 03 Skin)
  não mudaram de nota: outro corte de bolso pior continua dominando a
  bolsa — comportamento desenhado.
- Único invariante movido: **anderson** — #1 Hyundai HB20S Comfort Plus
  (80) → **BYD Dolphin Mini GL (82)**, e o carro do plano acompanha;
  âncora inalterada (HB20S Comfort Plus). Consequência direta e
  pretendida da regra (o elétrico barato de operar sobe quando o total
  cabe no orçamento da referência). Todos os demais diffs são
  reposicionamentos derivados (ordem, top-3, alternativas).
- Avaliações de usados: **idênticas** (0 diffs).

## 6. Verificação ao vivo do cenário (produção, pós-deploy)

`POST /api/simulate` com o perfil do cenário (SP capital, parcMax
R$ 3.200, sem entrada, renda R$ 25.000): **8 carros aliviados** sob as
taxas ao vivo, referência **Chevrolet Tracker LT 1.0 Turbo** (T = R$
5.096). Exemplo, BYD Dolphin Mini GS (parcela R$ 4.086 em 48x, nenhum
prazo cabe):

> "A parcela em 48x passa R$ 886 do seu limite, mas o custo total
> estimado no mês (parcela + seguro, IPVA, combustível e revisões) fica
> em R$ 4.434 — o mesmo orçamento do Chevrolet Tracker LT 1.0 Turbo, que
> cabe na sua parcela e custa R$ 5.096 no total."

(A referência e os valores diferem dos estados offline porque as taxas
ao vivo diferem — o mecanismo é o mesmo.) Health pós-deploy: ok, 208
versões de catálogo, 59.649 anúncios, synthetic_share 0.

## 7. Fora de escopo (intocado)

Coleta diária, ReefAPI, Apify e sweep de Instagram; nenhuma integração
nova; `secrets.json` só local (árvore remota verificada: 237 arquivos,
0 secrets.json). A pergunta metodológica maior — redefinir o objetivo de
limite de parcela para teto de custo total — **não** foi adotada: o
Breno decidiu manter o limite de parcela como objetivo (12:51).
