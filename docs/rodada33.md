# Rodada 33 — Linha de premissas nos resultados

**Data:** 2026-12-15. **Origem:** `auditoria-fluxo-simplificacao.md`, Seção 3.1 — o ponto da Fase B que ficou de fora da Rodada 32 e virou rodada própria: a tela de resultados **declara o que foi assumido** para computar quando o comprador não informou um campo.

## Ponto executado (único, só front-end — `web/index.html`)

Na tela de resultados (`carros`), logo após o bloco de refino (o selo "Ranking inicial — com 3 respostas" / medidor de perfil), uma linha de premissas em linguagem de comprador, gerada **somente** a partir dos campos que o comprador **não** informou:

> Calculado com 1.200 km/mês, 4 pessoas e uso misto — ajustar

Os itens são exatamente os padrões neutros de cálculo display-relevantes do merge do `simulate` (`app/main.py`, verificados no código antes de escrever qualquer texto): `kmMes` 1200 → "1.200 km/mês"; `pessoas` 4 → "4 pessoas"; `uso` misto → "uso misto"; `cambio` indif → "câmbio tanto faz"; `reg` capital → "região de capital"; `comprador` pf → "compra no CPF"; `idade` 38 → "38 anos no seguro". O botão **ajustar** é a ação existente `data-ajustar` (abre o refino unificado sobre os resultados); a linha também se atualiza no `refresh()` — um item some no momento em que o campo é respondido no refino.

### Regras duras (todas testadas)

- Campo informado **nunca** aparece na linha; cada item some individualmente quando o seu campo é informado.
- Se todos os campos display-relevantes foram informados, **nenhuma linha aparece** — vale para os dois caminhos (fluxo rápido e wizard; quem respondeu tudo no wizard não vê nada).
- A linha **nunca** menciona o orçamento de referência interno de R$ 150.000 (invariante da auditoria) e nunca deriva afirmação sobre o comprador (sem % da renda, sem limites/tetos) — ela declara apenas premissas de computação. É o inverso honesto da doutrina das rodadas 26/27: campo não informado não gera afirmação sobre o comprador; aqui o app declara as **suas** premissas.
- Nenhuma mudança de payload, nota, ordem, âncora ou avaliação: a função (`assumHTML`/`assumItems`) só lê `S.p`, não muta estado, e o gate de integridade abaixo provou invariância total.

## Protocolo da rodada

- **Snapshot pré-mudança:** head `251befe…` (Rodada 32 Fase B em produção) — tag anotada `backup-2026-12-15-251befe` (objeto `e2409044…` → commit `251befe…`, verificada via API) + arquivo local `backups/carro-certo-codigo-2026-12-15-251befe.tar.gz` (206 arquivos + `MANIFEST.txt`, SHA-256 `a22e6818a069aa85c6b46888609e824d8e6794e95440bb31ac1716f72f5fa38d`, 0 `secrets.json`); árvore local espelho (`repo-r32a`) com hash idêntico ao remoto (`2a7454c8…`). Registrado em `backup-codigo.md`.
- **Baseline:** `rodada33_pre/` — 39 payloads (18 personas + sondas, simulate + valuation) + 39 `.req.json`, capturados de produção antes do deploy.
- **Testes novos:** `tests/test_round33.py` (6 testes, harness node das rodadas 28/29/32B): linha completa no perfil rápido com padrões; desaparecimento item a item conforme cada campo é informado; ausência com tudo informado e sem resultados; proibições (R$ 150 mil, %, renda, limite); nenhum payload muda e nada é mutado; fiação na tela de resultados e no refresh.
- **Suíte local completa:** **856 passed, 25 skipped** (baseline 850/25 + 6 novos), resultado terminal conferido (778s). Nota de processo: a primeira execução da suíte foi interrompida por um restart do runtime sem resultado confirmado; a suíte foi **reexecutada do zero** e só o resultado confirmado desta segunda execução valeu como gate.
- **Push:** commit de código `25dd08cab6a14c6175be59195ba0db3f4d1484bf` via Git Data API, lista explícita de arquivos (`web/index.html`, `tests/test_round33.py`); árvore remota com **0 `secrets.json`**.
- **Pós-deploy:** `GET /api/health` ok (`synthetic_share` 0) e a página em produção já serve o novo código (`assumHTML` presente).
- **Gate de integridade:** replay dos 39 requests da baseline contra a produção pós-deploy — **deep-diff 0 diferenças** fora `updated_at` (nem o ruído semanal de taxas do BCB apareceu, baseline e replay no mesmo dia); invariantes (identidade+ordem das recomendações, notas, âncora, carro do plano, `state.car`, todas as avaliações) **idênticos — 0 violações**.

## Fora de escopo (não feito, por desenho)

Fase C (plano em camadas); qualquer mudança no fluxo de pedido/reserva; coletas/sweeps; integrações; matemática de notas/avaliações/ofertas/simulate.
