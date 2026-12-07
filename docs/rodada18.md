# Rodada 18 — resumo, itens fechados sem código e pendências

Data: 2026-12-07. Lista: `rodada-17.md`, seção "Para a rodada 18
(priorizado)" (12 itens). Execução aprovada por Breno com um hold: o
**item 5 (regra da rede de concessionárias) ficou intocado** — nem a
regra nem a exibição mudaram. Os números errados da base foram corrigidos
à parte, com aprovação separada (ver "Correções da rede" abaixo).

## Resultado por item

| Item | Status | Commit |
|---|---|---|
| 1. Âncora do Anderson (uso) | FEITO — bônus de mesmo modelo não dispara para motorista de app; o melhor carro da lista Uber Comfort ancora (+40). Ao vivo: âncora HB20S Limited. | `c2338ec` |
| 2. Âncora do João (versão) + ranking | FEITO — regra de versão escrita em `docs/rodada18-ancora.md`: versões do mesmo modelo empatadas na âncora ancoram a de entrada (a que o cliente compraria): Hilux **SR**. Suíte dourada ganhou checagem ao vivo (`tests/test_live_anchor.py`). A pergunta do ranking está **FECHADA**: a âncora é a resposta definitiva para o João (na rodada 16, subir a Hilux foi testado: 13º→11º virando 12 dos 18 nº 1). | `c2338ec` |
| 3. Yuan Plus "duplicado" | FEITO (diagnóstico: não há duplicado) — as duas linhas são modelos diferentes: Yuan **Pro** (24º, 250 km) e Yuan **Plus** AWD (28º, 378 km), ambos com os números oficiais do Inmetro PBEV. O relatório da 17 leu "Yuan Pro" como Yuan Plus de entrada. Único erro real: consumo do Yuan Pro 14,5 → **14,2 kWh/100km**. Nada removido, ranking não forçado. Detalhes em `docs/rodada18-fase3.md`. | `926c022` |
| 4. Nº 1 do Paulo × teto | DIAGNOSTICADO, sem mudança de ranking — o Compass (49º, 75) **não sofre corte nenhum**: 75 = prioridade 70 + 5 ("cabe em tudo"). O que pesa é atributo genuíno (custo mensal médio R$ 4.494/mês, segurança média sem Latin NCAP recente, espaço fraco 410 L, revenda média 12,3%/a). O Tiggo 7 Sport lidera honestamente (prioridade 81) e a âncora já mostra o Compass. Diagnóstico em `docs/rodada18-fase4.md`, travado por teste. | `f17f4fd` |
| 5. Rede: 0 pontos lê "não tem loja" | **HELD por Breno** — regra e exibição intocadas. | — |
| 6. Eduardo: enterrado sem explicação + seminovo | FEITO (só exibição) — campo `fora_do_teto` com a linha "Fora do teto: R$ 223.790 contra o teto de R$ 175.000..." no Corolla Cross XRX Hybrid; bloco de seminovo do Yaris Cross diz que ainda não há seminovo na base (modelo novo demais), sem inventar preço. | `f17f4fd` |
| 7. Ranking do Cícero invertido | **FECHADO SEM CÓDIGO** — ver abaixo. | — |
| 8. Nº 1 da Renata × preferência | FEITO — a preferência declarada (Spin) chega ao payload pelo campo de carro escolhido; ao vivo, âncora = Spin Premier e o Tiggo 8 Pro segue nº 1 e primeira alternativa. Mesmo tratamento do Eduardo na 17. Detalhes em `docs/rodada18-fase3.md`. | `926c022` |
| 9. Nota do Anderson (73) | FEITO — a parcela é pontuada no prazo que o comprador realmente usa: se um prazo maior cabe no limite, a 48x não custa pontos (o aviso continua visível). Ao vivo: nº 1 dele **73 → 80**. | `c2338ec` |
| 10. "21,5" da Irene (8 → 11) | FEITO — o vazamento eram os rótulos `referencia` da rodada 17 em três cartões da Strada (a faixa vizinha publicada é os 21,5% da Endurance). Aviso de % digitado agora só no cartão do carro escolhido; `referencia` igual ao % digitado é suprimida para aquele comprador. Ao vivo: **3 menções** (cartão escolhido, cópia da âncora, bloco CNPJ). Guarda na suíte dourada: `test_irene_215_mentions_scoped_to_chosen_car`. | `f17f4fd` |
| 11. Taos 17% sem verificação ao vivo | **FECHADO SEM CÓDIGO** — ver abaixo. | — |
| 12. Nº 1 da Sônia (Onix × Versa) | DIAGNOSTICADO + explicação — o preço com isenção PcD **já** alimenta o ranking (`neg_price()` aplica `pcd_exemption()`): Versa Sense sai por R$ 103.190,70 com isenção (5º, 82) contra Onix R$ 95.750,70 (nº 1, 83); os dois têm prioridade 81 e o ponto de diferença é o corte de custo mensal (o Versa custa R$ 161/mês a mais para ter). Sem correção de preço; o cartão do Versa agora explica isso (`pcd_explicacao`). Diagnóstico em `docs/rodada18-fase4.md`. | `f17f4fd` |

