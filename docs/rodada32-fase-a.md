# Rodada 32 — Fase A: instrumentação de funil (Caminho curto)

**Data:** 2026-12-15. **Autorização:** Agente Breno (autoridade de código de 2026-12-15, com backup verificado + protocolo integral). **Base:** auditoria de simplificação de 2026-12-14, Seção 4. **Fases B e C NÃO fazem parte desta rodada** — B (parte reversível) é a próxima; C é bloqueada por dados (≥4 semanas de baseline da Fase A).

## Pontos de ajuste (todos executados)

1. **Endpoint `POST /api/eventos`** — aceita apenas `{evento, dimensao}` da lista fechada de 12 eventos (`app/eventos.py`); qualquer coisa fora da lista (evento desconhecido, dimensão não permitida, corpo malformado) é descartada em silêncio; a resposta é sempre 204, sem vazar o que foi aceito.
2. **Agregação diária no servidor** — tabela `eventos_dia(evento, dimensao, dia, n)` com incremento atômico (UPSERT). Não existe evento bruto, IP, user-agent, identificador de sessão/usuário nem dado de perfil; nenhum cookie novo, nenhum `localStorage` de rastreio.
3. **Leitura admin** — `GET /api/admin/eventos` atrás do token admin existente, devolvendo os contadores por dia/evento/dimensão em JSON.
4. **Beacons no front** (`web/index.html`, `sendBeacon` com fallback `fetch keepalive`) nos pontos da Seção 4.2 da auditoria: `inicio_view` (home), `rapido_envio`, `completo_inicio`, `wizard_passo` (voce/uso/mes/prio, uma vez por entrada no passo), `simulate_ok` e `carros_view` (dimensão modo=rapido/completo/refino), `refino_resposta` (troca/entrada/lugares/uso/renda), `plano_view` (uma vez por entrada), `escolher` (em `pickCar` — a escolha deliberada, nunca em "Ver"), `reserva_inicio`. O beacon carrega só `{evento, dimensao}` — nunca o perfil, um carro ou identificador.
5. **Contagem no servidor** de `pedido_enviado` e `alerta_criado` nos caminhos de sucesso de `POST /api/orders` e `POST /api/alerts` — só contagem, via hook que nunca levanta exceção; comportamento e payload desses endpoints não mudaram.
6. **Testes novos** — `tests/test_round32.py` (11 testes: lista fechada, agregação, ausência de dados pessoais na tabela, auth do admin, beacons presentes). Os harnesses de página das rodadas 22/29 ganharam uma linha cada para extrair também o helper `funnel`/estado EV — nenhuma asserção antiga mudou (mesmo padrão divulgado na rodada 31).

**Nenhuma mudança** de UI visível, de payload do `simulate`, de motor, de notas ou de avaliações.

## Limiares de decisão (ajuste do Agente Breno, 2026-12-15: enxutos)

Só 4 métricas são **gatilhos de ação**; todas as demais da Seção 4.3 da auditoria são leituras de contexto, não gatilhos:

| Gatilho | Ação que justifica |
|---|---|
| Conclusão do rápido (`carros_view(rapido)`/`rapido_envio`) < 70% | Investigar P3 (UF/cidade) ou o tempo do simulate antes de mexer em perguntas |
| Maior queda relativa entre passos consecutivos do wizard (`wizard_passo`) | Esse passo é o primeiro candidato a virar refino |
| `pedido_enviado`/`reserva_inicio` < 50% | Justifica estudar o formulário em dois estágios (verificação separada — ver rodada seguinte) |
| `escolher`/`plano_view` baixo com `plano_view` alto | A página do plano é o gargalo → evidência para a Fase C |

**Regra de leitura:** nenhuma conclusão antes de ≥4 semanas de coleta ou ≥1.000 `inicio_view`, o que vier depois.

## Verificação (evidência)

- **Backup pré-mudança:** tag `backup-2026-12-15` + arquivo local (SHA-256 registrado em `~/workspace/carro-certo/backup-codigo.md`) sobre o head `c1d8773`.
- **Suíte local completa, resultado terminal:** **842 passed, 25 skipped** (baseline da rodada 31: 831/25; +11 testes novos).
- **Push:** commit `f46ff15` sobre `c1d8773` via Git Data API; árvore remota com 220 arquivos e **0 `secrets.json`**.
- **Produção:** `GET /api/health` ok (59.649 anúncios, 187 versões, `synthetic_share` 0); `POST /api/eventos` responde 204; `GET /api/admin/eventos` sem token responde 403 (auth ativa).
- **Gate de integridade:** replay dos 39 arquivos da baseline `rodada32_pre/` (18 personas + sondas, simulate e valuation) contra a produção pós-deploy, com deep-diff: **violações de invariante = 0** — ordem e identidade dos `recs`, notas, âncora, carro do plano e `state.car` idênticos; os 16 payloads de avaliação do usado byte-idênticos. Os 569 diffs restantes são exclusivamente a **rolagem semanal de taxas do BCB** (semana de referência 2026-11-23 → 2026-11-25 entre a captura da baseline e o replay), que move parcelas/limites/textos derivados de taxa — ruído conhecido e documentado desde a rodada 23, sem relação com esta fase (o diff de código não toca nenhuma lógica de taxa).

## O que fica

- A Fase A começa a coletar na publicação desta rodada; a primeira leitura honesta é em ≥4 semanas.
- Fase B (parte reversível) segue em rodada própria, com snapshot pré-mudança do head desta rodada.
- Fase C continua bloqueada por dados.
