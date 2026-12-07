# Rodada 15, fase 2 — itens 5, 6, 9 e 10

Decisões e números. Fase 1 (itens 1–3) está em `tests/test_round15_push_a.py`; itens 4, 7 e 8
ficam para a fase 3.

## 5 — Explicar o orçamento na tela

DECISÃO: manter o teto de poder de compra (`limite_preco` = entrada + troca + o que a parcela
máxima financia em até 72x), sem hard-cap no `orc` — o hard-cap requebraria o João (R$ 35 mil +
R$ 150 mil de troca contra um teto de R$ 150 mil). Mas o carro acima do teto informado nunca
mais aparece em silêncio: o cartão carrega `orc_explicacao` (e o texto entra em `warn`).

- Preço efetivo acima do `orc`, dentro do teto: "Passa R$ X do teto de R$ Y que você informou,
  mas aparece porque cabe no que você pode pagar: entrada de R$ ... (dinheiro + troca) e parcela
  de até R$ ... em até 72x, teto de R$ ...."
- Preço de tabela acima do `orc`, preço efetivo abaixo (desconto de venda direta): o motivo é o
  desconto, não o teto — "O preço de tabela (R$ 220.490) passa R$ 20.490 do seu teto de
  R$ 200.000, mas com o desconto de venda direta (18%) sai por R$ 180.802 — abaixo do teto."
  (Irene, Toro Volcano.)
- Acima do teto de poder de compra também: continua o corte com explicação, como antes.

## 6 — Uber Comfort em R$/mês + o nº 1 e a parcela de 48x

### (a) Ganho do Comfort — estimativa rotulada, não tabela de tarifa

Não há fonte sólida brasileira com o prêmio do Comfort por km: a Uber não publica tarifa
por km por categoria no Brasil. O que existe:

- Uber (uber.com, "Introducing Comfort"): a viagem Comfort custa **1,3x** a do UberX.
- Guias independentes (Gridwise, RideWise 2026): Comfort paga **20% a 40%** a mais por viagem.
- Base de faturamento: estimativa da Uber para o Rio, **~R$ 8.220/mês** para 50 h/semana
  (Serasa, citando a Uber), escalada pelos km do motorista contra **~4.400 km/mês** do estudo
  do TST (8 h/dia x 22 dias a 25 km/h).
- Parcela de chamados Comfort: **não há dado publicado** — o cálculo usa a hipótese explícita
  de 1 em cada 3 viagens, e o ganho é dado também por cada 10% de viagens Comfort, para o
  motorista reescalar.

Para o Anderson (6.000 km/mês): base ~R$ 11.209/mês no X; ganho **~R$ 934/mês** (faixa
R$ 747–R$ 1.121, prêmio 20–30%), ou ~R$ 280/mês por cada 10% das viagens como Comfort.
Exigências da categoria (Uber): 100 viagens e avaliação mínima 4,85. O bloco `comfort` da
resposta traz o carro, o prêmio, as fontes e a hipótese; o melhor carro Comfort do ranking
(Anderson: Onix Plus) é o da conta — o carro escolhido em geral não é Comfort (o HB20
Platinum, nº 1 na rodada 14, não é).

### (b) O nº 1 e a parcela de 48x

REGRA: o nº 1 é o melhor carro cuja parcela no prazo escolhido (padrão 48x) cabe no limite.
Se nenhum carro próximo do topo cabe, o nº 1 continua sendo o melhor match e a resposta diz
qual prazo ele precisa (`prazo_primeiro`, com o melhor carro que cabe em 48x quando houver
um a até 10 pontos do topo).

Implementação pelo escore, para a nota exibida continuar ordenando a lista: o corte de quem
só cabe em prazo maior passou de 2 pontos (fator .975) para ~8 pontos (fator .90). Um carro
próximo (até ~8 pontos) que cabe em 48x passa o nº 1; um match bem melhor fica no topo e a
resposta nomeia o prazo. Cada rec carrega `prazo_cabe` (menor prazo que cabe; 0 = à vista;
nulo = nem 72x cabe) e `parc_72x`.

Verificado na rodada 14: só Anderson e Rafael têm o nº 1 fora de 48x, e nos dois não há
nenhum carro próximo do topo que caiba em 48x — Anderson: o melhor que cabe em 48x é o
Kwid E-Tech (nota 54, elétrico sem recarga em casa) contra 78 do nº 1; Rafael: nenhum
automático cabe em 48x (o melhor é um manual, nota 27, contra 66 do nº 1). Promovê-los a
nº 1 seria recomendar um carro muito pior só pelo prazo. Nos dois casos vale o fallback:
o nº 1 fica e a resposta diz o prazo (Anderson: 72x R$ 2.056 na rodada 14; Rafael: 72x
R$ 2.057).

## 9 — "Quanto de entrada para o 48x caber" + o PHEV da Renata

### destravar

