# Rodada 35 — Avaliação do usado por versão

**Data:** 2026-12-15. **Origem:** ordem direta do Breno ("Faça correção", 2026-12-15 ~22:44), após a simulação de WhatsApp da mesma noite expor que a avaliação do usado ignorava a versão do carro: na simulação, um Fiat Argo 2019 foi avaliado sem ninguém perguntar a versão, e a mediana da família mistura versões com preços muito diferentes (1.0 de entrada a 1.8 topo).

**Diagnóstico confirmado no código antes da correção:** o motor já suportava `version_level` (`engine.value_used` / `median.value_used_median`: em modo median, com nível informado e ≥ `VALUATION_MIN_ADS` anúncios da amostra classificando nesse nível via `classify_version(version_text)`, a amostra é filtrada; senão cai para a família com `version_mixed=True`). O gap era de fiação e de transparência: (1) `POST /api/used/valuation` não aceitava versão — nenhum cliente conseguia passar; (2) o `simulate` só recebia `u.versao` como nível pronto (os chips do wizard), sem caminho para o texto livre da versão exata; (3) a resposta não declarava ao comprador qual amostra precificou o carro (versão filtrada × família misturada).

## Pontos de ajuste executados

### P1. API `/api/used/valuation` — campo `version` + declaração de base
- `UsedIn` ganha `version: str | None = None` (texto livre, ex.: "1.8 HGT", "Drive 1.0").
- O endpoint classifica o texto com o `classify_version()` existente (helper `_version_level` em `app/main.py`: nomes de nível — "entrada"/"intermediaria"/"topo" — passam direto; qualquer outro texto vai ao classificador) e passa `version_level` ao motor.
- Com versão informada, a resposta ganha o bloco `version`: `{informed (eco do texto), level (nível classificado ou null), basis ("version" | "family"), n_sample (n da amostra efetivamente usada)}`. `basis="version"` **somente** quando a mediana rodou de fato sobre a amostra filtrada (modo median, `model.version_mixed` False, fonte `anuncios_reais`) — via helper `_version_declaration`, que reutiliza o `version_mixed` que o median já expõe em `model`, sem criar mecanismo paralelo.
- **Sem versão informada (ausente, null, vazia ou só espaços): nenhuma key nova e comportamento idênticos aos atuais** — provado no gate de integridade (diff 0) e no teste de regressão (c).

### P2. `/api/simulate` — `u.versao_texto` com a mesma fiação
- `_used_from_state` passa a resolver o nível a partir de `u.versao_texto` (texto livre da versão exata; tem precedência) ou de `u.versao` (chips de nível do wizard), pelo mesmo `_version_level` — os nomes de nível passam inalterados, então os chips se comportam exatamente como antes.
- A avaliação embutida na resposta (`used`) ganha o mesmo bloco `version` de P1, só quando há versão informada.

### P3. Wizard — campo opcional de versão exata + nota honesta
- No passo "Seu usado", abaixo dos chips de nível, campo de texto opcional **"Versão exata (opcional)"** (`u.versao_texto`), placeholder "Ex.: Drive 1.0, Trekking 1.8, 1.8 HGT" e ajuda curta explicando a tentativa de filtrar e o aviso em caso de fallback. Campo sempre opcional, nunca pedágio de entrada; os chips de nível continuam como estavam.
- No resultado (`oUsado`): quando a resposta declara `basis="family"` tendo versão informada, nota visível — "Você informou a versão (…), mas a base de anúncios ainda não separa essa versão: a faixa acima mistura as versões da família." Quando declara `basis="version"`, nota positiva com o n da amostra da versão.

### P4. Coleta — inspeção SOMENTE de código (nenhuma coleta executada)
Inspecionados `app/valuation/collect.py`, `app/valuation/webmotors.py` e `app/valuation/ingest.py`:
- **Não há campo de versão/título sem mapear.** A cadeia está completa desde o primeiro commit de anúncios reais (`c142b1e`): a linha da busca Reef traz `trim` → `webmotors.normalize()` grava `version` → `ingest.ingest_listings()` grava `listings.version_text`. Todas as vias de ingestão de anúncios reais passam por `ingest_listings`.
- Evidência local: no snapshot local da base, os únicos 39 anúncios reais (source `webmotors`) têm `version_text` preenchido (39/39 — "Freedom 1.8 AT", "Endurance 2.0 Diesel", "1.0 Turbo Flex Plus LT Automático"…); os 46.725 restantes são bootstrap sintético, que nunca teve versão — era esse o denominador por trás do "99,9% vazio" medido na base local.
- Evidência live pós-deploy (verificação abaixo): na base de produção, a amostra do Argo 2019 tem `version_text` classificável — 33 dos 39 anúncios limpos classificam "entrada" e a avaliação filtrada por versão rodou de verdade (basis "version").

