# Rodada 42 — Higiene de catálogo: modelos descontinuados fora da oferta de 0 km

**Data:** 2026-12-23 · **Autorização:** Breno, 2026-12-23 — aprovou a
remoção das 11 versões mortas confirmadas pela auditoria e, perguntado
sobre o caso em dúvida, respondeu "Ok" à recomendação de remover também
o JAC E-JS1. Origem: o Breno flagrou (2026-12-23 10:02) que a
recomendação nº 1 do cenário EV de entrada pós-Rodada 41 era o Renault
Kwid E-Tech — modelo descontinuado em mai/2026. Auditoria completa:
`~/workspace/carro-certo/auditoria-catalogo-descontinuados-2026-12-23.md`.
Escopo: só o catálogo de carros **novos**. O lado de usados não muda
(modelo descontinuado continua existindo como usado — famílias, anúncios
e avaliações intactos). Nenhuma coleta, sweep, integração de terceiros
ou metodologia foi tocada. A execução parou no gate de integridade,
antes do push, e o relatório de diffs volta ao Breno nos moldes das
Rodadas 37/41.

**Heads:** backup `5194ee5` (tag `backup-2026-12-23-5194ee5`) → código e
docs no push futuro.

## As remoções (12 versões, 9 modelos)

Evidência completa (fonte + data por modelo) na auditoria; resumo:

| Versão | Preço no catálogo | Situação |
|---|---|---|
| `rn-kwid-etech` — Renault Kwid E-Tech | R$ 99.990 | Descontinuado mai/2026; saiu do configurador da Renault; lojas sem unidades desde mar/2026 |
| `hy-tucson-gls` — Hyundai Tucson 1.6 T-GDI | R$ 199.490 | Morto mai/2026; produção Caoa/Anápolis encerrada em abr/2025 |
| `hy-hb20s-comfort` — Hyundai HB20S Comfort 1.0 MT | R$ 105.290 | Produção em Piracicaba encerrada — Hyundai confirmou em 07/12/2026; só estoque |
| `hy-hb20s-comfortplus` — Hyundai HB20S Limited 1.0 TGDI AT | R$ 128.990 | Idem |
| `nis-sentra-advance` — Nissan Sentra Advance 2.0 CVT | R$ 174.490 | Nissan confirmou o fim das vendas em jul/2026; fora do site oficial |
| `ns-frontier-pro4x` — Nissan Frontier PRO-4X | R$ 317.990 | Fora do configurador em ago/2026; produção argentina encerrada |
| `rn-oroch-pro` — Renault Oroch Pro 1.6 SCe MT | R$ 126.690 | Renault confirmou o fim da produção em out/2026 |
| `rn-oroch-intense` — Renault Oroch Intense 1.6 SCe MT | R$ 134.390 | Idem |
| `gwm-ora03-skin` — GWM Ora 03 Skin | R$ 153.000 | Importação encerrada; GWM confirmou ao Jornal do Carro em 14/12/2026 |
| `gwm-ora03-gt` — GWM Ora 03 GT | R$ 183.000 | Idem |
| `zeekr-x` — Zeekr X Privilege AWD | R$ 298.000 | Zeekr encerrou oficialmente as vendas do X (e do 001) em dez/2026 |
| `jac-ejs1` — JAC E-JS1 | R$ 129.990 | **Suspenso por decisão** (não descontinuado oficialmente): Grupo SHC em recuperação judicial desde out/2026, rede caiu de ~70 para 1–3 lojas, sem estoque 0 km. **Volta ao catálogo se houver reposição de estoque/rede** — basta reverter a marcação (ver Implementação) |

Nota de calendário da auditoria: 7 das 11 versões mortas já estavam
mortas quando o catálogo (`as_of` 2026-11) foi montado; HB20S, Ora 03 e
Zeekr X morreram depois, em dezembro. A contagem de mortas da auditoria
é um piso, não um teto (a triagem cruzou as listas de descontinuados com
o catálogo e verificou cada suspeito; não abriu o configurador das ~40
marcas versão a versão).

## Backup (antes de qualquer alteração)

- origin/main conferido em `5194ee56` (docs da Rodada 41; código
  `1501eb88`) — não havia andado; árvore remota
  `31d86daeb706deeb8a51fda2c2c8f2696bc7a964`, idêntica à árvore de
  trabalho de `repo-r32a` (conferida por índice temporário).
