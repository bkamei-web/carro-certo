# Rodada 36 — FIPE casada com a versão declarada + a base declarada onde o número viaja

Origem: na simulação do canal WhatsApp (2026-12-15/16), a avaliação do Fiat Argo
2019 pela família (mediana R$ 59.015 a 70 mil km) apareceu ao lado da FIPE de
R$ 49.118 — e o Breno desconfiou: "extremamente difícil um carro estar acima da
FIPE, ainda mais cerca de 10 mil". A decomposição verificada em produção mostrou
um artefato empilhado, não um erro de conta: (1) a mediana da família mistura
todas as versões (Drive 1.3, Trekking, Precision/HGT 1.8 — amostra de 53
anúncios, pedido médio R$ 53.956); (2) o ajuste de km infla a mediana a partir
da amostra de ~95 mil km (90 mil km → R$ 56.137; 70 mil km → R$ 59.015); (3) a
FIPE exibida era deliberadamente a do modelo básico da família (o
`fipe_ref` escolhia o nome FIPE mais curto), ou seja, a comparação era entre
dois carros diferentes. Com a versão certa ("Drive 1.0"), a avaliação por
versão é R$ 52.182 a 70 mil km — +6,2% sobre a FIPE básica, e não +20%.

O Breno aprovou em 2026-12-16 que a correção passasse pelo Agente Breno e fosse
executada como Rodada 36, sob o protocolo completo.

## Julgamento do Agente Breno (na íntegra)

### Item 1 — FIPE casada com a versão

**Veredito: Aprovaria com ajustes.**

**Por quê:** Critério 4 (transparência numérica): a referência exibida ao lado
de uma avaliação tem que ser a do mesmo carro; hoje, a FIPE da versão básica ao
lado da mediana da família (ou mesmo da mediana da versão) fabrica exatamente a
comparação que o Breno desancou. Critério 8: a FIPE continua display-only — a
avaliação não muda um centavo. Critério 5: custo zero de fluxo, porque usa a
versão que o comprador já informou na Rodada 35.

**Objeções prováveis:** um casamento errado de versão é pior do que nenhum
casamento — exibiria a FIPE de outro acabamento com cara de precisão.

**Ajustes (vinculantes):**
- Casamento conservador: a motorização declarada tem que bater exatamente
  quando presente; pelo menos um token discriminante de versão tem que ser
  compartilhado com o nome do modelo FIPE; o vencedor tem que ser único, com
  desempate apenas pela menor especificação extra além do declarado (o mesmo
  viés de "nome mais curto = modelo básico" que a busca atual já usa).
  Qualquer ambiguidade — por exemplo, "1.8 HGT" sem câmbio declarado, que
  empata entre HGT Aut. e HGT Mec. — volta ao comportamento atual (básica).
- O payload declara o desfecho: casamento → `model` (o nome FIPE casado) +
  `matched_version: true`; versão informada sem casamento → o dict básico com
  `matched_version: false`; sem versão → o dict é **idêntico ao de hoje**, sem
  nenhuma chave nova (é o que mantém os payloads das personas byte-idênticos).
- O wizard nomeia a FIPE exibida: o modelo casado, ou "FIPE do modelo básico
  da família" quando a versão não casou.

**Perguntas abertas:** nenhuma para executar. Se um dia houver telemetria de
uso do campo de versão, reavaliar a taxa de casamento.

### Item 2 — Classificador: motorização sozinha ("1.0") como nível de entrada

**Veredito: Rejeitaria.**

**Por quê:** Critério 8 (disciplina de dados). Motorização sozinha não
determina nível de acabamento no Brasil: o mesmo "1.0" é entrada numa família e
intermediário/topo em outra — o 1.0 turbo vai do Onix LT ao Premier e do
T-Cross Sense ao Comfortline. Classificar "1.0" como entrada filtraria a
amostra para anúncios de entrada e apresentaria o resultado com
`basis="version"`: confiança fabricada sobre um número possivelmente errado,
pior do que o fallback de família honestamente declarado da Rodada 35. Além
disso, "a menor motorização da família" não é derivável genericamente: não
existe tabela motor×família×ano no produto, e derivar a regra da própria
amostra de anúncios é circular e ruidoso (janela de 120 dias, piso de 5
anúncios). O `classify_version` é conservador de propósito desde a Rodada 23
(F5), que corrigiu classificações erradas nos dois sentidos; afrouxar por
motorização reabre exatamente essa classe de erro.

**Objeções prováveis:** o comprador que só sabe a motorização continua sem a
avaliação por versão. Verdade — e é o preço honesto; as alternativas abaixo
atacam o problema sem adivinhar.

**Ajustes:** nenhum executado (item rejeitado não se executa).

