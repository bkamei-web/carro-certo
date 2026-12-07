# Rodada 20 — resumo

Data: 2026-12-07. Lista: os 6 itens do relatório `rodada-19.md` (seção
"Para a rodada 20"), aprovados por Breno no chat. O item 5 é **só
diagnóstico** — nenhuma mudança de comportamento para Ricardo, Marcos,
Sr. José e Josefa nesta rodada; o Breno revisa os diagnósticos antes de
qualquer conserto.

## Resultado por item

| Item | Status |
|---|---|
| 1. "Cabe no bolso": vazamento do filtro de requisitos duros + piso de adequação | FEITO |
| 2. Paulo: textos cientes da promoção da faixa | FEITO |
| 3. Google Places ao vivo para marcas sem base completa de lojas | FEITO |
| 4. Camila: exibição por UF reconciliada com a base de lojas | FEITO |
| 5. Quinteto de 8,5: diagnóstico individual (Ricardo, Marcos, José, Josefa) | FEITO — só diagnóstico, abaixo |
| 6. Anderson: explicação do desempate do top 3 | FEITO |

Suíte completa e suíte golden verdes antes do push; suíte live
(`tests/test_live_anchor.py`) verde contra a produção depois do deploy
(detalhes na seção de verificação).

## Item 1 — "Cabe no bolso": o vazamento do câmbio

