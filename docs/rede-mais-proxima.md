# Concessionária mais próxima + demérito por distância

Regra aprovada pelo Breno em 2026-12-07 ("Pode implementar"), especificada
em `regra-rede-mais-proxima.md` (workspace) e implementada sobre a rodada
18 (head `c7c9b22`). A regra antiga da rede (contagem por UF) não mudou:
ela continua no cartão como contexto. O que esta regra acrescenta é a
distância da concessionária mais próxima e o demérito na nota.

## A regra

Para cada carro do ranking, o app mostra a concessionária da marca mais
próxima da cidade do comprador (nome, cidade, distância em linha reta da
sede do município — rotulada "em linha reta, estimativa"). Acima de
50 km, a nota perde pontos, de forma graduada:

| Distância | Fator | Pontos (base ~85) |
|---|---|---|
| até 50 km | 1,00 | 0 |
| mais de 50 até 100 km | 0,95 | ~−4 |
| mais de 100 até 200 km | 0,90 | ~−8 |
| mais de 200 km | 0,85 | ~−12 |

Limites inclusivos: 50 km exatos não cortam; 100 exatos caem em 0,95;
200 exatos em 0,90. A distância é arredondada para km inteiro antes da
faixa. No máximo ~12 pontos — bem abaixo dos cortes de bolso (até −60):
distância nunca domina preço nem parcela.

## Onde está no código

- `app/extras.py`: `nearest_dealer(brand, uf, cidade)` (distância uma vez
  por marca), `dealer_distance_factor(km)` (as faixas) e `_km` (haversine,
  movida de `app/integrations/google_places.py` — uma implementação só,
  usada pelos dois). `network()` ganhou o bloco `mais_proxima`:
  `{loja, cidade, uf, distancia_km, fonte, data, sem_dados, motivo}`.
- `app/pricing.py`: em `recommend()`, a distância é calculada uma vez por
  marca por simulação e o corte entra na lista `cuts` com o motivo
  `A concessionária {marca} mais próxima fica a {km} km ({cidade}/{UF})`
  e o curto `"concessionária longe"` — que está em `SOFT_CUTS`: loja
  longe não é falha de ajuste, então o corte nunca tira o bônus de +5
  ("cabe em tudo"). É um bolso separado ("rede"): não é absorvido pela
  regra do pior corte de bolso (rodada 16) e é o único componente de rede
  na nota (o `nivel` continua só exibição — sem dupla contagem).
- `web/index.html`: `redeMarca` mostra a linha da concessionária mais
  próxima (ou "na sua cidade", ou os avisos de sem-dados/sem-cidade, nos
  textos da especificação §4).
- Âncora: o demérito entra na nota exibida da âncora, mas não tira o
  carro da posição de âncora (decisão §10.1 da especificação, default
  recomendado).

## Dados

- `data/dealer_stores.csv` — uma linha por ponto de **venda** (só
  `vendas` conta; `servico` não), com endereço, cidade/UF e coordenadas,
  coletado dos localizadores oficiais das 26 marcas do catálogo:
  3.917 lojas. Redes compartilhadas contam uma vez (Omoda e Jaecoo
  apontam para as mesmas lojas); dedupe por endereço, não por CNPJ.
- `data/dealer_stores_coverage.csv` — completude por marca. **O demérito
  só dispara para marcas com `completa=sim`** (20 marcas): uma base
  parcial mente sobre qual é a loja mais próxima. Parciais (`nao`): BYD
  (201 de ~252), GWM (67 de ~111), Caoa Chery (146 de 151), Kia
  (11 de ~57), Mitsubishi (10 de ~147) e Chevrolet (0 — o localizador
  bloqueia a coleta automática; falta a passada pelo navegador). A Volvo
  (52) vem de um retrato do Wayback de 2026-08 do localizador oficial,
  com a data registrada na linha.
- `data/municipios_coord.csv` — coordenadas das sedes dos 5.571
  municípios (Nominatim/OpenStreetMap, 1 req/s; a API de localidades do
  IBGE não devolve latitude/longitude). Coordenadas de loja que o
  localizador não expõe foram geocodificadas uma vez (endereço; na
  falta, a sede do município) e gravadas no arquivo — nada é geocodificado
  em tempo de simulação.
- Atualização trimestral (mesmo processo das demais coletas da base).

## Correções que o levantamento trouxe (o localizador manda)

- **Valdir (Sorriso/MT) NÃO perde ponto nos Ford.** A especificação
  estimava −4 (loja mais próxima em Sinop, ~70 km) a partir da contagem
  antiga de 5 lojas Ford no MT. O localizador oficial lista **6**,
  incluindo a **Disbrava Sorriso**, na cidade dele: 0 km, sem corte. A
  suíte dourada registra a expectativa a partir do localizador, não da
  estimativa.
- **João (Manaus/AM):** Ford (América) e Toyota (Toyolex) têm 1 loja
  cada em Manaus — 0 km, sem corte, como a especificação previa.
- BYD por UF: ver `docs/dealer-network.md` (contagem completa do
  localizador, 252 pontos, 07/12/2026).

## Testes

- `tests/test_dealer_distance.py` — as 9 verificações da especificação
  §9.1 sobre uma base sintética (faixas e limites 0–201 km, pontos,
  sem-cidade, sem-base, base incompleta, `servico` não conta, o +5
  preservado, empate por nome, rede compartilhada Omoda/Jaecoo).
- `tests/test_golden_personas.py` — seção nova: João e Valdir sem corte
  nas marcas com loja na cidade (e sem corte nas marcas sem base
  completa); Josefa com o corte disparando onde a rede é longe de
  verdade; âncoras e #1 locais inalterados (guards já existentes).