**Perguntas abertas (para o Breno, NÃO executadas):**
- (a) Um filtro por motorização como base distinta e declarada ("mesma
  motorização") — é mudança de metodologia de avaliação, decisão dele.
- (b) No fluxo, quando a versão digitada não classifica, oferecer as versões
  reais presentes na base daquela família/ano como lista de escolha (perfil
  guiado com dado real, sem chute).

### Item 3 — Apresentação: o número da família nunca é manchete sem o aviso

**Veredito: Aprovaria.**

**Por quê:** Critério 4. A Rodada 35 declarou a base na API e no passo "Seu
usado" do wizard, mas o número viaja: o card "Seu usado" da página do plano e
o resumo compartilhável exibiam o valor da família sem o aviso de mistura de
versões, e as linhas de FIPE não diziam de qual modelo era aquela FIPE.

**Objeções prováveis:** texto a mais no plano — mitigado com notas curtas, de
uma linha, só quando a base é família.

**Ajustes:** (a) o card do plano ganha a nota de base sob o valor; (b) o resumo
compartilhável ganha a cláusula de base na linha do usado; (c) as linhas de
FIPE nomeiam o modelo exibido (via Item 1). O caminho do agente conversacional
(`app/agent.py`) fica registrado como gap restante, **não executado**: o canal
WhatsApp não está ativado (ativação é decisão do Breno) e o estado do agente
nem campo de versão possui.

## Backup (antes de qualquer mudança de código)

- Head pré-rodada: `912a01294e303e866614a2a4b3b4d4652b093c26` (docs da Rodada 35).
- Tag git anotada **`backup-2026-12-16-912a012`** (objeto
  `f9bf6d5fb4c86841cec043f39d526392326620bf` → commit `912a0129`), criada e
  confirmada via API do GitHub.
- Arquivo local `backups/carro-certo-codigo-2026-12-16-912a012.tar.gz`
  (213 arquivos do commit + `MANIFEST.txt`), SHA-256
  `f8d28a509dc49be7e3012b007e12290a159387ce41f07d29b32efb8920ad94cb`.
- `secrets.json`: 0 ocorrências verificadas de três formas (árvore remota via
  API, `git ls-files` do clone, listagem do tar). Registrado em
  `backup-codigo.md`.

## Implementação

**`app/valuation/fipe_ref.py`** (Item 1):
- `_lookup` refatorado sobre dois helpers com comportamento idêntico:
  `_brand_code()` (mesma resolução de marca) e `_fetch_year()` (mesma lógica
  de ano: códigos do ano, ordenados, "-1" primeiro; mesmo parse de preço).
- `_lookup_version(brand, model, model_year, version_text)`: candidatos = modelos
  FIPE cujo nome contém o modelo como **token inteiro** ("argo" não casa com
  "Doblo Cargo"); motorização extraída por regex tem que ser igual à do
  candidato quando a versão declara uma; tokens de versão = nome normalizado
  menos tokens do modelo, menos palavras genéricas de combustível, menos
  dígitos puros e contagens de portas; exige interseção ≥ 1 token; vencedor =
  maior interseção, desempate pela menor quantidade de tokens extras, empate
  persistente → `None` (sem casamento).
- `get_reference_version(...)`: mesmo contrato do `get_reference` — nunca
  levanta; qualquer exceção vira `None` com log.
- `reference_for_family(family_id, model_year, version_text=None)`: com versão,
  tenta o casamento; casou → dict com `model` + `matched_version: true`; não
  casou → cópia do dict básico + `matched_version: false`; sem versão → retorna
  `get_reference(...)` **intocado** (nenhuma chave nova).

**`app/main.py`** (fiação):
- `POST /api/used/valuation`: passa a versão informada ao `reference_for_family`.
- `GET /api/used/fipe/{family_id}/{model_year}`: aceita `?version=` opcional.
- Fallback sem avaliação do `/api/simulate` (`_used_from_state`): idem.
- O caminho avaliado do simulate **não** passou a anexar `fipe_reference`
  (continua `None` vindo do motor, como hoje) — anexar mudaria os payloads das
  personas.

**`web/index.html`** (Itens 1 e 3):
- Helper `fipeNome(f)`: nomeia a FIPE exibida — `FIPE <modelo casado>`,
  `FIPE do modelo básico da família` (quando `matched_version === false`) ou
  `FIPE`. Usado em `fipeTxt` e na nota de FIPE do passo do usado.
- `loadFipe` envia `?version=` com a versão digitada (`S.u.versao_texto`) e a
  chave de cache inclui a versão.
- Card "Seu usado" do plano (`oPlano`): quando `version.basis === 'family'`,
  nota sob os valores — "Base: família do modelo (mistura as versões — a sua é
  X). Detalhe no passo Seu usado."
- Resumo compartilhável (`resumoTxt`): a linha do usado ganha a cláusula de
  base — "(base: anúncios da versão informada)" ou "(base: família — mistura
  as versões)".

