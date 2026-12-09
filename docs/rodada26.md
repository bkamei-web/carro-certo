# Rodada 26 — Sem renda informada, nada de "% da renda" (o hero imprimia ∞%)

**Origem:** teste do Breno no celular, 2026-12-09. Na página do plano de um BYD Dolphin Mini GL, a caixa de alerta mostrava "Pesa ∞% da renda da família: acima de 35% aperta o orçamento". Breno aprovou a correção no mesmo dia.

## Causa

`web/index.html`, `oHero()`: `share = casaMes(m)/S.p.renda` sem guarda. Com a renda em branco (o formulário começa vazio desde a rodada 21 e o campo é pulável), `S.p.renda` é `null`/`''` → a divisão vira `Infinity`, e a guarda de render só testava `share != null` — infinito passava e imprimia. O servidor sempre se protegeu (`pricing.py` só avisa `if renda`; `installment_share_income` e os `pct_renda` são `None` sem renda — main.py:1556, insights.py:36, subscribe/__init__.py:223); faltava a guarda nos renders da página.

## Correção (só `web/index.html`)

Toda exibição de percentual de renda passa a exigir `S.p.renda > 0` — sem renda informada, nenhum texto "da renda", como no servidor:

1. **oHero** (o defeito relatado): `share` é `null` sem renda positiva → a caixa some. A caixa independente do limite de parcela (`parcWarn`, a do "passa R$ 103 do seu limite de R$ 2.000" da foto) não foi tocada.
2. **oPrazos (dica)**: o trecho "…sai do bolso R$ X/mês (N% da renda…)" só anexa as frases de renda com renda; sem renda, termina em "…/mês."
3. **oPag (callout)**: `tot` vira `null` sem renda (comparações `>.35`/classes se apagam, como no servidor) e a frase principal ganha o ramo sem renda — "A parcela é R$ X; com seguro, IPVA, combustível e revisões, o carro sai por R$ Y por mês." — sem percentual inventado (antes imprimia até "0% da renda" via `pc(null)`).
4. **oCustos (cabeçalho)**: some o ": N% da renda", a ressalva do MEI com percentual e o aviso de 35% (que sem renda disparava sempre, pois o limiar virava 0).
5. **renderAside (total do pedido)**: some o "N% da renda" e o sufixo "acima de 35%" sem renda.

Varredura de irmãos: as demais divisões por campo do usuário já eram protegidas (`subTabela` usa `S.p.renda&&…` com "—"; `oPrazos` usa `pct_renda` do servidor com `!=null`; L639 protege `orc`/`parcMax`; `km/S.p.kmMes` é protegido). Observação fora da classe (não corrigida): em `oPag`, `over = ch.parc > S.p.parcMax + 1` com `parcMax` nulo trata qualquer parcela como "acima do limite" — campo diferente (limite, não renda) e caminho diferente; fica registrado para avaliação futura.

## Testes

- `tests/test_round26.py` (6 testes node, padrão das rodadas 21–25): executa as funções da própria página — `oHero`, `oPrazos`, `oPag`, `oCustos`, `renderAside` — com renda `''`, `0`, `undefined`, `null` (nenhum texto "da renda", nenhum ∞) e com renda (percentuais e ramos conferem: 22% "Cabe", 41% "Pesa", 26%/41% no callout, aviso de 35% no cabeçalho e no aside).
- Suíte local completa: **789 verdes, 25 pulados** (os vivos). Suíte viva pós-deploy: **25/25**.

## Produção (2026-12-09)

- Commit `d32ff2f` sobre `1b41ca3`; árvore remota com **0 `secrets.json`**; deploy confirmado buscando `/` (a guarda `emp||!(S.p.renda>0)` presente na página servida) e `/api/health` 200.
- Sonda sem renda (payload sem `renda`, Dolphin Mini GL, limite R$ 2.000): HTTP 200; o caminho de dados do plano está inalterado no servidor — `installment_share_income` finito, calculado com o default documentado do servidor (a página é que omitia a chave), como antes da rodada.

## Gate de integridade

Diff profundo das 18 personas + 5 sondas + 16 valuations (`rodada25_raw/` × `rodada26_raw/`): **nenhum nº 1, top-3, âncora ou carro do plano mudou; as 16 valuations são byte a byte idênticas.** As diferenças numéricas que existem são todas do **giro semanal das taxas do BCB** entre as capturas (semana 2026-11-17→24 substituída por 2026-11-18→25; `fetched_at` 08/12 → 09/12): parcelas, juros, TCO e textos derivados se moveram poucos reais, e em 5 personas os limiares de corte de bolso viraram — o maior movimento é o HB20 Platinum do Rafael (32 → 59), cujos próprios ajustes documentam a causa (em 72x a parcela se aproximou do limite dele e o corte "não cabe" encolheu de R$ 909 para R$ 187). É o mesmo ruído de fundo registrado nas rodadas 23–25; a rodada não toca código de servidor, logo nenhum byte da API pode ter mudado por ela. Os efeitos da rodada 25 (picapes do João, avisos de categoria, "cabe à vista", piso do selo, teto de 300 km) foram reconferidos no diff e seguem intactos.

## Fora desta rodada

- Nenhuma persona foi pontuada (a superfície nova é só a ausência de um texto; os payloads da API não mudam).
- A observação do `parcMax` nulo em `oPag` (acima) fica como item registrado, sem correção.
