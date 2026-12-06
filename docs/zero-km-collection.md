# Coleta 0 km (anúncios de carros novos)

Os anúncios de carros 0 km vêm do mesmo motor Webmotors via ReefAPI que a
avaliação de usados já usa — a busca aceita o parâmetro `condition`
(`new` = 0 km, `used` = seminovos/usados; documentado em
https://reefapi.com/docs/webmotors.md, 2 créditos por página de busca).

## Como rodar

```bash
python -m scripts.collect_listings --condition new            # todas as famílias, anos 2026-2027
python -m scripts.collect_listings --condition new --family fiat-toro
python -m scripts.collect_listings --condition new --dry-run  # só conta, não grava nada
```

Ou pelo endpoint admin (mesmo padrão da coleta de usados):

```
POST /api/admin/listings/collect?condition=new
POST /api/admin/listings/collect?condition=new&year_min=2026&year_max=2027
```

Os anos padrão (2026-2027) estão em `data/market_scope.json`, seção `zero_km`.

## Separação dos usados (garantida por construção)

- Os anúncios 0 km vão para a mesma tabela `listings`, com `condition='new'`
  (coluna adicionada por migração em `app/db.py`; linhas antigas ficam com
  `condition` NULL e contam como usado, como antes).
- O cliente (`app/valuation/webmotors.py`) lê a condição do anúncio
  (`condition_new` / `condition`) em `normalize()`; um anúncio 0 km que
  apareça numa coleta de usados continua marcado como `new`.
- As medianas de usados (`app/valuation/median.py`), a depreciação medida
  (`app/valuation/depreciation.py`) e o motor de regressão
  (`app/valuation/engine.py`) excluem `condition='new'` — só linhas NULL ou
  `'used'` entram. O resultado da avaliação de usados é bit a bit o mesmo de
  antes para os dados já coletados.
- Uma coleta 0 km nunca apaga o bootstrap sintético de usados
  (`replace_synthetic=False`) e é registrada em `feed_runs` com source
  `webmotors-0km`.
- `GET /api/admin/market` mostra os 0 km separadamente em `novos_0km`
  (`reais`, `familias_com_dado_real`) e a última coleta 0 km em
  `ultima_coleta_0km`; os contadores de `listings` continuam sendo só usados.

## Custo (créditos ReefAPI)

- 2 créditos por página de busca, mesma chave (`REEF_API_KEY`) e mesmo pool
  de créditos da coleta de usados.
- Uma varredura completa: 118 famílias × até 3 páginas × 2 créditos =
  ~700 créditos no pior caso; na prática ~440 (a maioria das famílias
  retorna menos de 3 páginas). Os 1.000 créditos grátis cobrem ~2 varreduras;
  o plano Pro (US$ 15/mês) dá 10.000 créditos.
- São anúncios de concessionárias (preço pedido do 0 km em estoque), não o
  preço de tabela da montadora.
