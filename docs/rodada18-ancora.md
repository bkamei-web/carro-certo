# Rodada 18, fase 1 — regras da âncora e a nota do Anderson (itens 1, 2 e 9)

Fase 1 da rodada 18 (aprovada pelo Breno): os três itens abaixo. Os demais
itens da rodada 18 (3, 4, 6, 7, 8, 10, 11, 12) ficam para as próximas
fases; o item 5 (rede de concessionárias) está RETIDO pelo Breno e não é
tocado aqui — nem `data/dealer_network_uf.csv`, nem `docs/dealer-network.md`,
nem a função `network()` em `app/extras.py`.

## Item 1 — a âncora do Anderson é o carro que ele quer deixar

O bônus de "mesmo modelo da troca" (+40) ancorava o Onix Plus LT (67), o
carro que o Anderson já tem e quer trocar, enquanto o nº 1 do ranking é o
HB20S Limited, o carro do trabalho dele (Uber Comfort). É o mesmo tipo de
erro da âncora do Marcos na 16, com outra causa: o bônus disparava sem
perguntar se o comprador está trocando de uso.

A regra (mesmo princípio da trava de combustível da 17, aplicado ao uso):

- **O bônus de mesmo modelo nunca dispara para um motorista de aplicativo
  (`p.app`).** A troca é a ferramenta de trabalho sendo substituída, não o
  carro que ele veio buscar de novo.
- **O carro do trabalho ancora:** o melhor carro da lista do Uber Comfort
  (`pricing.UBER_COMFORT_IN`) no ranking — +40, o mesmo peso do bônus de
  mesmo modelo e do carro escolhido. Só o melhor ranqueado ganha o sinal;
  os demais carros da lista mantêm os pontos dos próprios sinais.

Para o Anderson, o melhor Comfort no ranking ao vivo é o HB20S Limited
(nº 1, 73) — ele ancora. Localmente a fixture sintética enterra o HB20S em
29º (o mesmo desvio que faz o nº 1 local dele ser o Onix Turbo AT), então
o melhor Comfort local é o próprio Onix Plus LT: a âncora local continua
sendo o Onix Plus LT, mas agora pelo motivo do trabalho, não pelo motivo
de mesmo modelo — é o segundo desvio local/vivo da suíte dourada, como a
Renata (ver `tests/test_golden_personas.py`). O motivo de mesmo modelo
some; o teste local trava o mecanismo (`tests/test_round18_anchor.py`) e o
teste ao vivo (`tests/test_live_anchor.py`) trava o HB20S na produção.

## Item 2 — a versão da âncora do João (e a regra da versão)

A âncora do João derivou de SR para SRV por 1 ponto (68 × 67) sem
decisão, e a suíte dourada esperava `tyt-hilux-sr`. A regra, conforme o
esclarecimento do Breno (nota de voz 2026-12-07) — **a âncora mostra a
versão que o cliente compraria**:

- Quando o desempate é entre **versões do mesmo modelo** E o empate é por
  uma **preferência de modelo** (o bônus de mesmo modelo da troca), a
  âncora é a versão de entrada — o menor preço efetivo — e não a que
  pontua 1 ponto a mais no ranking. Para o João: Hilux SR.
- Um carro nomeado (`state["car"]`, +40) ou um desconto documentado (+20)
  continua desempatando primeiro, porque mudam os pontos em si.
- O desempate por nota continua valendo entre **modelos diferentes**
  (Renata: Spin vs Tiggo 8 Pro — as versões da Spin empatam por 7
  lugares, não por preferência de modelo, então a nota ainda escolhe a
  Spin Premier localmente).

### Decisão registrada: o ranking da Hilux está fechado

A pergunta de fundo — a Hilux devia subir no ranking do Norte, ou a
âncora é a resposta definitiva para o João? — está FECHADA: **a âncora é
a resposta definitiva**. A rodada 16 já testou subir a Hilux no ranking
(13º → 11º) e o teste virou 12 dos 18 nº 1 — não se tenta de novo. O João
vê a Hilux SR como primeiro cartão, com os números completos dela, e o
ranking abaixo continua o mesmo.