`unlock()` devolvia `None` sempre que algum dos 5 primeiros cabia em tudo — e caber em tudo
incluía caber num prazo maior ("precisar de prazo maior" é corte suave). O Rafael ficava sem
resposta embora a conta existisse (`extra`, em `insights.py`). Agora: só devolve `None` quando
o prazo escolhido também cabe; se o melhor match só cabe num prazo maior, o `destravar` volta
com o texto certo ("cabe no seu limite em 72x; para a parcela caber em 48x:") e as opções de
prazo maior + a entrada extra para o 48x (mesma regra do passo de pagamento). Vale também
para o Anderson. Quando nem 72x cabe, o texto diz isso em vez de afirmar que cabe.

### PHEV da Renata

O bloco `versoes` já trazia a comparação PHEV x Pro (prêmio R$ 40.000, economia de
combustível, meses para pagar) e a conclusão "não se paga em 4 anos" — mas a economia era
calculada como se o PHEV nunca carregasse: a Renata tem garagem e `recarga: false`, e o
código usa 10% dos km na tomada nesse caso. Quem tem garagem instalaria a tomada. Agora a
opção PHEV traz também o cenário com recarga em casa (`dif_combustivel_mes_com_recarga`,
`meses_para_pagar_com_recarga`, `com_recarga_texto`), e a conclusão cita a economia em
R$/mês nos dois cenários.

**Correção (rodada 17, item 10): os números desta seção estavam errados.** A versão
anterior citava "sem recarga, economiza ~R$ 456/mês e se paga em ~7,3 anos; com recarga
em casa, ~R$ 736/mês e ~4,5 anos" — esses eram os números LOCAIS, calculados com os
consumos estimados do catálogo local (Pro 9,5 km/l; PHEV 15,0 km/l). O ao vivo diz
R$ 67/mês e R$ 478/mês, e o ao vivo está certo: a produção usa os consumos oficiais
Inmetro PBEV (tabela `pbev_consumption`, `consumption_source: inmetro_pbev`), e o
banco local não tem essas linhas (0 linhas aprovadas) — por isso o local diverge
do ao vivo. A fórmula é a mesma nos dois lados; o que muda são os insumos.
Reconta com os insumos da produção (Renata: 1.800 km/mês, uso misto; gasolina GO
R$ 6,46 — ANP, semana 29/11–05/12/2026; kWh em casa R$ 0,95, kWh público R$ 2,00):

- **Pro 1.6 Turbo:** 11,11 km/l (PBEV) → R$ 6,46 / 11,11 ≈ R$ 0,5815/km → ~R$ 1.047/mês
  (ao vivo, exato: R$ 1.046,52/mês).
- **PHEV sem recarga** (10% dos km na tomada, a preço público): 0,1 × 18,5/100 × 1,1
  × R$ 2,00 + 0,9 × R$ 6,46 / 11,545 ≈ R$ 0,5443/km → ~R$ 980/mês →
  **economiza ~R$ 67/mês** (ao vivo, exato: R$ 66,76); o prêmio de R$ 40.000 se paga em
  40.000 / 66,76 ≈ 599 meses (~50 anos).
- **PHEV com recarga em casa** (66% dos km na tomada, a R$ 0,95: 80 km de
  autonomia × 22 dias × 0,8 × 0,85 / 1.800 km): 0,6649 × 18,5/100 × 1,1 × R$ 0,95
  + 0,3351 × R$ 6,46 / 11,545 ≈ R$ 0,3161/km → ~R$ 569/mês →
  **economiza ~R$ 478/mês** (ao vivo, exato: R$ 477,62); 40.000 / 477,62 ≈ 84 meses (~7 anos).

A conclusão não muda — fora dos 4 anos dela nos dois casos (sem contar o custo de
instalar a tomada, não precificado aqui) — mas os valores certos são R$ 67/mês e
R$ 478/mês, não R$ 456/mês e R$ 736/mês. O teste
`tests/test_round17_push_d.py::test_phev_fuel_math_matches_live_numbers` trava
a conta com os insumos PBEV (a nível de `fuel_cost`: o catálogo local ainda
traz as estimativas, então um teste a nível de `versoes` travaria os números
errados).

## 10 — Reordenação do ranking (José e Lucas)

### Sr. José — o City perdeu para o Tiggo 7 por um corte, não por dado