- Tag `backup-2026-12-23-5194ee5` criada e verificada via API do GitHub
  (objeto `eb7176ae220724757bc3fe86b60a2d1070bb4839` → commit `5194ee5…`).
- Arquivo local `backups/carro-certo-codigo-2026-12-23-5194ee5.tar.gz`
  (225 arquivos do commit + `MANIFEST.txt`), SHA-256
  `4aed179bf487c064ae0e9da99308309ce0710645ffde9fc0358d9ade9e25193f`.
- `secrets.json`: **0 ocorrências**, verificado de três formas (árvore
  recursiva remota via API — 225 blobs; `git ls-tree` do clone fresco
  `clone-backup-r42`; listagem do tar). Registrado em `backup-codigo.md`.
- Suíte baseline no estado pré-rodada (canônico): **923 passed /
  0 failed / 25 skipped** — idêntica à publicada na Rodada 41.

## Implementação — marcação, não exclusão

A estrutura do catálogo é dados (`data/catalog_new.csv`, como a Rodada
37 o expandiu). A rodada adiciona a coluna **`status`** ao CSV e marca
as linhas — **nenhuma linha é apagada**:

- 11 versões mortas: `status = discontinued`;
- `jac-ejs1`: `status = suspended` (marcação distinta e reversível por
  desenho: se a SHC repor estoque/rede, o E-JS1 volta com uma edição de
  uma célula — a linha, com preço e specs, fica preservada no arquivo);
- as outras 196 linhas: `status` vazio (ativas).

Por que não apagar as linhas: as famílias de usados de Kwid E-Tech,
Sentra e Zeekr X **não** têm linha curada em `used_families.csv` — são
geradas por `add_missing_families` a partir das linhas do catálogo.
Apagar as linhas derrubaria essas famílias e as avaliações de usados
desses modelos, violando o limite de escopo ("usados intactos"). Com a
marcação, a tabela `catalog_versions` continua com as 208 linhas e só a
**oferta de carro novo** encolhe.

Código (2 arquivos):

- `app/db.py` — a coluna `status TEXT` entra no `CREATE TABLE` de
  `catalog_versions` e numa migração `ALTER TABLE` aditiva em
  `init_db()` (mesmo padrão das colunas pós-deploy existentes; roda
  antes de `load_reference_data`, que passa a inserir a coluna nova do
  CSV). A tabela segue recebendo as 208 linhas.
- `app/pricing.py` — `catalog()` descarta as linhas com status
  `discontinued`/`suspended`. É o funil único de todas as superfícies de
  carro novo: `/api/simulate`, `/api/catalog`, `/api/catalogo` (o picker
  de preferência declarada do wizard), `/api/specs/{id}` (via
  `car_by_id`, que deriva de `catalog()`), o agente WhatsApp
  (`app/agent.py` consome `pricing.catalog()`) e a contagem
  `catalog_versions` do `/api/health` — que passa a reportar **196**.

O que **não** foi filtrado, de propósito:

- `add_missing_families` e a avaliação de usados leem a tabela inteira —
  o lado de usados fica byte a byte igual (provado no gate: avaliações
  standalone com 0 diffs, incluindo o Tucson 2020 do Marcos).
- `app/dealer_ads/queries.py` monta a watchlist do sweep do Instagram
  lendo o CSV direto: coleta/sweep estão fora do escopo desta rodada
  (decisão de cadência do Breno, pendente com ele) — a watchlist segue
  como está; se um dia quiserem, o filtro por status cabe ali também.
- `app/dealer_ads/qualify.py` lê preços mínimos por modelo da tabela
  para qualificar ofertas; ofertas só aparecem na tela através dos
  resultados do simulate (que nascem de `catalog()`), então nenhum carro
  removido volta a ser exibível por essa porta.
- `data/equipment.csv` e `data/safety_twins.csv` mantêm as linhas dos
  modelos removidos: são dados de referência (equipamentos/fichas e
  testes de colisão de carros reais) consumidos apenas através de carros
  do catálogo ativo; sem o carro no catálogo, ficam inertes.

## Testes

**Novos — `tests/test_round42.py` (5 testes):**