## Testes novos — `tests/test_round35.py` (8 testes)
Semeia anúncios reais (synthetic=0) de `fiat-argo` 2019 — família que nenhum outro teste avalia — 6 "Drive 1.0" (entrada) + 4 "Trekking 1.8" (não classificável), região SE:
- (a) versão com amostra filtrada ≥ piso → usa a amostra da versão e declara `basis="version"`, `n_sample=6`, mediana igual à chamada direta do motor com `version_level="entrada"` e diferente da mediana da família;
- (b) versão classificada ("1.8 GT" → topo) sem amostra do nível → cai para a família, declara `basis="family"`, `version_mixed=True`, `n_sample=10`;
- (b2) versão informada não classificável ("Trekking 1.8" → nível null) → declara `basis="family"`, números idênticos aos de sem versão;
- (c) sem versão (ausente, null, vazia, só espaços) → nenhuma key `version` na resposta e números idênticos ao motor sem nível (regressão);
- simulate: `versao_texto` filtra e declara; `versao_texto` vence os chips; chip de nível "topo" passa direto e cai para família declarando; sem versão, nenhum bloco `version` em `used`.

## Protocolo e resultados

- **Backup pré-mudança (verificado):** tag `backup-2026-12-15-0386855` (objeto `b8386393692d0a8790c4192f2e997f8c7e2819bb` → commit `03868557c7c0cebd72e3114d9757d9db36372318`); arquivo `~/workspace/carro-certo/backups/carro-certo-codigo-2026-12-15-0386855.tar.gz` (211 arquivos do commit + `MANIFEST.txt`), SHA-256 `92df60dc5ee2afe9311917158f14c69f5ed48c2bafc0ddca3bbd7e2036ec5a26`; 0 `secrets.json` conferido por três vias (árvore remota via API, `git ls-files` do clone fresco, listagem do tar.gz). Registrado em `backup-codigo.md`.
- **Suíte local completa (terminal, conferida):** **872 passed, 25 skipped, 0 failed** (864 da Rodada 34 + 8 novos). Log: `~/workspace/carro-certo/rodada35_suite.log`.
- **Push:** commit de código `e000a495ad411ebcf706563dca2d036808b52109` via Git Data API (arquivos: `app/main.py`, `web/index.html`, `tests/test_round35.py`); árvore remota conferida com 0 `secrets.json`.
- **Gate de integridade (18 personas + probes, baseline pré-deploy × produção pós-deploy):** replay profundo de 39 requisições — **TOTAL_DIFFS 0** (todas CLEAN); invariantes (assinatura de recomendações, âncora, carro do plano, `state.car`) — **0 violações**. Nenhuma requisição do baseline informa versão, como manda a regra de invariância.
- **Suíte live:** replay + invariantes acima contra produção, mais as verificações pontuais abaixo.

## Verificação live (produção, pós-deploy)
- `GET /api/health`: `ok`, 59.649 anúncios, 187 versões de catálogo, `synthetic_share` 0.
- Argo 2019, 90.000 km, MG, **sem versão**: mediana **R$ 56.137**, troca **R$ 46.032**, compra instantânea **R$ 44.348** — exatamente os números de antes da rodada; nenhuma key `version` na resposta.
- Mesmo carro, **`version="1.8 HGT"`**: bloco `version = {informed: "1.8 HGT", level: null, basis: "family", n_sample: 39}` — o classificador não reconhece "HGT" como nível, a avaliação declara família e o valor não muda (R$ 56.137). É o comportamento exigido: sem amostra separada, a resposta diz que é família.
- Diagnóstico extra, mesmo carro, **`version="Drive 1.0"`**: `{level: "entrada", basis: "version", n_sample: 33}`, mediana **R$ 49.637** — a base de produção separa a versão neste caso e a avaliação filtrada funcionou ao vivo.
- Página de produção serve o campo novo ("Versão exata (opcional)") e a nota de fallback.

## Bloqueios e limites restantes
- **Preenchimento de `trim` na fonte (Reef):** o mapeamento está completo no código, mas a taxa de preenchimento do `trim` varia por modelo/busca e só pode ser medida com a coleta rodando — e a coleta diária está pausada por decisão do Breno (não tocada nesta rodada, como mandado). Quando a coleta voltar, a taxa de `version_text` preenchido por família é o número a acompanhar; famílias sem trim na fonte continuarão declarando `basis="family"`, agora honestamente.
- **Cobertura do classificador:** `classify_version` é conservador por desenho (só keywords fortes classificam; "HGT", "Trekking", "S-Design" retornam null hoje). Versões não classificáveis declaram família em vez de chutar um nível — ampliar keywords é decisão de regra futura, fora do escopo desta correção.
- Nenhuma regra de negócio, peso, corte ou comportamento padrão foi alterado: sem versão informada, as respostas são byte-idênticas às anteriores (gate acima).