**Causa raiz.** O filtro comparava o câmbio da sugestão contra `"MT"` —
um valor que **nenhum** registro tem: o vocabulário do catálogo é
`"manual"`/`"auto"` e `pricing.recommend` copia esse valor para o cartão
(`"trans": c["trans"]`), o mesmo que o corte do ranking usa ("Câmbio
manual, e você quer automático", −30 no HB20S do Rafael). O filtro,
portanto, **nunca disparava**. O Onix Plus manual foi excluído por
acidente: o Onix Plus LT automático, do mesmo modelo, vinha antes e a
deduplicação por modelo engolia o MT. O HB20S Comfort manual — o primeiro
HB20S da lista — passou. Agravante: os testes unitários da rodada 19
concordavam com o bug (os registros fabricados usavam `trans="MT"`).

**Correção** (`app/main.py`, `_cabe_no_bolso`): o filtro usa o
vocabulário do catálogo, nos dois sentidos (declarou automático → fora
manual; declarou manual → fora automático). Os demais requisitos duros
foram auditados contra a mesma fonte do ranking e já liam os campos
certos: lugares/7 lugares (`seats`), PcD (`pcd.elegivel`), combustível
declarado (`fuel`/`fuel_label`), picape de trabalho (`body`) e versão de
frota (`pricing._is_fleet_version` sobre o catálogo).

**Piso de adequação.** As duas sugestões ao vivo tinham 35 e 15 — mas
−23/−29 disso era o corte "fora dos tipos que você pediu", que é a
premissa da funcionalidade (sugerir OUTROS tipos), não um defeito da
sugestão. A medida certa é a nota **sem** esse corte (`_fit_sem_tipo`):
58 e 44. O piso é 50 — a fronteira do próprio `fit_label` para "Pouco
indicado para você": fora o tipo, quem não chega a 50 não é sugerido. O
HB20S cai pelo piso também (44), além do câmbio; o Onix Plus LT fica
(58). E o texto da seção agora enquadra com honestidade: *"a nota deles
conta o tipo diferente do que você pediu; no resto, combinam com o seu
perfil"*.

**Testes** (`tests/test_round20.py`): regressão com os DOIS casos reais
(`gm-onixplus-10mt` antes do irmão automático, para a dedupe não mascarar
o filtro; `hy-hb20s-comfort`), o sentido simétrico (manual declarado), a
trava do vocabulário do catálogo e o piso (58 entra, 44 fica fora). O
registro fabricado da rodada 19 foi corrigido de `"MT"` para `"manual"`.

## Item 2 — Paulo: textos cientes da promoção

Auditoria dos textos gerados por ordem bruta de nota quando a regra de
faixa dispara:

- **`explain` do rebaixado** — era o único texto velho: gerado dentro de
  `recommend()`, quando o Tiggo liderava ("Fica em 1º por 1 ponto sobre o
  Tiggo 5X…"). Em `_tier_promote`, a alegação posicional é reescrita com
  a verdade da promoção (*"Tem a maior nota da lista (86), mas custa
  R$ 139.990, bem abaixo da faixa do seu orçamento de R$ 240.000 — por
  isso aparece como Super oferta, atrás de quem está na faixa."*) e o
  `orc_contexto` (contexto de cartão do nº 1, rodada 19) é removido do
  rebaixado.
- **`destravar`**, **`prazo_primeiro`** e **`melhor_assinatura`** — já
  eram consistentes por construção: são gerados DEPOIS da promoção, a
  partir da ordem final (`recs[0]` promovido). Nada a fazer.
- **`alternativas` da âncora** — nenhum texto posicional. Nada a fazer.
- **Empate criado pela própria promoção** — no fixture local, o Corolla
  Cross XRE promovido empata em 85 com o Kardian: o cartão do promovido
  ganha a linha de desempate do item 6 com o desempate verdadeiro
  (*"lidera por estar na faixa do seu orçamento"*).

Só exibição: nenhuma nota ou ordem muda.

## Item 3 — Google Places ao vivo para marcas sem base completa

**Desenho** (acordado com o Breno em 2026-12-07): a base própria
(`dealer_stores.csv`) segue autoritativa para as 20 marcas
`completa=sim` — o caminho delas não muda. Para as `completa=nao`
(Chevrolet com **0 lojas**; BYD, GWM, Caoa Chery, Kia e Mitsubishi
parciais), a distância passa a vir do Google Places ao vivo:

- `extras.nearest_dealer_google()`: consulta o `dealers_near()` que o app
  já tinha (cache de 24h em `places_cache`), pega a loja mais próxima e
  mede a distância com a **mesma haversine**, da **mesma origem** (a sede
  do município, `municipios_coord.csv`) que o caminho da base — para
  isso `dealers_near()` passou a devolver também a localização do lugar.
  Retorna o mesmo formato de `nearest_dealer()`, com `fonte: "Google"` e
  `via_google: True`. Sem chave, com falha do Places ou sem loja da marca
  no Google: `sem_dados` — o comportamento de hoje, sem inventar loja
  nem distância. Nada do Places é gravado em CSV/base nossa (termos do
  Google): só a resposta e o cache que a integração já mantinha.
- `pricing.recommend()` roda em **duas passagens**: a primeira, idêntica
  à de hoje (o bloco de pontuação virou a função aninhada `_run(dkm)`);
  se alguma marca de base incompleta aparece no **conjunto de resultados
  do comprador** — os 15 primeiros cartões, o carro escolhido, a
  preferência declarada e o modelo da troca —, consulta-se o Places só
  para essas marcas e a pontuação roda **uma segunda vez** com as
  distâncias no mapa. Mesmas faixas (0–50 nada, 50–100 ×0,95, 100–200
  ×0,90, >200 ×0,85), mesmo `SOFT_CUTS` (o bônus de "cabe em tudo" não
  cai), e o motivo do corte rotulado: *"A concessionária Chevrolet mais
  próxima fica a N km (Cidade/UF) — distância via Google"*. Marca
  completa nunca entra nesse caminho; marca fora do resultado nunca é
  consultada (o teto de custo/latência).
- **Exibição**: o bloco `rede` é montado depois do ranking e da âncora,
  limitado às mesmas marcas do resultado; `network()` troca o
  `mais_proxima` sem-dados pelo resultado do Google quando ele existe, e
  o cartão rotula: *"Distância via Google."* (o cache faz a segunda
  consulta sair de graça).

**Testes** (Places sempre mockado, nenhuma chamada viva na suíte):
`nearest_dealer_google` perto/longe/falha/marca-completa-não-consulta; e
`recommend` de ponta a ponta com um comprador Chevrolet em São Paulo —
demérito via Google dispara a ~306 km com o rótulo, não dispara a
~10 km, e a falha do Places mantém o comportamento de hoje; Hyundai e
Ford (bases completas) nunca são consultadas.

## Item 4 — Camila: exibição por UF reconciliada com a base de lojas

`extras.network()`: para marcas de base **completa**, a contagem por UF
passa a ser derivada de `dealer_stores.csv` (a mesma base da regra da
concessionária mais próxima), com `origem: "lojas"` — a tela mostra
*"Em MG são 55 lojas da Fiat na base de concessionárias que levantamos
(dez/2026): …"*. A derivação também aposenta contagens velhas da lista
legada que os próprios localizadores já tinham corrigido: Fiat AM
3→4, Citroën PE 2→5, VW PE 6→16, Renault PE 12→11, Ford MT 5→6 — e a
Ford de Sorriso/MT, que a lista legada não tinha e a base tem (Disbrava,
a mesma loja que a regra da concessionária mais próxima mostra ao
Valdir a 3 km), de modo que o `na_cidade` dela vira verdadeiro. Os
testes das rodadas 15 e 17 que fixavam os valores legados foram
atualizados com a exceção documentada. Para marcas de base
**incompleta**, a contagem legada fica (as linhas da BYD SÃO a contagem
verificada do localizador: MG 27 — não os 22 da base parcial); a única
mudança é o **zero falso**: legado 0 com lojas presentes na base
suprime o bloco de UF em vez de ler "não tem loja no estado". Totais
nacionais intactos; só exibição.

O defeito da Camila some nas duas portas: o `rede` (Fiat MG 0→55) e o
`comprar_sp`, que lê os mesmos `pontos_uf`.

## Item 5 — Diagnóstico do quinteto de 8,5 (SÓ diagnóstico)

Nenhuma mudança de comportamento para os quatro nesta rodada.

### Ricardo (SP, CNPJ Lucro Real, teto R$ 300 mil) — falta DADO
O que o limita é a comparação com **locação de frota**: o teto que o app
mostra é uma estimativa rotulada, porque **não existe preço de locação
por modelo publicado** — as fontes públicas (Unidas Livre, VW
Sign&Drive) publicam assinatura para consumidor, não locação frotista
por modelo. Ganho concreto possível: uma fonte de preços de locação por
modelo (dado comercial, o mesmo muro das assinaturas de Localiza/Meoo).
Sem ela, **8,5 é o teto do desenho atual** para ele — nada está quebrado
nem sem explicação no cartão dele. (A renda de R$ 50 mil é estimativa de
revisão, não confirmada — mas não é ela que segura a nota.)

### Marcos (DF, primeiro eletrificado) — teto do desenho
Sem defeito aberto nomeado desde a rodada 17: a âncora é a preferência
eletrificada declarada, a guarda da âncora o isenta da regra de faixa
corretamente, Yuan Pro ≠ Yuan Plus está certo, e o King lidera com a
desvalorização BYD **medida em anúncios** (10,3–18,3%/ano) no cartão. Não
falta dado, explicação nem caminho identificável — o 8,5 é o **teto do
desenho atual do produto para eletrificados**; subir exigiria uma
funcionalidade nova, não um conserto.

### Sr. José (CE, aposentado, à vista) — teto do desenho
O platô mais antigo: desde a rodada 16 a experiência está correta e
completa — o City EX lidera, o cartão avisa com honestidade a troca de
categoria em relação ao Corolla dele ("categoria abaixo do seu carro
atual, e o seu orçamento permite subir"), a troca avalia, a compra é à
vista. Não falta dado, explicação nem caminho: o 8,5 reflete a ausência
de um "algo a mais" num perfil simples e bem servido. **Teto do desenho
atual** — parar de perseguir, salvo funcionalidade nova que o Breno
queira.

### Josefa (PE, primeiro 0 km, orçamento apertado) — teto do desenho
Platô honesto: o orçamento dela (R$ 90 mil, parcela de R$ 1.400) é
apertado de verdade contra os preços do mercado — o nº 1 passa do teto
declarado **com a explicação completa no cartão**, o alerta de 20% da
renda dispara ao vivo, e o demérito de distância incide onde deve ao
redor dela (Geely Recife 118 km, GAC 117 km, JAC São Paulo 2.041 km)
sem tocar no nº 1 dela, que tem loja perto. O limite é o mundo real, não
o app. **8,5 é o teto do desenho atual para o perfil dela.** (Com o item
3 desta rodada, os Chevrolet da lista dela passam a poder receber o
corte de distância via Google — completude da regra, não um defeito
diagnosticado dela.)

## Item 6 — Anderson: desempate do top 3

Os três Hyundai dele empatam em 80 desde a rodada 18 e a ordem não se
explicava. A ordenação já tinha critério — melhor na maior prioridade do
comprador, depois o menor custo mensal (a mesma chave do `sorted`) — e
agora o cartão do nº 1 o diz, no padrão da explicação da Saveiro
(rodada 17): *"Empata em 80 com o …: fica na frente porque [é melhor em
X, a sua maior prioridade / custa R$ N/mês a menos para ter / nota e
custo empatados — a ordem não muda a recomendação]"*. A passagem roda
depois da ordenação, só em empate exato no topo, e não duplica quando a
linha da rodada 17 ("Fica em 1º…", para o nº 1 mais caro) já explicou a
liderança. Só exibição. No fixture local o empate aparece em Camila,
Valdir e Sônia (e no Paulo promovido, via item 2); o do Anderson é
conferido ao vivo.

## Verificação

- **Suíte completa + golden antes do push: 635 testes verdes** (617 da
  rodada 19 + 18 novos da rodada 20), incluindo a suíte golden das 18
  personas. Duas exceções documentadas em testes antigos, ambas do
  item 4 (contagens derivadas da base de lojas substituindo a lista
  legada): rodadas 15 (Fiat AM, Citroën PE, Renault PE, VW PE) e 17
  (Ford MT 5→6, com Sorriso virando `na_cidade` verdadeiro).
- **Push**: commit `94f1d25` sobre `8a2c0f5`; árvore remota conferida —
  0 ocorrências de `secrets.json`.
- **Suíte live depois do deploy: 13/13** (as 8 anteriores + 5 novas da
  rodada 20).
- **Spot checks ao vivo (curl, payloads da rodada 19):**

  - **Rafael (item 1)**: o "Cabe no bolso" sugere **só** o Onix Plus LT
    (automático) — o HB20S Comfort manual sumiu; o texto da seção traz o
    enquadramento honesto. Nº 1 inalterado (Onix Turbo AT, 70).
  - **Paulo (item 2)**: Tiggo 7 Sport em 2º com o texto reescrito — *"Tem
    a maior nota da lista (86), mas custa R$ 139.990, bem abaixo da faixa
    do seu orçamento de R$ 240.000 — por isso aparece como Super oferta,
    atrás de quem está na faixa."* — sem "Fica em 1º" e sem
    `orc_contexto`. Nº 1 inalterado (Corolla Cross XRX Hybrid, 83).
  - **Camila (itens 3 e 4)**: Fiat em MG = **55 lojas** (`origem:
    lojas`; era o "0 pontos"), no `rede` e no `comprar_sp`; Chevrolet
    `mais_proxima` via Google — *Chevrolet Lider BH Andradas, Belo
    Horizonte, 1 km* — sem corte (≤50 km). Nº 1 inalterado (Tracker, 89).
  - **Anderson (item 6)**: top 3 segue o trio Hyundai em 80, e o cartão
    do nº 1 agora explica: *"Empata em 80 com o Hyundai HB20 Platinum
    1.0 Turbo AT: fica na frente porque é melhor em custo mensal (bom),
    a sua maior prioridade."*
  - **Invariantes**: Irene com 3 menções a "21,5"; Lucas sem "Cabe no
    bolso"; Ricardo sem regra de faixa; João com âncora `tyt-hilux-sr` e
    Ford/Toyota a 6 km pela base própria (caminho inalterado); Josefa
    com os cortes da base própria **idênticos** aos da rodada 19 e a
    Chevrolet respondendo via Google em Caruaru (Autonunes, 2 km, sem
    corte); Marcos com a BYD via Google em Brasília (Saga, 8 km, sem
    corte) e o King nº 1/âncora em 80.
  - **Nº 1 e âncoras: nenhuma das 18 personas mudou** (id e nota do nº 1
    idênticos aos da rodada 19 em todas).
  - **Efeito desenhado do item 3 fora do top (Valdir)**: as marcas de
    base parcial da lista dele passaram a receber o demérito pela
    primeira vez — GWM (mais próxima via Google: Lucas do Rio Verde,
    64 km, faixa ×0,95): Poer P30 95→90 (4º→7º), H9 36→34; Mitsubishi
    (Sinop, 82 km, ×0,95): Triton HPE 92→88 (6º→12º). O nº 1 dele
    (Ranger XLS, 100) e a âncora (Hilux SR) não mudaram; é a regra
    aprovada incidindo onde antes não havia distância nenhuma.
