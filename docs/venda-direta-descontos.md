# Desconto de venda direta (CNPJ / MEI / produtor rural)

Fonte de dados: `data/vd_discount_ranges.csv` — faixas publicadas na imprensa
por modelo/versão e tipo de comprador, com `source_url` e `source_date` em
cada linha. O app nunca inventa um %: sem linha publicada para aquela
versão e comprador, não há faixa documentada.

## Um só % em toda a resposta (rodada 15, item 1)

Regra decidida na rodada 15 e implementada em `app/pricing.py`
(`vd_detail` / `vd_pct` / `vd_card`):

- comprador deixa o % em branco → **meio da faixa documentada** (ou o valor
  exato, quando a faixa é um número só);
- comprador digita um % → **min(digitado, máximo documentado)**;
- esse único valor vale no cartão do ranking (`vd` / `preco_efetivo`), no
  financiamento (`neg_price`) e no bloco CNPJ (`desconto_pct` /
  `desconto_aplicado`).

O aviso do % digitado aparece no cartão (sempre no carro escolhido; em
todos os cartões quando o comprador digitou um %), não só no bloco CNPJ.
Sem faixa documentada, o plano usa o % digitado e avisa que não há faixa
publicada para o modelo.

## Hilux: o que foi encontrado (2026-12-06)

A faixa antiga do CSV só cobria "Hilux (Chassi/CS/Power Pack)" a 23%
(A Tarde, 2026-09-26) — para SRV/SRX o app devolvia `documentado: null`.

Pesquisa de 2026-12-06 (rodada 15, item 1) encontrou preços publicados:

- **SRV e SRX para CNPJ, 9,6%** — Mundo do Automóvel para PcD, nov/2026
  (preços consultados em 10/11/2026 por consultor de vendas diretas da
  Toyota Toyolex, Natal-RN): SRV público R$ 316.700 → CNPJ R$ 286.367,90;
  SRX público R$ 349.320 → CNPJ R$ 315.669,90. Linhas adicionadas ao CSV.
- **SR para CNPJ, 23,5%** — mesma fonte: público R$ 312.100 → CNPJ
  R$ 238.769,30. Linha adicionada.
- **SR para produtor rural, 22,6%** — UOL Carros, 18/11/2026 (Black Friday):
  de R$ 310.090 por R$ 239.990. Linha adicionada.

**Sem fonte publicada: Hilux SRV e SRX para produtor rural.** Nenhuma fonte
encontrada dá um % de venda direta para o produtor comprar SRV/SRX — o
Aegro cita "Hilux Cabine Dupla (5%)" para produtor sem versão nem preço, e
o UOL cita a SRV só no varejo à vista (−14,2%, sem venda direta). O app
mantém o comportamento honesto para o produtor na SRV/SRX: usa o % digitado
e avisa que não há faixa publicada. É o caso do Valdir (produtor, SRV em
4º no ranking da rodada 14).