| | Rodada 13 | Rodada 14 |
|---|---|---|
| City Sedan EX, nota base | 87 | 88 |
| City, ajustes | — | "categoria abaixo do seu carro atual" −11; "cabe em tudo" +4 |
| City, nota final | **87 (#1)** | **81 (#3)** |
| Tiggo 7 Sport, nota base | 80 | 80 |
| Tiggo 7, nota final | 80 | **85 (#1)** |

A nota base do City até subiu (revenda 10,8% → 9,4% a.a., 121 → 186 anúncios). O único
motor da troca foi o corte de categoria `.87`, que estava dormente na 13 e disparou na 14:
o portão do corte ("só empurra para cima se o comprador pode pagar ≥3 carros da classe do
carro atual") usava `orc` na 13 (R$ 160 mil: só o Tiggo 7 ≤ R$ 160 mil → portão fechado,
sem corte) e passou a usar `limite_preco` na 14 (~R$ 191 mil: Corolla GLi, Corolla XEi e
Tiggo 7 → portão aberto, corte ativo). Ou seja: a mudança de orçamento da rodada 14
ativou um corte que pune o City por ser um sedã compacto um degrau abaixo do Corolla do
José — e 11 pontos é mais que a diferença de atributos (o City é bom/ótimo em tudo que
ele prioriza; o Tiggo 7 é médio em segurança e fraco em desempenho).

CORREÇÃO: o peso do corte agora escala com o tamanho do degrau — um degrau (City após
Corolla, T-Cross após Compass) custa ~4 pontos (fator .95, igual ao corte-irmão "custa
menos da metade do orçamento"); dois ou mais degraus (um minicar após um SUV médio)
mantêm os .87. O portão continua usando o teto de poder de compra: voltar o portão para
o `orc` quebraria o João (a Montana subiria acima da Ranger). Efeito: City 88 − 4 + 5 =
89, de volta ao nº 1; o Tiggo 7 fica em 85. Efeito colateral conhecido: o T-Cross do
Dr. Paulo (base 86, um degrau abaixo do Compass) passa o Tiggo 7 (base 77) — a base maior
vence, que é o comportamento pretendido; os modelos que ele esperava (Compass, Taos,
Kicks) continuam fora do top 8, o que é o item 8 (fase 3). O EX2 do Marcos (dois
degraus abaixo do Tucson) mantém o corte cheio (−10) e fica abaixo do King.

### Lucas — reordenação explicada, sem mudança de peso

| | Rodada 13 | Rodada 14 |
|---|---|---|
| 208 Style, nota base | 72 | 72 |
| 208 Style, nota final | 72 (#1) | 77 |
| HB20 Comfort, nota base | 78 | 80 |
| HB20 Comfort, ajustes | "Custa R$ 1.140 a mais que o limite de R$ 95.000" −4 | "cabe em tudo" +5 |
| HB20 Comfort, nota final | 74 (#3) | **85 (#1)** |

O 208 não perdeu ponto nenhum (72 → 77 com o bônus de "cabe em tudo"). O HB20 ganhou
+9 por duas mudanças intencionais da rodada 14: o corte de `orc` sumiu (o teto passou a
ser o poder de compra: R$ 25 mil + troca de ~R$ 38 mil + financiamento) e a lista passou
a ser ordenada pela nota exibida — na 13 a lista nem estava ordenada (o HB20, com 74,
estava em 3º atrás do 208, com 72). A base do HB20 subiu 78 → 80 com dado novo (revenda
bom → ótimo, 237 anúncios). Nada aqui é sobrepeso de código a corrigir.

### O que NÃO foi "corrigido"

A depreciação medida mexeu com a base maior de anúncios (Saveiro 13,8% → 8,7% a.a.,
Strada 11,8% → 10,4%; típico 11,8% → 10,4%) — o mercado se movendo, não bug. Nenhum
peso foi ajustado para compensar movimento de dado.

### Nota sobre os testes (isolamento do banco de teste)

Os testes de `tests/test_round15_push_b.py` (13) passaram sozinhos, mas dois falharam na
suíte completa — e a causa é estado compartilhado entre módulos, não o código. A suíte
compartilha um único banco sintético (o `CARROCERTO_DB` é fixado na importação de
`app/config.py`, então vale o valor do primeiro módulo importado) e `test_rates.py` tem
um fixture `live` que grava um falso snapshot do Banco Central na tabela `market_rates`
(Banco GM 1,17%/mês, Banco RCI 1,01%/mês, média 1,96%) — e ele fica lá para o resto do
processo. Todo `simulate` depois dele usa a taxa do banco da montadora: a parcela do
Kwid cai R$ 2.111 → R$ 1.722 e o nº 1 do Anderson (Onix Turbo AT, Banco GM) passa a
caber em 48x (R$ 2.172). Por isso os dois testes do item 6b fixam o mecanismo com um
estado fabricado sem troca (orc R$ 200 mil, parcMax R$ 1.400, R$ 10 mil de entrada):
R$ 1.400 está abaixo da 48x do Kwid nas duas taxas que a suíte pode deixar (R$ 2.111 na
taxa de mercado, R$ 1.722 com o snapshot), então `prazo_primeiro` dispara e o corte
custa ≥ 4 pontos em qualquer um dos dois ambientes. Anderson e Rafael ficam como
checagem de coerência (se o nº 1 estoura, `prazo_primeiro` existe; se cabe, é `None`) e
os números deles são verificados ao vivo, contra o aplicativo publicado — que usa o modo
`median` e o banco real, onde essa deriva de teste não existe. Armadilha encontrada no
caminho: um módulo de teste que não define `CARROCERTO_DB` (como `test_persona_fixes.py`)
importado antes de qualquer módulo que defina faz a suíte rodar contra o banco de
desenvolvimento (`carrocerto.db`) — os valores de lá (troca R$ 43.491) não são os do
banco de teste.
