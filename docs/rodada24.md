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

- Varredura de referência: run 2, concluída hoje (9.327 anúncios vistos, 1.879 novos; base de 11.046 anúncios).
- Qualificação sobre a base real: **<MODELOS_COM_OFERTA>** modelos com oferta qualificada (**<COM_PRECO>** com preço, **<COM_COND>** com condições) e **<TOTAL_QUARENTENA>** anúncios com preço em quarentena — por motivo: <QUARENTENA>.
- Suíte local: <TESTES> testes verdes (incl. 20 novos da rodada em `tests/test_round24.py` e os ajustes de contrato em `test_dealer_offers.py`/`test_round22.py`). Suíte viva: <LIVE>.

## Fora desta rodada

- Nenhum efeito de oferta em nota, ordem ou âncora (regra permanente).
- Varredura recorrente: decisão separada, ainda em aberto.
