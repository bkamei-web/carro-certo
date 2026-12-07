# Rodada 16, item 11 — a âncora do produto preferido ("o carro que você veio buscar")

A lista de recomendações brigava com o que o comprador declarou que quer: a Irene
via uma Toro flex em 1º quando veio buscar a diesel, o Cícero via a Saveiro em 1º
quando perguntou pela Strada, o João via a Ranger em 1º quando tem uma Hilux. A
âncora resolve isso na apresentação, sem tocar no ranking: o primeiro cartão é o
carro que melhor casa com a preferência declarada, com os números completos dele;
abaixo, 2–3 alternativas racionais ("vale olhar também"); depois, o ranking
existente, na mesma ordem e com as mesmas notas.

## Resposta (`POST /api/simulate`)

- `ancora`: o rec completo da âncora (o mesmo objeto que já está em `recs`, com
  `motivo` — uma linha — e `motivos` — todos os motivos que dispararam) ou `null`.
- `alternativas`: 2–3 entradas `{id, nome, versao, preco, preco_efetivo, parc_est,
  own_month, diferenca_mes, economia_mes, texto}`. `diferenca_mes` é a diferença
  com sinal em R$/mês do custo para ter (`own_month`) da alternativa menos o da
  âncora (negativo = economiza); `economia_mes` é o inverso. `texto` diz o que a
  alternativa perde/ganha em relação à âncora (lugares, combustível, carroceria,
  porta-malas/caçamba), só com campos do rec. Sem âncora, `ancora` é `null` e
  `alternativas` é `[]` e `recs` não muda em nada.

## A regra (`app/main.py`, `_anchor` / `_anchor_alternatives`)

Só do payload do simulate (p, u, f, c) + campos do rec. Pontos por rec:

| Sinal | Pontos |
|---|---|
| Carro nomeado explicitamente no pedido (`state["car"]`) | +40 |
| Mesmo modelo da troca (marca+modelo em `data/used_families.csv`) | +40 |
| Melhor carro da lista do Uber Comfort, só para motorista de aplicativo (`p.app`) — o carro que resolve o uso (rodada 18, item 1) | +40 |
| Combustível casa com `p.comb` (diesel→diesel; flex→flex; eletrificado→hev/phev/ev, o mesmo mapa que `recommend()` corta) | +25 |
| Precisa de 7 lugares (`p.sete_lugares`) e o rec tem 7+ | +25 |
| Desconto de venda direta documentado para esta versão e este comprador (o bloco `vd` do próprio rec) | +20 |
| Carroceria em `p.corp` | +10 |
| Lugares cobrem a casa (`seats >= p.pessoas`) | +5 |
| Preço efetivo cabe no teto (`preco_efetivo <= p.orc`) | +5 |

Âncora exige um sinal específico (carro escolhido, modelo da troca, carro
do trabalho, combustível, 7 lugares ou desconto documentado) de pelo menos
20 pontos e total de pelo menos 30. Empate em pontos é desempatado pela
nota do ranking e depois pelo menor custo mensal — com uma exceção
(rodada 18, item 2, a regra da versão): quando o empate é entre versões do
mesmo modelo e vem de uma preferência de modelo (o bônus de mesmo modelo
da troca), a âncora é a versão de entrada (menor preço efetivo), a versão
que o comprador compraria — não a que pontua 1 ponto a mais (João: Hilux
SR, não SRV). Entre modelos diferentes, a nota ainda decide (Renata:
Spin vs Tiggo 8 Pro). A regra nunca reordena nem recalcula `recs`: só lê.
Ver `docs/rodada18-ancora.md` para as regras da 18 e a decisão sobre o
ranking da Hilux.

Dois detalhes de juízo:

- **Subir de classe.** O bônus de "mesmo modelo da troca" só vale quando a classe
  da troca é a maior que o comprador marcou (`pricing.body_rank`). Quem marcou uma
  classe acima do carro que tem está subindo de tamanho — a Irene (Strada, picape)
  marcou `picapem`, então a Strada não ancora; o João (Hilux, picapem) já está na
  maior classe marcada, então a Hilux ancora.
- **Trocar de uso.** O bônus de "mesmo modelo da troca" nunca vale para um
  motorista de aplicativo (`p.app`): a troca é a ferramenta de trabalho sendo
  substituída, não o carro que ele veio buscar de novo (rodada 18, item 1 —
  Anderson: o Onix Plus que ele roda 6.000 km/mês não ancora; ancora o melhor
  carro da lista do Uber Comfort no ranking, o HB20S Limited ao vivo).
- **Desconto documentado, não digitado.** O % que o comprador digitou sozinho não
  é sinal — na rodada 15 ele foi aplicado a todo modelo sem faixa publicada. O
  sinal é existir faixa publicada para aquela versão: é o carro para o qual o preço
  com desconto é real. É isso que ancora a Toro Volcano diesel da Irene (18%
  publicado) e a Strada Endurance do Cícero (22,8% MEI publicado).

`p.uso` não é pontuado de propósito: nenhum campo do rec mapeia para ele de forma
limpa, e pontuar ("terra implica diesel") inventaria uma preferência não declarada.

## Resultados nas 5 personas (testes em `tests/test_round16_anchor.py`)

| Persona | Âncora | Por quê |
|---|---|---|
| Irene | Toro Volcano diesel (R$ 220.490, efetivo R$ 180.802) | 18% publicado + cabe no teto de R$ 200 mil |
| João | Hilux SR | mesmo modelo da troca |
| Eduardo | **nenhuma (fallback)** | ver abaixo |
| Cícero | Strada Endurance (efetivo R$ 90.316) | 22,8% MEI publicado |
| Renata | Spin ou Tiggo 8 Pro (7 lugares) | 7 lugares; o desempate é a nota — localmente a Spin LTZ, na produção 15 a Tiggo 8 Pro |

## Lacuna conhecida: Eduardo não ancora

O Eduardo perguntou pelo híbrido na entrevista, mas o payload dele tem `comb:
"indif"` e troca de Onix — nenhum sinal de híbrido chega ao simulate. A regra
não inventa a preferência: ele fica sem âncora. Para ancorar, o wizard precisa
perguntar sobre combustível (ou o Yaris Cross híbrido precisa virar o carro
escolhido). O teste `test_eduardo_no_anchor_hybrid_not_in_payload` trava esse
comportamento.

## Fragilidade conhecida

Irene: Volcano e Ultra diesel empatam em pontos de preferência (40/40 — os dois
têm os 18% publicados) e o desempate é 1 ponto de nota (93 vs 92 na produção 15).
Se os itens 1/2/8 da rodada 16 mexerem na nota e inverterem esse 1 ponto, a
âncora vira a Ultra diesel — ainda uma Toro diesel, mas o teste
`test_irene_anchor_is_toro_volcano_diesel` falha e precisa ser revisto.

## Tela (`web/index.html`)

`ancoraCard()` no início de `oCarros()`: o cartão da âncora (o mesmo `carCard`
do ranking, com selo "O carro que você veio buscar" + motivos) e a seção "Vale
olhar também" com as alternativas e o botão "Ver este" de cada uma. O ranking
abaixo continua igual. Sem checagem visual no navegador nesta entrega (subagente
sem navegador): a parte verificável é a API.
