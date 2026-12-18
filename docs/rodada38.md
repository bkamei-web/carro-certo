# Rodada 38 — O card compara grandezas iguais: parcela × limite, e cada número mensal com seu rótulo

Origem: relato do Breno em 2026-12-18 12:16, com prints de produção do
app no celular dele: **"O valor objetivo de custo mensal é 3500 e depois
no card mostramos 6000 a distância é grande e confunde."**

## Diagnóstico (verificado em produção e no código)

O cenário do print foi reproduzido ao vivo via `POST /api/simulate`
(parcMax 3500, entrada não informada → 0, kmMes ≈ 1.100, SUV, capital,
PF, 38 anos): Hyundai Creta Comfort 1.0 Turbo (R$ 156.590) com
**parcela R$ 4.294 em 48x, "sai do bolso" R$ 6.027, "custo para ter"
R$ 4.080** — os três números do print, com o aviso idêntico ao da tela
("Parcela estimada de R$ 4.294 em 48x passa R$ 794 do seu limite de
R$ 3.500; em 72x fica R$ 3.186 e cabe").

Definição exata de cada número mensal exibido:

| Número | Definição | Onde |
|---|---|---|
| Objetivo do usuário (`parcMax`) | O fluxo pergunta **como parcela**: formulário completo "Parcela máxima confortável"; fluxo rápido "Parcela-alvo por mês (opcional)" com a dica "Só se você já pensa em parcela…". O motor só o compara com a parcela (cortes de acessibilidade). | `web/index.html` (586, 1082, 1122); `app/pricing.py:1467+` |
| Parcela estimada (`parc_est`) | Financiamento de (preço efetivo + emplacamento − entrada em dinheiro + troca) à taxa do plano, no prazo escolhido pelo comprador (padrão 48x), com IOF e tarifas. | `app/pricing.py:1446` |
| "Sai do bolso no 1º ano" (`bolso_mes`) | `parc_est + (seguro + IPVA do 1º ano + combustível + revisões)/12` — desembolso mensal estimado do 1º ano. Para o carro do plano, `main.py:1616` usa a opção de pagamento escolhida (mesmo conceito). | `app/pricing.py:1928`, `app/main.py:1600` |
| "Custo para ter" (`own_month`) | Média econômica mensal no horizonte (padrão 4 anos): perda de valor até a revenda + rendimento que o dinheiro teria aplicado (CDI líquido) + IPVA + seguro + combustível + revisões + emplacamento, ÷ meses. **Não** é desembolso: troca os juros da parcela pelo custo de oportunidade. É a régua de comparação do app. | `app/pricing.py` `own_cost_month()` |
| Barra inferior | `costs.monthly.total` do **carro do plano** (no print, o Basalt, R$ 4.199) — mesmo conceito do bolso, de outro carro que não o do card aberto. | `web/index.html:1285`, `app/main.py:1600` |

**O problema, com precisão:** nenhum número está errado. O usuário
informa UM objetivo mensal; a pergunta o formula como parcela, mas o
card destacava um custo total de outra natureza (`bolso_mes`) e
imprimia "(seu limite R$ 3.500)" **na mesma linha**, convidando a
comparação 3.500 × 6.027 entre grandezas diferentes. Um terceiro
conceito "/mês" (`own_month`) convivia no mesmo card sem qualificador
que o distinguisse, e a barra inferior mostrava um quarto valor mensal
(o bolso de outro carro). Some-se a redundância da nota da lista:
"**Parcela do primeiro da lista:** O primeiro da lista, o Hyundai
Creta…" (rótulo do `web/index.html:687` + texto de
`app/main.py` `prazo_primeiro.texto`, que já abre com "O primeiro da
lista, …").

## Veredito do Agente Breno

**Aprovaria com ajustes** — correção só de apresentação, dentro da
autoridade de código do agente (backup + protocolo):

- Critérios 4 (transparência numérica) e 5 (simplicidade ou
  abandono): o próprio fundador, testando no celular, leu o objetivo
  como "custo mensal" e achou o card confuso; o comprador que compara
  3.500 com 6.027 conclui "não cabe" e pode abandonar um carro que
  cabe em 72x.
- Ajuste do agente sobre a proposta (a): o destaque vira a parcela
  **somente quando há limite informado**; sem `parcMax`, o card segue
  como estava (não há objetivo contra o qual comparar, e o bolso é o
  número de caixa, coerente com o hero da página do plano).
- **Fora de escopo (metodologia — decisão do Breno, NÃO implementado):**
  redefinir o objetivo do usuário de limite de parcela para teto de
  custo mensal total. O `parcMax` alimenta cortes de nota
  (`app/pricing.py:1467+`); mudá-lo muda metodologia e notas. Fica
  registrado como pergunta aberta: a pergunta do fluxo promete
  "parcela" — se um dia o objetivo passar a ser custo total, é
  decisão dele.

## Backup (antes de qualquer mudança)

Snapshot pré-rodada verificado: tag `backup-2026-12-18-e29c845`
(anotada, objeto `65ee830e…` → commit `e29c845…`), arquivo local
`backups/carro-certo-codigo-2026-12-18-e29c845.tar.gz`, SHA-256
`9298ad4d…` — registrado em `backup-codigo.md` (217 arquivos, 0
`secrets.json` conferido por três vias). Baseline de produção
pré-deploy capturada em `rodada38_pre/` (18 personas + sondas +
avaliações).

## O que mudou (só `web/index.html`)

1. **Destaque do card comparável ao objetivo.** Com limite informado
   (`parc_est` > 0 e `parcMax` > 0), o número em destaque passa a ser
   a **parcela estimada** no prazo escolhido, com o veredito entre
   iguais: "parcela estimada em 48x · passa R$ 794 do seu limite de
   R$ 3.500; em 72x fica R$ 3.186 e cabe" (ou "dentro do seu limite de
   R$ X"). O `bolso_mes` desce para linha secundária rotulada, com a
   composição declarada: "sai do bolso no 1º ano ~R$ 6.027/mês
   (parcela + seguro, IPVA, combustível e revisões)". Sem limite
   informado, a renderização é **byte-idêntica** à anterior.
2. **Rótulo do custo para ter.** A dica do card passa a "Custo para
   ter (média em N anos, com perda de valor): ~R$ X/mês" — N =
   horizonte informado (`c.anos`, padrão 4).
3. **Fim da duplicação.** A nota da lista mostra só o texto de
   `prazo_primeiro` ("O primeiro da lista, o …"), sem o rótulo
   "Parcela do primeiro da lista:" repetido.

Nenhum número, fórmula, nota, ordem, âncora ou avaliação muda: a
mudança é 100% no HTML servido; os payloads de `/api/simulate` não
contêm nenhum dos textos alterados.

## Testes

- Novos: `tests/test_round38.py` (5 testes, harness node sobre o
  próprio `carCard` da página): destaque=parcela com limite (acima e
  abaixo do limite), card sem limite byte-equivalente em comportamento
  (destaque=bolso, zero linguagem de limite), qualificador do custo
  para ter, e pin da não-duplicação do rótulo.
- Suíte local completa (estado canônico): **900 passed / 0 failed /
  25 skipped** em 859 s (895 da Rodada 37 + 5 novos). Log:
  `r38_suite.log`.
- Pins R26/R27 (página do plano: `oPag`/`oPrazos`) intactos — a rodada
  não toca nessas funções.

## Gate de integridade e verificação live

- Replay pós-deploy das 18 personas + sondas contra a baseline
  `rodada38_pre/` (`rodada38_run_post.py` + `rodada38_diff.py`):
  payloads idênticos fora `updated_at` — invariantes (#1 id+nota,
  top-3, âncora, carro do plano) iguais em todas as personas.
- Cenário do Creta reexecutado em produção pós-deploy com os mesmos
  valores (parcela 4.294 / bolso 6.027 / custo-para-ter ≈ 4.080) e a
  página servida conferida com o novo bloco do card.

## Não tocado

Coleta diária, ReefAPI, Apify, sweep do Instagram — nada alterado.
Nenhuma integração nova. `secrets.json` só local (árvore remota com 0
ocorrências, verificada no push).

## Commits

- Código + testes: `576762199d3000f05c65a48b104ddbe4040adeb8`
  (`web/index.html`, `tests/test_round38.py`) sobre `e29c845`.
- Documento: este arquivo, commit seguinte na `main`.