- `pricing.catalog()` oferece **196** versões e nenhuma das 12;
  `car_by_id` devolve `None` para cada uma.
- A tabela `catalog_versions` continua com **208** linhas, com os status
  exatos (11× `discontinued`, 1× `suspended` no `jac-ejs1`).
- Superfícies HTTP: `/api/catalog` com 196 itens e nenhuma das 12;
  `/api/catalogo` idem; `/api/health` reportando 196; `/api/specs/{id}`
  com **404** para `rn-kwid-etech`, `jac-ejs1` e `hy-hb20s-comfortplus`.
- Simulate em 4 perfis amplos (default, eletrificado, picapes, sedã/SUV
  médio): nenhuma das 12 aparece em `recs`.
- Lado de usados intacto: as 9 famílias (6 curadas + 3 autogeneradas a
  partir das linhas marcadas) existem em `used_families`, e a avaliação
  do Hyundai Tucson 2020 (o usado do Marcos) responde 200 com
  `market_value > 0`.

**Pins atualizados com o motivo registrado no próprio teste (4):**

1. `test_core.py::test_catalog_includes_chinese_brands` — "Zeekr" sai do
   conjunto esperado de marcas chinesas do `/api/catalog`: a marca
   encerrou as vendas no Brasil em dez/2026 e sua única versão era o
   `zeekr-x`, agora `discontinued`.
2. `test_persona_fixes.py::test_reference_data_and_twin_safety` — o
   exemplo do mecanismo de gêmeo de segurança era o Kwid E-Tech
   (`estrelas == 1`, gêmeo Dacia Spring); com ele fora do catálogo, o
   teste passa a exercitar o Dolphin Mini (gêmeo Dolphin Surf, Euro NCAP
   5 estrelas). O mecanismo testado é o mesmo.
3. `test_golden_personas.py::test_live_number_one_car_effective_price` —
   o nº 1 **ao vivo** registrado do Anderson era o HB20S Limited
   (`EXPECTED`); com o modelo fora do catálogo, o teste passa a pinar a
   ausência dele no ranking local do Anderson. O sucessor ao vivo será
   medido na verificação ao vivo pós-push da rodada e o `EXPECTED` será
   re-pinado então — nenhum sucessor foi inventado aqui. (O `EXPECTED`
   em si, registro histórico das medições ao vivo, não foi alterado.)
4. `test_live_anchor.py` — os dois testes do Anderson (âncora e nº 1 =
   HB20S Limited, itens 1 e 9 da Rodada 18) foram reescritos como pinos
   da remoção (âncora e nº 1 **não** são nenhum dos dois HB20S; nenhum
   HB20S em `recs`), com o histórico registrado nas docstrings e no
   cabeçalho do módulo. São testes só-ao-vivo (fora da suíte default);
   rodam na próxima verificação ao vivo.

**Não precisaram de pin:** `test_round37.py` lê o CSV direto e pina 208
linhas de dados — com a marcação (não exclusão), o arquivo segue com 208
linhas e o teste passa como está; `test_reviews.py` já pinava a
**ausência** do `hy-hb20s-comfortplus` num conjunto — segue verdade.

**Suíte completa (estado canônico, única medição válida):**

- Baseline pré-rodada: **923 passed / 0 failed / 25 skipped**.
- Primeira passada pós-mudança: **922 passed / 6 failed / 25 skipped**.
  As 6 falhas, uma a uma: (1–3) os flips locais de nº 1 de Anderson,
  Fernanda e João em `LOCAL_NUMBER_ONE` (mecanismo e atribuição no gate
  abaixo; pins atualizados com o motivo, no padrão da Rodada 37);
  (4) a contagem de cartões PcD acima do teto da Sônia, 106 → 98
  (atribuição exata acima; pin atualizado); (5) o teste da Rodada 16 do
  HB20S do Anderson — o carro medido deixou de existir no catálogo;
  reescrito como pin da remoção, com a mecânica de absorção ainda
  pinada pelo teste da Sônia Sense no mesmo módulo; (6) o
  `AttributeError` em `_is_fleet_version(None)` — bug real exposto pela
  remoção, corrigido no código (ver o achado colateral no gate).
