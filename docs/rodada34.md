# Rodada 34 — Documentação por UF (BCG B3, degrau i) + "preço até sair rodando" (BCG B5, exibição)

**Data:** 2026-12-15. **Origem:** `recomendacoes-bcg-2026.md`, itens B3 (degrau i — tabela de documentação por UF substituindo a referência única de MG) e B5 (versão de exibição, sem frete — o frete só entra quando a loja o declarar, e nenhuma declaração de loja existe nesta camada). **Fonte de dados única:** `pesquisa-emplacamento-uf.md` (2026-12-15) — nenhum valor fora dela foi usado.

## Pontos de ajuste executados

### P1. Tabela de dados — `data/emplacamento_uf.csv` (novo)
Somente as **13 UFs totalmente verificadas** na pesquisa, com o total oficial copiado exatamente, componentes, URL da fonte oficial, vigência e a flag de licenciamento do 1º ano incluído:

| UF | Total oficial (R$) | Inclui licenciamento do 1º ano |
|---|---|---|
| SP | 469,91 | sim |
| RJ | 460,73 | sim (DUDA 001-9 é a Primeira Licença; o total inclui também a placa do Detran, DUDA 037-0 de R$ 250,95) |
| RS | 328,51 | não |
| SC | 332,49 (tabela 2025) | sim |
| BA | 323,16 | não |
| PE | 355,50 | não |
| AL | 496,58 | sim |
| ES | 454,32 | não |
| MA | 179,54 | não |
| MS | 388,50 (UFERMS mensal) | não |
| MT | 320,54 | não |
| PB | 401,77 | não |
| PI | 400,95 | não |

Nenhuma outra UF tem valor (MG, PR, DF, GO e demais parciais/não encontradas ficam de fora — somar componentes parciais seria inferência). **Nenhum preço de placa foi adicionado**: a placa é livre mercado, exceto onde o total oficial já a inclui (RJ).

### P2. Payload — uma única key nova: `documentacao`
O `simulate` expõe `documentacao`: `{uf, valor, componentes, fonte, validade, inclui_licenciamento, verificada}` para UFs verificadas; para as demais, o mesmo bloco com `valor: null`, `verificada: false`, `valor_referencia: 400` e `referencia: "referência genérica (MG)"`. É a **única** adição de payload da rodada (provado no gate abaixo).

### P3. Exibição no plano — "Preço até sair rodando (estimativa)"
Bloco novo no plano (`sairRodandoHTML` em `web/index.html`), composto **só de campos que a resposta já tinha** — nenhuma key nova além de `documentacao`:
- preço do carro do plano (o preço da oferta qualificada, quando o bloco de ofertas o traz; senão o preço do plano);
- IPVA do ano: a estimativa que o motor já calcula (`costs.monthly.ipva × 12`) — reutilizada, nunca recalculada de outro jeito;
- documentação estimada da UF: o total oficial (P1) rotulado com fonte e vigência quando a UF é verificada; senão a referência genérica de R$ 400, rotulada como referência;
- total rotulado **"estimativa"** (o componente IPVA sempre é estimativa) e cada componente com sua fonte rotulada.
**Frete não aparece** (não é declarado por loja nesta camada — doutrina). Sem UF, o bloco não renderiza.

### P4. Valoração da condição "emplacamento grátis" (`ofertas.plano` apenas)
O `valor_ref` da condição passa a ser o total oficial da UF do comprador quando verificada (arredondado para exibição, como o valor do IPVA já era); nas demais UFs mantém os R$ 400 de hoje com o rótulo de referência de MG. O rótulo na página acompanha `documentacao` (UF verificada mostra "taxas oficiais de primeiro registro em [UF], [vigência]"; senão, o texto de MG de hoje). Só exibição: qualificação, notas, ordem, âncoras, gatilhos e avaliações não mudam (gate abaixo).

### P5. Testes — `tests/test_round34.py` (8 testes)
Tabela com exatamente as 13 UFs e totais exatos; nenhuma UF parcial com valor; `documentacao` verificada devolve total + fonte exatos (SP) e não verificada (CE/MG/PR) cai na referência genérica; `emplacamento grátis` segue a regra da UF (SP 470, RJ 461, MA 180; CE/MG/sem UF = 400); página: bloco "sair rodando" com UF verificada (fonte oficial, licenciamento, total), com UF não verificada + preço de oferta (referência genérica, total) e sem UF (não renderiza); rótulo do emplacamento grátis acompanha a UF.

## Protocolo da rodada

- **Snapshot pré-mudança:** head `b2cd0e8…` (Rodada 33 em produção) — tag anotada `backup-2026-12-15-b2cd0e8` (objeto `c4847363…` → commit `b2cd0e8…`, verificada via API) + arquivo local `backups/carro-certo-codigo-2026-12-15-b2cd0e8.tar.gz` (208 arquivos + `MANIFEST.txt`, SHA-256 `60d82fd7b2089bc9149057bb145c484a4f2daca0ec1fb5dc14b29897215c2322`, 0 `secrets.json`); árvore local espelho (`repo-r32a`) com hash idêntico ao remoto (`f34465ac…`). Registrado em `backup-codigo.md`.
- **Baseline:** `rodada34_pre/` — 39 payloads (18 personas + sondas, simulate + valuation) + 39 `.req.json`, capturados de produção antes do deploy.
- **Suíte local completa:** **864 passed, 25 skipped** (baseline 856/25 + 8 novos), resultado terminal conferido (772s).
- **Push:** commit de código `4ff1a709114aa402a43509ed23daa50604587784` via Git Data API, lista explícita de arquivos (`data/emplacamento_uf.csv`, `app/main.py`, `web/index.html`, `tests/test_round34.py`); árvore remota com **0 `secrets.json`**; árvore local espelho idêntica à remota (`177fbf6d…`).
- **Pós-deploy:** `GET /api/health` ok (`synthetic_share` 0) e a página em produção já serve o novo código (`sairRodandoHTML` presente).
- **Gate de integridade:** replay dos 39 requests da baseline contra a produção pós-deploy — **27 diffs no total, todos desenhados**:
  - 23 respostas de simulate ganham a key `documentacao` (única adição);
  - Fernanda (SP, UF verificada, 2 sondas): `ofertas.plano.condicoes.emplac_gratis.valor_ref` 400 → 470 e o derivado `beneficios_total` 5.936 → 6.006 (+70, a soma de exibição do P4);
  - as 16 avaliações de usado: **zero diffs**; nenhum ruído de taxas do BCB apareceu (baseline e replay no mesmo dia);
  - invariantes (identidade+ordem das recomendações, notas, âncora, carro do plano, `state.car`, todas as avaliações) **idênticos — 0 violações**.

## Fora de escopo (não feito, por desenho)

B3 degrau (ii) (despachante parceiro — integração com terceiro, decisão do Breno); B5 com frete (depende de declaração da loja na camada de reserva); Fase C; fluxo de pedido/reserva; coletas/sweeps; qualquer integração; matemática de notas/avaliações/qualificação; verificação direta das UFs parciais (MG/PR/DF/GO) — tarefa pontual registrada na pesquisa, fora desta rodada.
