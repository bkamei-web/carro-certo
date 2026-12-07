# Rodada 18 — fase 4 (itens 4, 6, 10 e 12)

Diagnósticos e implementações dos quatro itens aprovados por Breno para esta
fase. Itens 1, 2, 3, 5, 7, 8, 9 e 11 não foram tocados (o item 5, rede de
concessionárias, continua HELD — nenhum arquivo de rede foi alterado).

## Item 4 — Dr. Paulo: DIAGNÓSTICO, sem mudança de ranking

Pergunta: por que o Compass Sport dele está em 49º (75) e o nº 1 é o Tiggo 7
Sport (R$ 139.990, 86), um carro de outra faixa para um comprador de R$ 240 mil?

Resposta (resposta ao vivo da rodada 17, `rodada17_raw/paulo.json`):

- O Compass Sport **não sofre nenhum corte** (`adjustments` só tem o bônus
  +5 de "cabe em tudo"). Não há corte de preço indevido para CNPJ: o preço
  efetivo é o de tabela (R$ 174.990, vd 0 — não há faixa documentada para o
  Compass), está dentro do teto de R$ 240 mil, a compra é à vista
  (R$ 80 mil + troca cobrem), e o corte "categoria abaixo" não dispara
  (R$ 174.990 > 50% do orçamento).
- A nota 75 é `priority_score` 70 + 5. O fit dele é genuinamente mais fraco:
  custo mensal **médio** (R$ 4.494/mês contra típico de R$ 4.314), segurança
  **média** (sem Latin NCAP recente; teto do atributo sem teste), espaço
  **fraco** (porta-malas de 410 L contra típico de 499 L dos SUVs médios),
  revenda **média** (12,3%/a), avaliações/tech/desempenho **bons**.
- O Tiggo 7 Sport tem `priority_score` 81 (custo mensal **ótimo**,
  R$ 3.661/mês; avaliações **ótimas**) → 86. O Tiggo 5X Pro tem priority 84.
- As versões caras do Compass não mudam o quadro: o Longitude (R$ 199.990)
  tem priority 67 e nota 72 (custo mensal R$ 5.018/mês).

Conclusão: é atributo genuíno, não corte indevido. O Tiggo liderar é honesto
e o Compass já aparece como primeiro cartão via âncora. **Nenhuma mudança de
ranking foi feita.**

## Item 6 — Eduardo: display apenas (implementado)

(a) `fora_do_teto`: quando o preço efetivo passa do teto digitado **e** do
teto de bolso (`limite_preco`) — ou seja, o corte de acessibilidade é real —
o cartão ganha uma linha de uma frase: "Fora do teto: R$ 223.790 contra o
teto de R$ 175.000 que você informou — e acima do que cabe no seu bolso
(R$ 216.352 com a sua entrada e parcela)." É o caso do Corolla Cross XRX
Hybrid (na rodada 17: 79º, nota 30; a reportagem o citou como 70º/35, que é
a posição do XRE 2.0 — o XRX Hybrid é o de R$ 223.790). Carros acima do teto
digitado mas dentro do bolso continuam só com a `orc_explicacao` da rodada
15. Sem mudança de nota, corte ou preço.

(b) Seminovo inexistente: `insights.used_instead` agora diz "ainda não há
seminovo deste modelo na base — modelo novo demais" (o Yaris Cross não tem
linha em `used_families.csv`), em vez de só "não está na tabela". Nenhum
preço de seminovo é estimado/inventado.

## Item 10 — Irene: vazamento localizado e escopo reaplicado (implementado)

Contagem de "21,5" na resposta: 44 (rodada 15) → 8 (rodada 16) → **11
(rodada 17)**. As **3 menções novas** da rodada 17 são os rótulos de
`referencia` (item 6 da rodada 17) em três cartões da Strada (Ultra, Volcano
CVT e Freedom): a faixa publicada mais próxima delas é os 21,5% da Strada
Endurance para produtor rural — exatamente o % que a Irene digitou. Num
cartão onde **nenhum** desconto é aplicado, a referência repete o número
dela e lê como o desconto dela se espalhando.

Correções em `vd_card`:
1. O aviso do % digitado agora aparece **só no cartão do carro escolhido**
   (documentado ou não); a regra é explicada uma vez acima da lista (o
   `vdNote` da web já carrega o aviso do carro escolhido via bloco CNPJ).
   Antes, 5 cartões documentados não-escolhidos carregavam o aviso (Toro
   Ultra, Ranger XLS, Ranger XLT, Hilux SR, Amarok). Os cartões continuam
   mostrando pct/digitado/faixa como números.
2. A `referencia` é suprimida para o comprador quando a faixa de referência
   é exatamente o % que ele digitou (min == max == digitado) — é o caso dos
   três cartões da Strada. A referência da SRV do Valdir (9,6% contra os
   23% digitados) não é afetada.

Resultado esperado na resposta da Irene: "21,5" só no aviso do carro
escolhido (cartão da Toro Volcano), na cópia da âncora e no bloco CNPJ —
3 menções, travadas por guarda na suíte dourada
(`test_irene_215_mentions_scoped_to_chosen_car`).

## Item 12 — Sônia: DIAGNÓSTICO + explicação (implementado, display)

Pergunta: o Versa está sendo pontuado pelo preço cheio em vez do preço com
isenção PcD?

Resposta: **não.** `neg_price()` aplica `pcd_exemption()` antes de qualquer
uso no ranking, então os dois são pontuados pelo preço isento (rodada 17 ao
vivo): Onix R$ 111.990 → **R$ 95.750,70** isento, nota 83; Versa Sense
R$ 119.990 → **R$ 103.190,70** isento, nota 82. Os dois têm o mesmo
`priority_score` (81); o ponto de diferença vem do corte de bolso (−3 no
Onix, 37% da renda; −4 no Versa, 39%), porque o custo mensal do Versa é
genuinamente maior (R$ 2.677 contra R$ 2.516/mês), reflexo do preço isento
maior. Não há correção de preço a fazer.

O que faltava era a explicação: uma versão de frota/PcD ("Sense") que
termina a até 5 pontos do nº 1 para um comprador PcD agora mostra no próprio
cartão (`pcd_explicacao`) por que o nº 1 lidera, com os dois preços isentos
nomeados. Display apenas — nenhuma nota muda.