### Por que a suíte dourada não pegou a deriva

A suíte testa respostas gravadas no fixture local, não o ao vivo:
localmente SR e SRV empatam em 65 e a SR vence pelo menor custo mensal,
enquanto ao vivo a SRV pontua 68 × 67. A cobertura nova é
`tests/test_live_anchor.py` — pula por padrão e roda com
`CARROCERTO_LIVE=1` (POST na produção com curl; o simulate devolve
~850KB e cai no meio da leitura com urllib puro). Ele trava a âncora
viva do João (`tyt-hilux-sr`) e a do Anderson (`hy-hb20s-comfortplus`).

## Item 9 — a nota do Anderson com o prazo que ele vai usar

O nº 1 do Anderson lia 73/100 por um único corte: a parcela em 48x
(R$ 2.674) passa R$ 474 do limite dele (R$ 2.200). Mas o prazo que ele
vai assinar é o 72x — R$ 1.986, dentro do limite — e a regra da 15 (item
6b, fator .90, ~8 pontos) punia o carro pelo prazo que ele não vai usar.

A regra agora (`app/pricing.py`, ramo `fit_n`): **a parcela é pontuada
no prazo que o comprador vai usar de fato** — o menor prazo que cabe no
limite (`prazo_cabe`). Quando esse prazo cabe, o corte é 0 ponto. O aviso
continua visível no cartão ("Parcela estimada de R$ 2.674 em 48x passa
R$ 474 do seu limite de R$ 2.200; em 72x fica R$ 1.986 e cabe") — o
comprador continua vendo que o 48x não cabe e qual prazo precisa. Quem
já cabe em 48x não muda nada (nunca entra nesse ramo); para quem nem o
72x cabe, os cortes .85 / f continuam.

Ao vivo, o HB20S Limited passa de 73 para 80 (a base, sem o corte, mais
o +5 de "caber em tudo" — o corte era um `SOFT_CUTS`, então o +5 já
estava no 73). O teste local trava a regra no Yaris Cross XRE do Eduardo
(60x cabe; o ajuste da parcela é 0 e o aviso continua) e o teste ao vivo
trava a nota do Anderson na produção.

Dois pins da 15 são SUBSTITUÍDOS, não quebrados — eles travavam a regra
da 15 (item 6b) que este item reverte de propósito (o mesmo padrão da 17,
quando `test_paulo_cnpj_sense_unchanged` foi substituído):
`test_48x_miss_costs_real_points` agora trava 0 ponto quando um prazo
maior cabe e pontos reais quando nenhum cabe; `test_prazo_primeiro_names_
the_term` agora aceita o `melhor_48x` ser nomeado, porque o nº 1 mantém
a nota e o carro de 48x não passa mais ele. O comentário do
`prazo_primeiro` em `app/main.py` foi atualizado junto.

## Verificação ao vivo (pós-deploy, commit c2338ec, 2026-12-07)

Verificado com os payloads da rodada 17 via curl
(`tests/test_live_anchor.py`, 3 passed):

- Anderson: âncora = `hy-hb20s-comfortplus` (HB20S Limited), motivo "É o
  melhor carro para rodar no aplicativo — está na lista do Uber Comfort.";
  nº 1 = HB20S Limited, nota **80** (era 73); 48x R$ 2.674, 72x R$ 1.986
  dentro do limite de R$ 2.200; o aviso do 48x continua no cartão
  ("Parcela estimada de R$ 2.674 em 48x passa R$ 474 do seu limite de
  R$ 2.200; em 72x fica R$ 1.986 e cabe"). Alternativas: HB20 Platinum,
  Onix Premier, 208 Allure. O Onix Plus LT (o carro que ele quer deixar)
  está em 8º (74) — subiu junto porque o 72x dele também cabe, mas não
  ancora mais.
- João: âncora = `tyt-hilux-sr` (67, efetivo R$ 310.090), motivo "É o
  mesmo modelo do carro que você tem hoje (Toyota Hilux) — a troca
  natural dele."; nº 1 = Ranger XLS (86, inalterado); Hilux SRV 12º (68),
  SR 14º (67) — o ranking não mexeu, só a versão da âncora.