- Passada final, com pins e correção: **928 passed / 0 failed /
  25 skipped** (923 da baseline + os 5 testes novos da rodada).

Observação de método (lição das Rodadas 37/41): rodadas parciais da
suíte em subconjuntos produzem falhas de estado compartilhado que não se
reproduzem no estado canônico — nesta rodada, um subconjunto
(`test_round42 + test_core`, mesma sessão) exibiu 4 falhas em testes de
ingestão do `test_core` alheias à mudança, e um subconjunto maior exibiu
1 falha transitória no teste novo de catálogo; nos dois casos os testes
passam isolados. As medições que valem são as suítes completas acima.

## Gate de integridade (replay local pré × pós, estado canônico)

Método (o da Rodada 41): runner gravou as 18 personas golden + 5 probes
e as 16 avaliações standalone contra o código pré-rodada
(`rodada42_pre/`, banco `rodada42_gate.db`); o pós rodou contra **cópia
byte a byte do mesmo banco** (`rodada42_post/`). 39 arquivos comparados,
233.453 diffs folha — volume esperado: toda resposta perde 12 dos 208
`recs` e os valores de referência "típico dos/das…" (medianas do
conjunto do catálogo por tipo de carroceria, que alimentam os níveis
dos atributos) se movem em cascata. É o mesmo mecanismo da Rodada 37
(versões a mais mexeram nos componentes relativos); aqui são versões a
menos. Varredura automática + leitura dos invariantes:

- **Avaliações standalone: 0 diffs.** Nenhum arquivo `*_valuation.json`
  difere — o lado de usados está byte a byte igual, incluindo o Tucson
  2020 do Marcos e as famílias autogeneradas dos modelos removidos.
- **Âncoras: nenhuma mudou** (18 personas + 5 probes). Âncora é
  preferência declarada/escolha deliberada — a remoção não a toca.
  (Exemplo de efeito só na nota: no probe `fernanda_city_chosen`, a
  âncora City EX — carro escolhido — segue âncora, com a nota 90 → 88
  pelos componentes relativos, enquanto o nº 1 do ranking vira o Virtus
  Sense AT, 89.)
- **Nenhum id removido aparece em nenhuma resposta pós** (varredura
  recursiva sobre os 23 JSONs de simulate: `recs`, alternativas, âncora
  e plano limpos); toda resposta passa a trazer exatamente 196 `recs`.
- **`avaliacoes_na_base` 190 → 179** nas respostas: é a contagem de
  carros ofertados com reputação na base; 11 dos 12 removidos tinham
  reputação (só o Zeekr X não) — aritmética exata da remoção.

**Nº 1 que viraram (3 personas + 1 probe) — todos por componentes
relativos ao conjunto, nenhum por erro de dado:**

| Persona | Pré | Pós | Plano |
|---|---|---|---|
| Anderson | Onix Turbo AT, 65 | **BYD Dolphin Mini GL, 79** | Segue o nº 1: preço fechado R$ 111.990 → R$ 118.990; entrada igual (R$ 31.321; troca R$ 21.321), CDC. Âncora Onix Plus LT intacta. Top-3 novo: Dolphin Mini GL, Dolphin Mini GS, Geely EX2 Pro (o pré tinha Onix Turbo AT, Onix Plus LT, Polo Sense; nas alternativas do pré constava ainda o Kwid E-Tech, removido) |
| Fernanda (+ probe `fernanda_city_chosen`) | City EX, 90 | **VW Virtus Sense AT, 89** | Segue o nº 1; City EX cai para 2º. É o reverso do flip da Rodada 37 (lá, Virtus → City) |
| João | Montana LT, 83 | **Fiat Toro Endurance, 83** | Segue o nº 1; Montana LT cai para 3º (Toro Freedom entra em 2º). Âncora Hilux SR (preferência declarada) intacta |

**Só nota mudou (nº 1 e plano intactos):** Cícero 69 → 68 (também no
probe da Strada escolhida), Irene 97 → 98, José 88 → 87, Josefa 74 → 71,
Ricardo 90 → 91. **Composição de top-3 sem flip de nº 1:** Rafael — o
2º era o Kwid E-Tech (removido); Tracker Base assume o 2º e o HB20
Limited TGDi o 3º; José — o 3º troca de Virtus Comfortline para Kardian
Techno. **Lucas:** nenhum invariante se moveu no estado do gate (o
top-3 dele é de HB20 hatch, não HB20S) — a mudança de composição dele é
a geral (os 12 somem e os típicos se movem); o top-3 **ao vivo** dele,
onde o HB20S figurava, muda na publicação e será medido na verificação
ao vivo pós-push.

