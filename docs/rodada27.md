# Rodada 27 — Sem limite de parcela informado, nada de "acima do limite"

**Origem:** observação registrada (e não corrigida) na rodada 26. Em `oPag`, `over = ch.parc > S.p.parcMax + 1` sem guarda: com o limite de parcela em branco/nulo, `null + 1 = 1` em JS e **qualquer** parcela acima de R$ 1 virava "acima do limite" — o callout do plano imprimia "Passa R$ \<parcela inteira\> do seu limite" para um limite que o comprador nunca informou. Mesma classe do furo da renda da rodada 26 (campo do usuário sem guarda), outro campo. Breno aprovou a correção em 2026-12-09 ("Por favor").

## Correção (só `web/index.html`)

Padrão idêntico ao da rodada 26: sem o campo positivo, a afirmação some.

1. **oPag (o defeito):** `temL = S.p.parcMax > 0` e `over = temL && ch.parc > S.p.parcMax + 1`. Sem limite, some a afirmação de excesso e a classe `warn` que vinha dela. Com limite informado, comportamento byte a byte igual (excesso quando parcela > limite + 1).
2. **oPag, mesma cadeia — campo-limite irmão:** o ramo do teto de preço, `F.P > S.p.orc`, assumia `orc` informado: sem teto, comparava com `null` e imprimia "passa R$ \<preço inteiro\> do seu teto de preço de —". Agora exige `S.p.orc > 0 &&`. Corrigir só o `over` teria feito desse ramo o destino de quem não informou limite nenhum — e ele já era alcançável hoje por quem informou parcela máxima mas não o teto.
3. **oPrazos (dica):** "O menor prazo que cabe no seu limite é…" disparava sempre que existia prazo menor, porque o servidor marca **todos** os prazos como `cabe` quando não há `parcMax` (`insights.py`) — a frase afirmava um limite inexistente. A dica agora exige `S.p.parcMax > 0`, como já faziam `parcWarn` e o `over` do `oHero`.

## Varredura de irmãos (conferidos, já protegidos, sem mudança)

- `parcWarn` (`!S.p.parcMax` → `''`), `over` do `oHero` (`S.p.parcMax &&`), "(seu limite …)" do cartão de resultados (truthiness), linha do seminovo no destravar (`!S.p.parcMax || …`), `overI` da L639 (ternário), sugestão de entrada (`parc > 0`), `entradaRefPreco` e `cmpVerdict` para `orc` (`> 0` / `&&`), e a etiqueta "passa do limite" da tabela de prazos (flag do servidor, verdadeira só com limite). Fora da classe: os `limite_mensal` de assinatura são limiar calculado pelo servidor, com guarda própria — não são campo do usuário.

## Testes

- `tests/test_round27.py` (5 testes node, padrão das rodadas 21–26): executa `oPag` e `oPrazos` da própria página — `parcMax` `''`/`0`/`undefined`/`null` sem nenhuma afirmação de limite nem de teto (ramo final "Cabe no seu orçamento.", callout `good`); com limite, os ramos conferem exatamente como hoje (parcela 2.103 × limite 2.000 → "Passa R$ 103 do seu limite."; teto 100.000 × preço 118.990 → "passa R$ 18.990 do seu teto de preço de R$ 100.000"; dica dos prazos presente com limite, ausente sem). Contra a página **sem** a correção, 4 dos 5 testes falham (só o ramo com limite passa, como esperado).
- Suíte local completa: **794 verdes, 25 pulados** (os vivos). Suíte viva: **25/25** antes e depois do deploy.
- Ajuste de teste da rodada 26: o stub de `oPrazos` em `tests/test_round26.py` não informava `parcMax`, e com a dica agora condicionada ao limite o teste dela quebrava ("dica missing"). O stub passou a informar `parcMax: 3000` (ambos os prazos do stub cabem nele, coerente com os flags `cabe`) — o que o teste guarda, as frases de renda dentro da dica, não mudou. Commit de ajuste logo após o doc, mesma árvore.

## Produção (2026-12-09)

- Commit `e8f8251` sobre `4b229c0`; árvore remota com **0 `secrets.json`** (208 arquivos). Deploy confirmado buscando `/`: as três guardas presentes na página servida (`temL=S.p.parcMax>0`, `S.p.orc>0&&F.P>S.p.orc`, `dica=S.p.parcMax>0`); `/api/health` 200.

## Gate de integridade

Diff profundo das 18 personas + 5 sondas + 16 valuations (`rodada26_raw/` × `rodada27_raw/`, script `rodada27_diff.py`): **PASSOU LIMPO — nenhuma diferença** fora de `updated_at`, nem mesmo o ruído semanal do BCB (capturas no mesmo dia, mesma semana de taxas). Nº 1 (id e nota), top-3, âncora, carro do plano e valuations idênticos em tudo — esperado: a rodada não toca código de servidor, logo nenhum byte da API pode ter mudado por ela; a mudança vive só no render da página para quem não informou limite.

## Fora desta rodada

- Nenhuma persona foi pontuada (todas informam `parcMax`; a superfície nova é só a ausência de afirmações falsas para quem não informa limite/teto).
