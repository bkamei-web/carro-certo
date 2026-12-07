# Preços de assinatura (carro por assinatura)

Preços oficiais de assinatura vivem em `data/subscription_prices.csv` e entram no
app via `POST /api/admin/subscriptions/import` (ver `app/subscribe/__init__.py`:
`import_quotes`). O app usa o preço oficial por até 21 dias (`FRESH_DAYS`); sem
preço oficial recente, mostra uma estimativa de 2,4% do preço do carro, marcada
como estimativa. Um preço sem versão é o "a partir de" do modelo: vale para a
versão de entrada e é referência (não preço exato) para as demais.

## Fontes que dá para ler sem cadastro

| Programa | Fonte | O que a home mostra |
|---|---|---|
| Unidas Livre (`unidas_livre`) | https://livre.com.br/ | Um preço "a partir de" por modelo, sem versão, prazo ou franquia de km. Uma linha por modelo. |
| VW Sign&Drive (`vw_signdrive`) | https://vwsignanddrive.com.br/ | Grade por versão embutida no HTML como centavos (`minMonthlyInstallment` / `maxMonthlyInstallment`); a `bestOffer` traz prazo, km/mês e cor da melhor oferta. Uma linha por versão, mensalidade = mínimo, máximo registrado em `nota`. |

## Coletar

```bash
python -m scripts.collect_subscriptions                          # os dois programas
python -m scripts.collect_subscriptions --program unidas_livre   # só um
python -m scripts.collect_subscriptions --out data/outra.csv     # outro destino
python -m scripts.collect_subscriptions --debug-dir /tmp/dbg     # salva o HTML lido
```

O script só lê páginas públicas (sem login, sem cadastro) e só escreve preços
que estão na página: prazo e km ficam em branco quando a página não os informa.
A saída padrão é `data/subscription_prices_new.csv` — o script nunca sobrescreve
`data/subscription_prices.csv`. O resumo em JSON mostra programas, linhas e
modelos. Antes de importar, confira as linhas: modelos que ainda não estão no
catálogo (hoje: Hyundai i20 e BYD Atto 2, que a Unidas lista) são recusados
pelo import com "não está no catálogo" e precisam entrar no catálogo primeiro.

## Importar

```bash
curl -X POST https://<app>/api/admin/subscriptions/import \
  -H "x-admin-token: $CARROCERTO_ADMIN_TOKEN" \
  -F "file=@data/subscription_prices_new.csv"
```

A resposta traz `importadas` e `erros` por linha. O CSV tem as colunas
`programa,marca,modelo,versao,mensalidade,prazo_meses,km_mes,km_excedente,uf,inclui,fonte_url,data,nota,valido_ate`
(`data` = dia da leitura, `valido_ate` = leitura + 21 dias). As linhas antigas
do Fiat no `subscription_prices.csv` vieram de uma matéria de maio/2026 e estão
vencidas: ao importar o arquivo novo, decida se elas saem — não são
apagadas nem mantidas automaticamente.

## Frescor

Rode o coletor ao menos a cada 21 dias (o ideal é semanal, junto com a coleta
de ofertas). Preços com mais de 21 dias são ignorados pelo app; a semente em
`app/main.py` só importa linhas de `subscription_prices.csv` com menos de 60 dias.

## Fontes que NÃO dá para raspar

Localiza Assinatura, Fiat por Assinatura, Renault On Demand, Kinto e Porto
Carro Fácil só mostram preços depois de cadastro e análise de crédito — não há
atalho técnico; os preços delas só entram por cotação do comprador (campo
`assinatura` na simulação) ou por acordo comercial. Por isso o coletor cobre
só Unidas Livre e VW Sign&Drive.

## Melhor assinatura em destaque (rodada 15, item 7)

Decisão da rodada 15, fase 3: **não há boost no ranking** — a melhor
assinatura é destacada num bloco próprio (`melhor_assinatura`, no topo da
resposta de `/api/simulate`), e o ranking continua ordenado só pela nota.
Dois motivos:

- o sinal de interesse (`interesses: [..., "assinatura"]`) só é enviado no
  pedido (`POST /api/orders`), nunca chega ao `simulate` — um boost
  condicionado a ele seria código morto;
- um boost distorceria a ordem que o comprador vê (a nota é o critério do
  ranking; a assinatura é uma forma de pagar, não um atributo do carro).

O bloco pega, entre os 6 primeiros do ranking com preço oficial e
veredito "assinar", o de maior economia (limite − mensalidade), e traz
carro (id, nome, posição), programa, mensalidade, limite mensal, economia
por mês, veredito e texto. Sem preço oficial em nenhum dos 6, o bloco é
`null` — honesto, sem estimativa no destaque (a estimativa continua nos
cartões e no passo de assinatura).

## Outros programas: o que foi verificado em 2026-12-07 (item 7)

Revisão da pesquisa de 2026-12-06. Unidas Livre e VW Sign&Drive seguem
sendo os **únicos programas nacionais com preços públicos** no site. O
que mudou no levantamento:

- **Parvi Assinatura – Flua** (`flua.parviassinatura.com.br`): programa
  de assinatura do grupo Parvi (Jeep em Recife/PE) **com preços públicos**
  — Compass Longitude a partir de R$ 3.649/mês, Compass Série S
  R$ 3.789/mês, Renegade Longitude MHEV R$ 3.719/mês, Commander Limited
  MHEV R$ 6.659/mês (18–36 meses, 1.000 km/mês). É um programa **regional
  de um grupo de concessionárias**, não nacional como Unidas e VW: entrar
  no coletor exigiria um coletor por grupo e um mapeamento por praça.
  Candidato para depois, não incluído nesta fase.
- **Bremen Sign&Drive** (`salvador.bremensignanddrive.com/planos/`): páginas
  de concessionária do mesmo programa VW Sign&Drive (ex. T-Cross 200TSI a
  partir de R$ 2.649/mês, Taos Highline R$ 4.529/mês) — não é um programa
  novo.
- **Awto Meses** (`web.awto.com.br/awtomeses/`): assinatura ultraflexível,
  mas **sem preços públicos** ("para valores específicos, entre em contato").
- Localiza/Meoo, Fiat, Renault, Kinto e Porto: seguem sem preço público
  (cadastro e análise de crédito antes de qualquer valor), como em 2026-12-06.
