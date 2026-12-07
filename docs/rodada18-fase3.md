# Rodada 18, fase 3 — Yuan Plus/Pro (item 3) e a preferência da Renata (item 8)

Fase 3 da rodada 18 (aprovada pelo Breno): só os itens 3 e 8 da lista
priorizada da rodada 17. O item 5 (rede de concessionárias) continua RETIDO
e não é tocado aqui.

## Item 3 — as "duas linhas do Yuan Plus" do Marcos: diagnóstico

A rodada 17 relatou duas linhas do Yuan Plus no ranking do Marcos: 24º
(nota 70) com 250 km e 28º (nota 67) com 378 km. Investigando o catálogo e
a resposta ao vivo, **não há duplicidade**: são dois modelos diferentes da
BYD, e o relatório da 17 leu "Yuan Pro" como se fosse uma versão de entrada
do Yuan Plus.

| Linha | Modelo | Versão | Preço | Bateria | Autonomia PBEV | Consumo PBEV |
|---|---|---|---|---|---|---|
| 24º (70) | Yuan **Pro** (`byd-yuanpro`) | EV | R$ 182.990 | 45,12 kWh | **250 km** | 0,51 MJ/km = 14,2 kWh/100 km |
| 28º (67) | Yuan **Plus** (`byd-yuanplus-awd`) | AWD 2027 | R$ 269.990 | 74,88 kWh | **378 km** | 0,58 MJ/km = 16,1 kWh/100 km |

Fontes oficiais (Inmetro PBEV / fichas técnicas da BYD Brasil, revisadas em
09/07/2026): o Yuan Pro GS 290EV tem autonomia PBEV de 250 km e consumo de
0,51 MJ/km; o Yuan Plus GS 560EV (AWD 2027) tem 378 km e 0,58 MJ/km.

Correção feita: o Yuan Plus já estava certo (378 km / 16,1, corrigido na
rodada 17, item 8) e o alcance do Yuan Pro (250 km) também estava certo —
o único número fora da fonte era o **consumo do Yuan Pro: 14,5 → 14,2
kWh/100 km** (0,51 MJ/km × 100 ÷ 3,6 = 14,17 ≈ 14,2), agora alinhado ao
PBEV. Nenhuma linha foi removida e nenhuma posição foi forçada: com custo
de ~R$ 6.298/mês e depreciação medida de 15,6%/ano, o Yuan Plus AWD em
~28º para o Marcos é honesto. Os testes em
`tests/test_round18_phase3.py` travam os dois modelos e os dois números
oficiais.

## Item 8 — a âncora da Renata passa a ser a Spin que ela pediu

A causa-raiz é a mesma do Eduardo antes da rodada 17: a preferência
declarada na entrevista (a Spin é o carro da família, o carro que ela
pergunta) nunca chegava ao payload — o payload dela enviava `car: null`.
Sem sinal específico dela, os carros de 7 lugares empatavam em 45 pontos
de âncora e o desempate pela nota escolhia, ao vivo, a Tiggo 8 Pro (91)
contra a Spin Premier dela (89).

O tratamento é o mesmo do Eduardo (rodada 17, item 3), com o campo que o
wizard usa para o carro escolhido/perguntado: a chave **`car`** do payload
do simulate — a mesma das sondas `fernanda_city_chosen.json` ("car":
"honda-city-ex") e `cicero_strada_chosen.json` ("car":
"fiat-strada-endurance"). A suíte dourada agora envia a Renata com
`car: "gm-spin-premier"` (mapa `CHOSEN` em
`tests/test_golden_personas.py`), a versão da Spin que lidera o ranking
dela. Nenhuma mudança de código do app foi necessária — o sinal de carro
escolhido (+40) já existia desde a rodada 16; faltava a preferência chegar
ao payload.

Resultado esperado: a Spin Premier é a âncora (motivo "Você escolheu este
carro."), o ranking **não muda** — a Tiggo 8 Pro continua nº 1 ao vivo e
passa a ser a alternativa racional ("vale olhar também"). A expectativa
antiga registrada na suíte (`ANCHOR_LIVE` rodada 16: Renata ancora
`chery-tiggo8-pro` ao vivo) foi atualizada de propósito, como a 17 fez com
o Eduardo; a âncora ao vivo é travada em `tests/test_live_anchor.py`.