Suíte final: **534 testes passando + 4 pulados** (ao vivo, só com
`CARROCERTO_LIVE=1`), head `f17f4fd`. Nenhuma regressão: nenhum nº 1 ou
âncora de outra persona virou em nenhuma fase.

## Item 7 — FECHADO SEM CÓDIGO (ranking do Cícero)

A Saveiro continua nº 1 (81) e a Strada 2ª (79), e isso está **certo**:

- A Saveiro vence de verdade na revenda: **8,7%/ano (ótimo)**, medido em
  486 anúncios, contra revenda **média** da Strada — base 82 × 80 antes
  dos demais fatores.
- Desde a rodada 17 (item 5), o cartão da Saveiro **diz** por que ela
  vence: "Fica em 1º por 2 pontos sobre Fiat Strada porque Revenda
  (ótimo contra médio) — mesmo com o desconto de venda direta de 22,8%
  da Strada custando R$ 548/mês a mais para ter."
- O desconto documentado de 22,8% (MEI) **já chega à nota** pelo preço
  efetivo e pelo custo mensal. Um bônus separado para o desconto
  contaria o mesmo fato duas vezes.
- A âncora já apresenta a Strada Endurance primeiro ("o carro que você
  veio buscar"), com os números completos — a pergunta dele está
  respondida no primeiro cartão; o ranking abaixo é a comparação honesta.

Decisão registrada: não inverter o ranking por peso extra de desconto.
Se um dia a revenda medida da Strada empatar com a da Saveiro, o desconto
decide sozinho — sem bônus artificial.

## Item 11 — FECHADO SEM CÓDIGO (Taos 17%)

A faixa de venda direta do Taos (17%, CNPJ) **já foi verificada ao vivo**
na rodada 17, no ranking do Dr. Paulo: Taos Highline em 22º com
`vd 17.0` e fonte mundodoautomovelparapcd (19/11/2026) — registrado no
relatório da fase C da rodada 17. O item pedia "verificação ao vivo" e
ela existe; exigir que o Taos apareça num top 10 para considerar a faixa
verificada é arbitrário — a faixa se aplica onde o carro aparece no
ranking, e foi lá que ela foi conferida. Item encerrado com a verificação
registrada aqui.

## Correções da rede (aprovação separada, fora dos 12 itens)

Aplicadas em `b369b5b` a partir de `rede-verificacao.md` — só números, a
regra do item 5 segue intocada: Ford 284 → **150**; Omoda e Jaecoo 100 →
**115** cada (uma única rede compartilhada, com nota "não somar");
Renault 250 → **300**; BYD 200 → **233**; Chevrolet 565 → **554**;
Volkswagen 443 → **465**; Toyota 300 → **304**; GWM 131 → **130**;
Hyundai (240) e Geely (60) conferidos, sem mudança. Fonte e data
registrados por linha em `data/dealer_network.csv`; tabela completa em
`docs/dealer-network.md`.

**BYD por UF — FEITO (2026-12-07, frente da concessionária mais
próxima):** a contagem completa das 27 UFs a partir do localizador
oficial foi concluída — cada entrada renderizada contada pelo estado do
endereço, filtro **Vendas**: **252 pontos de venda** no país (SP 55,
MG 27, RJ 19, RS 18, PR 16, SC 15, BA 13, GO 10, PE 10, MT 8,
CE 7, PA 7, DF 6, ES 6, MA 5, PB 4, RN 4, RO 4, AL 3, MS 3, SE 3,
AM 2, PI 2, TO 2, AC 1, AP 1, RR 1; nenhuma UF com zero). As 27 linhas
de `data/dealer_network_uf.csv` foram reescritas com essas contagens
(fonte: localizador oficial, 2026-12) e o total nacional em
`data/dealer_network.csv` passou de 233 para **252** pela mesma
contagem, substituindo o 233 do Guia Carros (nov/2026) — diferença de
data e crescimento da rede, não erro. A ressalva de MG se resolveu: as
"31 lojas" da Vitória Motors são o total do grupo em **ES+MG+GO+DF**
somados (anúncio do próprio grupo), não MG sozinho — vale o 27 do
localizador. As listas de cidades das linhas continuam as do release de
mar/2025 (piso, não a lista atual): a contagem entrega contagens por
UF, não listas de cidades, e nada foi derivado do `dealer_stores.csv`
(a base de lojas da BYD lá é parcial, 201 de 252). A flag de cobertura
da BYD no `dealer_stores_coverage.csv` segue `nao`. Detalhes em
`docs/dealer-network.md`.

## O que continua aberto para o Breno

- Item 5 segue **held**: rotular "sem dados" ou expandir a cobertura da
  rede é decisão dele, não desta rodada.
- O teste com as 18 personas da rodada 18 **não foi rodado** nesta
  execução — roda depois, em separado.
