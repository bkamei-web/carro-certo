# Fix de imagem — Citroën Basalt (2026-12-14)

## Problema

O card do Citroën Basalt mostrava um render errado: `GET /api/car-image?brand=Citroën&model=Basalt`
redirecionava para um render do CarImagesAPI que na verdade retrata um SUV de teto reto
com barras de teto (o C3 Aircross amarelo do print do Breno), não o Basalt — que é um
SUV cupê, de teto inclinado. Reportado pelo Breno em 2026-12-14 ("Imagem errada") e
aprovado por ele (👍) como micro-fix fora de rodada.

## Correção

Uma linha em `data/car_image_overrides.csv` (mecanismo existente, checado em
`app/main.py::_car_image_overrides()` antes da chamada ao CarImagesAPI). Nenhum código,
score ou preço mudou.

Foto escolhida (avaliadas duas candidatas verificadas do Wikimedia Commons):

- **Escolhida:** `Citroën Basalt 1.6 VTi Feel 2026.jpg` — Basalt cinza, vista 3/4 dianteira
  limpa, sem faixas nem publicidade no para-brisa, silhueta cupê evidente.
  Autor: **Just a Man** · Licença: **CC BY 4.0**
  Thumb 960px: https://thumb.wikimedia.org/wikipedia/commons/thumb/1/12/Citro%C3%ABn_Basalt_1.6_VTi_Feel_2026.jpg/960px-Citro%C3%ABn_Basalt_1.6_VTi_Feel_2026.jpg
  Página: https://commons.wikimedia.org/wiki/File:Citro%C3%ABn_Basalt_1.6_VTi_Feel_2026.jpg
- Descartada: `Citroen Basalt Turbo 200 Shine 2025.jpg` (RL GNZLZ, CC BY-SA 2.0) — Basalt
  branco em showroom, com faixa grande no para-brisa ("LO VES LO QUIERES"), banners e
  carros vizinhos no enquadramento.

## Verificação

- Local: `TestClient` — `GET /api/car-image` (Citroën/Basalt, e também em minúsculas)
  responde **302** para a URL do override.
- Suite local completa: **831 passed, 25 skipped** — idêntica à baseline da rodada 31,
  zero regressão.
- Push via Git Data API: commit do fix `b6c3dac` sobre `f67860c` (rodada 31); árvore
  remota com 217 arquivos e **0 secrets.json**.
- Produção: após o redeploy, `GET https://carro-certo-production.up.railway.app/api/car-image?brand=Citro%C3%ABn&model=Basalt`
  responde **302** para o thumb do Wikimedia Commons; `/api/health` ok
  (59.649 anúncios, 187 versões, synthetic_share 0).

## Observação (só registro, sem correção)

O card do **Citroën C3 Aircross** serve um render próprio do CarImagesAPI — um SUV verde
escuro de teto branco com barras de teto, visualmente um Aircross — imagem diferente do
render amarelo que o card do Basalt exibia. Nada a corrigir ali neste fix.