**Item 2: NÃO executado** (rejeitado). `classify_version` está intocado;
`version="1.0"` continua com nível `null` e base família declarada — agora com
teste de regressão travando esse comportamento.

**Compatibilidade de teste:** a primeira rodada completa da suíte apontou 1
falha — `tests/test_round14_push_a.py` substituía `reference_for_family` por
uma lambda de 2 argumentos. A correção foi só na assinatura do stub
(`lambda fid, y, v=None: ...`), sem tocar em nenhuma asserção — mesmo padrão
do ajuste de harnesses da Rodada 32.

## Testes

- `tests/test_round36.py` (14 testes novos): espelho FIPE stubado no nível dos
  primitivos (`_brands`/`_models`/`_years`/`_get`) com um catálogo Argo falso
  usando os nomes reais da FIPE — casamento do Drive 1.0 (vencendo o "Drive
  Tributo 125" pela menor especificação extra), empate HGT Aut.×Mec. voltando
  ao básico, "HGT 1.8 Aut" casando, "Trekking 1.3" casando, combinação
  inexistente ("Trekking 1.8") sem casamento, só-motorização sem casamento,
  dict sem versão byte-idêntico em formato; endpoints (FIPE casada no payload;
  **FIPE fora do ar → mesmo `market_value`**, provando que a FIPE nunca entra
  no cálculo; GET /used/fipe com e sem `?version=`); regressão do classificador
  (`classify_version("1.0") is None`); marcadores do wizard.
- Suíte local completa, 1ª corrida: **885 passed / 1 failed / 25 skipped** (a
  falha do stub da Rodada 14, acima). Após a correção do stub, 2ª corrida até o
  resultado terminal: **886 passed / 25 skipped / 0 failed** (872 da Rodada 35 +
  14 novos).

## Gate de integridade (personas)

- Baseline pré-deploy: 39 requisições (18 personas + sondas) capturadas de
  produção antes do push (`rodada36_pre/`); replay pós-deploy idêntico
  (`rodada36_post/`).
- Resultado: **TOTAL_DIFFS 0** fora `updated_at`; invariantes OK — #1 (id +
  nota), top-3, âncora e carro do plano idênticos em todas as personas e
  sondas. Como as personas não informam versão, o caminho sem versão ficou
  byte-idêntico, como o desenho exigia.

## Verificação live (produção, pós-deploy — commit de código `31e19397`)

- `GET /api/health`: ok — 59.649 anúncios, `synthetic_share` 0.
- Argo 2019, **sem versão**, 90.000 km, MG: mediana **R$ 56.137**, troca
  R$ 46.032, compra instantânea R$ 44.348 — idênticos ao pré-rodada; sem bloco
  `version`; `fipe_reference` = {49.118, dez/2026, código 001509-1} **sem**
  nenhuma chave nova.
- Argo 2019, `version="1.0"`, 90.000 km: mediana R$ 56.137 (família), bloco
  `version` = {level: null, basis: "family", n_sample: 39} — comportamento do
  item rejeitado preservado; FIPE = básica R$ 49.118 com
  `matched_version: false` declarado.
- Argo 2019, `version="Drive 1.0"`, 90.000 km: mediana **R$ 49.637** (basis
  "version", n=33 — idêntica à Rodada 35); FIPE **casada**: **R$ 49.499**,
  modelo **"ARGO DRIVE 1.0 6V Flex"**, código FIPE **001494-0**,
  `matched_version: true`. A comparação honesta da versão é 49.637 × 49.499
  (**+0,3%**), no lugar do artefato antigo.
- `GET /api/used/fipe/fiat-argo/2019?version=Drive%201.0` retorna o mesmo dict
  casado; sem o parâmetro, o dict básico sem chaves novas.
- Árvore remota pós-push: 231 arquivos, **0 `secrets.json`**.

## Bloqueios e pendências restantes

- **Agente conversacional (`app/agent.py`)**: a ferramenta de avaliação do
  agente não tem campo de versão nem declara base/modelo FIPE — gap registrado
  no Item 3, fora do escopo enquanto o canal WhatsApp não for ativado
  (integração/decisão do Breno).
- **Taxa de preenchimento do `trim` na Reef**: varia por modelo e só é
  mensurável com a coleta rodando — a coleta **não foi tocada** (decisão
  reservada ao Breno). É ela que limita em quantos casos o basis "version" (e,
  agora, o casamento da FIPE) acontece de fato.
- **Expansão de palavras-chave do classificador** (HGT/Trekking/S-Design
  seguem retornando nível `null` por desenho conservador) continua regra
  futura, não desta rodada.
- **Perguntas abertas do Item 2** (base "mesma motorização" declarada; lista
  de versões reais da base no fluxo) aguardam a palavra do Breno — são mudança
  de metodologia e de fluxo, não conserto.
