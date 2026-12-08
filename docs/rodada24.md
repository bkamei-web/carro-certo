# Rodada 24 — Ofertas qualificadas de concessionárias

**Especificação:** `~/workspace/carro-certo/especificacao-ofertas.md` (aprovada pelo Breno em 2026-12-08, com a janela de recência ajustada de 45 para **30 dias**).
**Origem:** o relatório de divergências de 2026-12-08 — 541 anúncios de provável 0km abaixo da menor tabela (81 modelos) e 674 com taxa zero, nada disso visível no app; e a cauda extrema (−55% a −78%) que não podia ser exibida crua.

## Regra de integridade (inegociável)

Oferta anunciada é publicidade, não preço garantido. O bloco `ofertas` da resposta do simulate é calculado **depois** do ranking, da âncora e do plano, a partir de um registro pré-computado, e **nunca** altera nota, ordem, âncora ou avaliação. Prova: diff profundo das 18 personas contra a baseline pré-deploy — diferenças apenas na chave nova `ofertas` (e em `car.updated_at`, o carimbo que a carga do catálogo renova a cada deploy).

## Parte A — Qualificação (`app/dealer_ads/qualify.py`)

Registro por modelo em `dealer_offers`, recalculado ao fim de cada varredura e pelo endpoint admin de extração (C1):

- **A1 Cluster:** oferta de preço só existe com **≥3 anunciantes distintos** numa faixa de **±5%**; o preço de referência é o menor do cluster mais corroborado — nunca o anúncio isolado mais barato.
- **A2 Teto de sanidade:** desconto **>35%** sob a menor tabela do modelo exige cluster de **≥5 anunciantes**.
- **A3 Cruzamento:** preço abaixo do **P25** dos anúncios 0km do próprio app (base Webmotors, por modelo, ≥5 anúncios) também exige ≥5; abaixo do P25 sem cluster qualificado, quarentena `cruzamento_p25`.
- **A4 Sinais novos** (`offers.py`): `provavel_usado` ganha "única unidade", leitura de hodômetro ("12.000 km", "45 mil km" — sem pegar "0 km" nem autonomia de elétrico), "abaixo da FIPE" e "consórcio contemplado"; o ano defasado virou dinâmico com corte em **ano atual − 2** (desvio consciente da letra da spec, que dizia −1: em dezembro, estoque 0km do ano-modelo anterior é legítimo e o app o precifica; −1 marcaria esse estoque em massa como usado). Novo marcador **`canal_direto`** (venda direta, frotista, produtor rural, CNPJ, preço PcD anunciado como preço): fica nos dados, fora da exibição PF.
- **A5 Recência:** só anúncios iniciados nos **30 dias** anteriores à varredura mais recente.
- **A6 Condições:** taxa zero, bônus, IPVA/emplacamento grátis qualificam por modelo com **≥2 anunciantes** recentes, mesmo sem preço qualificado.
- **C2 Quarentena auditável:** todo anúncio com preço fora do cluster vencedor é contado por motivo em `dealer_offer_quarantine` (usado, canal_direto, recência, confiança baixa, teto, cruzamento, sem cluster, sem tabela) e exibido no painel admin.

## Parte B — Exibição (somente leitura)

- **B1 Selo** nos cartões do ranking e da âncora: "Anunciado a partir de R$ X (−Y% da tabela) · N concessionárias" — só com oferta qualificada abaixo da tabela.
- **B2 Bloco no plano** do carro em tela (nova seção "Ofertas anunciadas deste carro"): preço do cluster, nº de concessionárias, UFs, a anunciante mais próxima **quando a cidade inferida permite a conta de distância** (haversine sobre `municipios_coord.csv`; senão, só as UFs), condições, parcela recalculada a **taxa zero** sobre o próprio CDC do plano ("cai de R$ A para R$ B"), link de um anúncio representativo e o rótulo "preço anunciado em publicidade, coletado em [data]".
- **B3 "Oferta que pode te fazer mudar":** até **2** carros já presentes no resultado do comprador, requisitos duros idênticos aos do "Cabe no bolso" (lugares, 7 lugares, combustível, PcD, câmbio, picape de trabalho, nada de versão de frota para PF) verificados na versão mais barata do modelo — a que o preço "a partir de" compra. Dispara com parcela **≥ R$ 150/mês ou ≥ 8%** menor que a do carro do plano; anunciantes da UF/região do comprador primeiro, e oferta só de outra região entra rotulada.
- **B5** Taxa zero sem preço qualifica pela parcela recalculada; bônus em R$ aparece como valor; IPVA/emplacamento grátis são listados como itens — nunca convertidos em desconto de preço.

## Parte C — Operação

- Qualificação roda ao fim de cada varredura (`collect_once`) e no `POST /api/admin/dealer-ads/extract`; o simulate só lê o registro.
- `GET /api/admin/dealer-ads` passa a trazer `ofertas` (registro), `quarentena` (contagens por motivo), `ofertas_frescas` e `varredura_em`.
- **C3 Validade:** varredura mais recente com mais de **21 dias** ⇒ nenhuma oferta aparece em lugar nenhum.

## Produção (2026-12-08)

- Varredura de referência: run 2, concluída hoje (9.327 anúncios vistos, 1.879 novos; base de 11.046 anúncios). Reextração pós-deploy idempotente (1.802 com preço, 402 com parcela, 1.034 com condições — idêntico à rodada 23.5).
- Qualificação sobre a base real: **47 modelos com oferta qualificada — 25 com preço corroborado, 43 com condições** (22 só com condições). Com preço, os maiores descontos corroborados: Duster −41,2% (6 anunciantes — acima do teto, valeu a exceção de cluster ≥5), Triton −29,9%, Boreal −25,7% (9 anunciantes), Kardian −23,4%, Kait −22,5%, Spark EUV −10,4% (14 anunciantes). Titano não qualificou preço nesta varredura (os anúncios abaixo da tabela não formaram cluster de 3 na mesma faixa) — fica fora até corroborar.
- Quarentena: **1.551 anúncios com preço** fora dos clusters vencedores (251 anúncios estão dentro deles) — usado 977, recência 209, sem cluster 126, cruzamento P25 100, confiança baixa 71, canal direto 58, teto de sanidade 10.
- Ajuste de exibição pós-qualificação (commit 8a28f0a): cluster corroborado **acima** da menor tabela do modelo (Leapmotor B10, GWM Poer P30 — os anúncios precificam versão mais cara) não é exibido como oferta de preço; e bônus anunciado abaixo de R$ 500 (artefato de leitura, ex. "R$ 45") não entra na exibição — ambos seguem no registro para auditoria.
- Verificação ao vivo: simulate com Boreal escolhido (Goiânia/GO) devolve selo "Anunciado a partir de R$ 149.990 (−25,7% da tabela) · 9 concessionárias", bloco do plano com parcela a taxa zero de R$ 6.160 → R$ 3.956 (48x) e bloco de troca disparando com o Duster (parcela R$ 1.851 vs R$ 5.094, na região do comprador).
- Suíte local: **770 testes verdes** (+22 novos da rodada) e suíte viva **22/22** (19 anteriores + 3 novos de ofertas).
- **Gate de integridade: PASSOU.** Diff profundo das 18 personas + 5 sondas contra a baseline pré-deploy (`rodada24_pre/` × `rodada24_raw/`): diferenças apenas na chave nova `ofertas` e em `car.updated_at` — nota, ordem, âncora, avaliações e parcelas byte a byte idênticos.

## Fora desta rodada

- Nenhum efeito de oferta em nota, ordem ou âncora (regra permanente).
- Varredura recorrente: decisão separada, ainda em aberto.
