# IPVA no RS: Bom Motorista e Bom Cidadão (estimativa)

O IPVA do Rio Grande do Sul é 3% do valor do veículo, com dois descontos
acumuláveis (SEFAZ-RS, programa Nota Fiscal Gaúcha). O app aplica os dois
somente quando o comprador declara que tem direito — sem a declaração, vale
a alíquota cheia.

## Regras (SEFAZ-RS, ciclo 2027)

- **Bom Motorista** (sem multas de trânsito): 15% com 3 anos sem infração,
  10% com 2 anos, 5% com 1 ano.
- **Bom Cidadão** (notas fiscais com CPF no período de apuração, 01/11/2025 a
  31/10/2026 para o ciclo 2027): 5% com 150 ou mais notas, 3% com 100 a 149,
  1% com 51 a 99.
- **Somados, até 20%** de desconto no IPVA (sem o desconto de antecipação).
  Com o pagamento antecipado em janeiro (+3%), o desconto total chega a
  22,40% (SEFAZ-RS, calendário do IPVA 2026).
- O benefício é automático para quem se enquadra: não precisa pedir.

Fontes: sefaz.rs.gov.br e nfg.sefaz.rs.gov.br (páginas do Bom Motorista e do
Bom Cidadão / Nota Fiscal Gaúcha).

## Como o app calcula

- Os campos são opcionais no passo Seguro e custos (só aparecem com UF = RS):
  `bom_motorista_anos` (0–3) e `nfg_notas` (quantidade de notas).
- A alíquota efetiva é `alíquota × (1 − desconto)`, e a regra mostrada na tela
  traz os dois descontos e o aviso "estimativa, SEFAZ-RS".
- Se o comprador informou a alíquota manualmente, ela não é descontada (ela
  já é o valor que ele paga).
- O desconto vale para o IPVA de qualquer motorização; o benefício precisa ser
  renovado todo ano (o app assume que o comprador mantém o direito).

## O bloco `ipva_rs` na resposta do `/api/simulate` (rodada 15, item 2)

A resposta traz `ipva_rs` (só quando UF = RS) com a alíquota cheia, a
alíquota aplicada, o desconto em % e o detalhe — e, quando nada foi
declarado, `pode_ter_direito` explica que o comprador pode ter direito a
até 20% e o que declarar no passo Seguro e custos. Antes da rodada 15 o
desconto existia no cálculo mas era invisível: sem declaração não havia
nenhuma menção a Bom Motorista / Bom Cidadão na resposta.
