# Frete de entrega do 0 km (estimativa)

O frete aparece no cartão do carro e no total do plano como uma linha separada,
nunca somado ao valor financiado: muitas marcas já incluem o frete no preço de
tabela, e o valor real varia por concessionária, rota e época.

## Tabela (`data/freight.json`)

Estimativa por macrorregião de destino (UF do comprador), em R$:

| Região | Base | + picape compacta | + picape média |
|---|---|---|---|
| Sudeste | 1.800 | 400 | 800 |
| Sul | 2.400 | 400 | 800 |
| Centro-Oeste | 3.200 | 400 | 800 |
| Nordeste | 4.200 | 400 | 800 |
| Norte | 6.000 | 400 | 800 |

## Fontes (dez/2026)

- PNCP, licitações 2026 (transporte de veículos 0 km, cegonha): SP → BH,
  Fiat Cronos, R$ 1.950 porta a porta / R$ 1.500 base; BH → Brasília, Toyota
  Corolla, R$ 2.580 porta a porta; Brasília → Acre, Nissan Frontier R$ 7.000 /
  Chevrolet Spin R$ 5.000.
- euquerocarro.com.br (27/11/2026): o mesmo modelo pode custar 3% a 12% a mais
  em locais com custo de transporte maior.

O adicional de picape reflete o veículo maior na cegonha: na mesma rota
Brasília → Acre, a Frontier custou R$ 2.000 a mais que o Spin. Os valores da
tabela são arredondados a partir dessas cotações — o Sudeste concentra as
fábricas (menor frete) e o Norte é o mais caro.

## Regras

- Sem UF do comprador, não há estimativa (o campo não aparece).
- O valor é uma estimativa e vem marcado como tal na tela, com a nota de que
  varia por concessionária e rota e pode já estar incluído no preço.
