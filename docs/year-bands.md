# Coleta por faixas de ano (year bands)

A coleta de usados busca cada família em **duas faixas** — 2016–2020 e 2021–2026
(`year_bands` em `data/market_scope.json`) — em vez de uma busca única 2016–2026.

## Por quê

Uma busca única devolve os anúncios mais recentes primeiro e cada família só tem
`max_pages_per_family` (3) páginas. Os anos antigos ficavam finos: Strada 2016 tinha
4 anúncios, Onix 2016 tinha 4, Strada 2017 tinha 3 — todos abaixo do mínimo de 5
anúncios para avaliar, então o trade-in voltava 422. Duas faixas dobram a
profundidade dos anos antigos sem mudar o teto de páginas por faixa.

## Custo

Varredura completa de usados: **~1.400 créditos ReefAPI** (2 créditos por página,
118 famílias, 3 páginas por faixa). Em 06/12/2026 restavam ~9.000 dos 10.000
créditos concedidos — a varredura cabe, mas o Pro (US$ 15/mês, 10.000 créditos)
continua necessário no médio prazo se a coleta diária voltar.

## Comportamento

- `collect_once()` sem `year_min`/`year_max` usa as faixas do escopo.
- `year_min`/`year_max` explícitos (CLI `--year-min`/`--year-max` ou o endpoint
  `POST /api/admin/listings/collect`) viram uma única faixa — o comportamento
  antigo, sem surpresa para varreduras direcionadas.
- A coleta 0 km (`condition=new`) não é dividida: usa a faixa única 2026–2027
  de `zero_km`.
- Se uma faixa falha para uma família (ex.: 402 do agregador), a outra faixa
  continua e a família ainda conta como sucesso; a falha aparece em
  `failed_bands` no retorno e em `error` no registro da corrida. A família só
  entra em `failed_families` quando **todas** as faixas falham.
- As linhas são ingeridas uma vez por família (as duas faixas juntas), então
  `ingest_listings` deduplica por `(source, external_id)` como antes.