**Sobre o Anderson, com a precisão que o caso pede:** o HB20S Limited
era o nº 1 dele **ao vivo** desde a Rodada 39 — esse é o flip que o
produto vai mostrar na publicação, e o sucessor ao vivo será medido na
verificação pós-push (a expectativa registrada é o HB20 Platinum, 2º da
lista ao vivo dele, mas nota tem componente relativo ao conjunto —
Rodada 37 — e nada aqui o afirma antes de medir). No estado local do
gate, o HB20S já não era o nº 1 dele (ficava enterrado no fixture
sintético); o flip local medido é Onix Turbo AT → Dolphin Mini GL,
acima. Os dois estados foram reportados separadamente, como manda o
protocolo.

**Diff não atribuível: nenhum.** Todo movimento observado decorre de
(a) os 12 ids sumirem das listas, (b) as medianas "típico de…" do
conjunto encolhido moverem níveis de atributo e notas por ±1–3 pontos,
ou (c) contadores derivados do conjunto ofertado (`avaliacoes_na_base`,
a contagem de 106 → 98 dos cartões PcD acima do teto da Sônia — 8 dos
12 removidos estavam naquele conjunto, conferido id a id).

**Achado colateral corrigido na rodada:** `pricing._is_fleet_version`
quebrava com `AttributeError` quando recebia um carro inexistente no
catálogo ativo — caminho alcançável por qualquer lista de `recs` velha
que carregue um id removido (o teste `test_round20.py` fabrica um `rec`
do HB20S Limited e o `_cabe_no_bolso` consulta o catálogo). Desde esta
rodada, `car_by_id` pode legitimamente não achar um id; a função agora
devolve `False` para `None` (id velho não é versão de frota; nunca um
500 — mesma doutrina do guard de input velho da auditoria #5). O teste
da Rodada 20 passa a exercitar esse caminho de propósito.

## Verificações finais (pré-push)

- Árvore que seria publicada (índice temporário sobre o commit
  `5194ee5`): **227 arquivos** (225 da Rodada 41 + `docs/rodada42.md` +
  `tests/test_round42.py`), **0 `secrets.json`**. Arquivos da rodada
  (12): `app/db.py`, `app/pricing.py`, `data/catalog_new.csv`,
  `docs/rodada42.md`, `tests/test_core.py`,
  `tests/test_golden_personas.py`, `tests/test_live_anchor.py`,
  `tests/test_persona_fixes.py`, `tests/test_round16_push_c.py`,
  `tests/test_round17_push_e.py`, `tests/test_round20.py`,
  `tests/test_round42.py`.
- **A execução parou aqui, antes do push** (protocolo): o relatório do
  gate volta ao Breno e a publicação aguarda a autorização dele, como
  nas Rodadas 37/41.

## Pendentes (fora desta rodada)

- Verificação ao vivo pós-push (molde das rodadas anteriores): health
  com `catalog_versions: 196`; o cenário EV de entrada do protótipo
  WhatsApp sem o Kwid E-Tech (nova recomendação medida na API de
  produção); o novo nº 1/âncora/plano ao vivo do Anderson (sucessor do
  HB20S) e o re-pin do `EXPECTED` dele em `test_golden_personas.py` a
  partir dessa medição; os testes reescritos de `test_live_anchor.py`
  rodam nessa passagem.
- Atualização do protótipo Space do WhatsApp e do roteiro da simulação
  (em espera desde a Rodada 41) sobre a recomendação real pós-R42.
- Se a JAC/SHC repor estoque e rede, reverter a marcação do `jac-ejs1`
  (`suspended` → ativo) numa rodada futura.
- A auditoria é um piso: mortes de modelos de volume baixíssimo fora das
  listas de 2025/2026 podem ter escapado; uma checagem periódica de
  descontinuados contra o catálogo é a defesa estrutural (cadência é
  decisão do Breno, junto com a da coleta).
