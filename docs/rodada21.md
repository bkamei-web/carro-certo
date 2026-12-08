# Rodada 21 — item avulso: formulário abre vazio no primeiro acesso

Data: 2026-12-07. Reportado pelo Breno testando online ("Os campos continuam
vindo preenchidos") e aprovado por ele no chat ("Pode limpar todos para o
primeiro acesso"). Correção só de apresentação/estado (`web/index.html`):
nenhuma conta, default ou nota do backend mudou.

## Causa

A rodada dos "defaults vazios" (f10c8ea) tinha esvaziado o perfil e o
formulário da etapa 7, mas o `DEF` do wizard ainda trazia escolhas prontas no
financiamento e nos custos (`f.prazo: 48`, `f.tarifas: 1200`, `c.emplac: 950`,
`c.anos: 4`, `c.kwh: 0.95`…), o regime da empresa vinha `simples`, e — o que o
Breno via no celular — o estado salvo no navegador (`localStorage
carrocerto.v5`) era gravado quando o DEF ainda abria preenchido, então cada
acesso restaurava UF SP, 1.200 km/mês, capital e "cidade e estrada".

## O que mudou

- **DEF todo vazio no primeiro acesso.** Perfil: `regime: ''`, `vd: null`
  (UF, cidade, região, uso, câmbio, motorização, pessoas e carrocerias já
  estavam vazios). Financiamento: `prazo`, `tarifas` e `descVista` viram
  `null` — nenhum chip de prazo marcado e nenhum valor digitado. Usado:
  `saldo` e `oferta` viram `null`. Custos: `kwh`, `kwh_pub`, `emplac`,
  `anos`, `seg` e `assinatura` viram `null`, com o default documentado como
  placeholder/dica ("Em branco: R$ 950…", "Se não marcar, usamos 4 anos").
  Etapa 7: `ped.troca` não nasce marcado. O "Ver um exemplo pronto"
  (`EXEMPLO`) continua preenchendo tudo de propósito, sem mudança.
- **Payload sem os campos não respondidos** (`payloadState()`): os campos
  que a API completa quando ausentes são *omitidos* do `POST /api/simulate`
  e do `POST /api/orders`, nunca enviados como `null` — um `null` explícito
  apagaria o `DEFAULT_STATE` no merge do servidor e o `fin_options` ficaria
  sem prazo/tarifas. Omitidos, o backend aplica os defaults documentados dele
  (48 meses, R$ 1.200, R$ 950, 4 anos…) só na conta; a tela nunca mostra um
  default como se fosse escolha do usuário. As telas de resultado que liam
  `S.c.emplac`/`S.c.anos` do estado local passaram a ler a resposta da API
  (`finance.emplacamento`, `costs.tco.years`).
- **Trava na etapa 1:** sair de "Você" sem escolher a UF agora é bloqueado,
  com a mensagem inline no campo (mesmo padrão que já existia para a
  cidade): "Escolha o estado: sem ele não dá para calcular IPVA, preços nem
  as concessionárias perto de você." Sem UF a API já devolvia 422; agora a
  tela nem tenta.
- **Chave de estado v6:** `carrocerto.v5` → `carrocerto.v6`, sem migração.
  Estados v5 não são lidos, então o primeiro acesso depois desta mudança
  abre vazio em qualquer navegador (inclusive o celular do Breno, onde ele
  confere a correção). Daí em diante a restauração da sessão em andamento
  funciona como antes, e o "Recomeçar" volta para o DEF vazio novo.

## Auditoria — o que ficou e por quê

- `p.pr` (prioridades) continua tudo 0: é o ponto zero da escala
  ("0 = não importa"), não uma escolha pré-feita.
- Toggles (`pcd`, `sete_lugares`, `garagem`, `app`, `recarga`, `u.dono`,
  `u.rev`, consentimentos) nascem desligados — o estado vazio de uma caixa
  de marcação.
- `u.debitos` é acumulador interno da consulta de placa, não campo.
- O modelo de linha de cotação de concessionária (`blank()`, com prazo 48 e
  taxa 1,89) só existe quando o usuário adiciona uma cotação no passo do
  plano; não é estado do wizard e ficou como está.

## Testes

`tests/test_empty_defaults.py` estendido: o `DEF` servido não pode ter
nenhuma das escolhas acima preenchidas, a chave tem de ser `carrocerto.v6`
(sem menção a v5), o gate da UF e o `payloadState()` têm de estar na página,
e um `POST /api/simulate` com a forma exata do payload do formulário vazio
(campos defaultáveis *ausentes*) responde 200 com `emplacamento` 950, TCO de
4 anos e opções financiadas no prazo default de 48.

# Rodada 21 — reforços da preferência declarada

Item adicional do Breno na mesma rodada, depois do teste dele online:
"Mesmo não tendo carregador em casa o dolphin deveria vir pela preferência".
As sondagens em produção (8 payloads) provaram que a âncora dispara nas
duas vias (`p.preferencia` e `car`) sempre que a preferência CHEGA ao
payload — no Dolphin Mini GS com `recarga=false` e `comb="indif"` ela
ancora mesmo com o carro em 48º no ranking (corte de −14 de "sem tomada em
casa"). Na sessão do Breno a preferência nunca chegou: o estado salvo
pré-rodada-19 (v5) não tinha o campo. A troca da chave para v6 resolve a
origem; três reforços fecham as brechas restantes:

- **Auditoria de sobrevivência do estado** (`tests/test_preference_state.py`,
  rodando o `clone`/`merge` da própria página em node): o `merge` restaura
  `p.preferencia` e o carro escolhido quando o estado salvo os tem, e mantém
  o padrão vazio (`''`/`null`, nunca `undefined`) quando um estado antigo
  não os tem. Uma brecha real foi achada e corrigida: `EXEMPLO.p` NÃO tinha
  a chave `preferencia`, e o fluxo do "Ver um exemplo pronto" SUBSTITUI o
  estado (`S = clone(EXEMPLO)`, sem merge) — `S.p.preferencia` voltaria
  `undefined` por esse caminho. Chave adicionada (`preferencia: ''`).
- **Rede de segurança de visibilidade:** o `pickTop` forçava o carro
  ESCOLHIDO (`S.car`) entre os cartões visíveis, mas não a âncora vinda de
  `p.preferencia` — o cartão da âncora mostrava o carro no topo, mas a
  lista que o comprador lê não. A força-inclusão foi estendida à
  preferência declarada (mesma regra: troca a versão do mesmo modelo, senão
  ocupa o 3º lugar). Só exibição: ordem do ranking, notas e a lógica da
  âncora não mudam. Coberto em `tests/test_preference_state.py`.
- **Teste vivo novo** (`tests/test_live_anchor.py`): Dolphin Mini GS
  declarado via `p.preferencia` na combinação hostil do teste do Breno
  (Nova Lima/MG, `recarga=false`, `comb="indif"`, sem pressão de orçamento)
  — a âncora tem de ser o Dolphin Mini GS, com o carro fundo no ranking
  (≥10º) e o corte de −14 presente nos ajustes dele.

# Rodada 21 — item A: Places só devolve concessionária de verdade

Achado do teste de personas da rodada 20: para o Lucas (Uberlândia/MG), a
"Chevrolet mais próxima" via Google Places era "Casa do Chevrolet
Uberlândia | Autopeças e Acessórios" — loja de autopeças, não
concessionária (sem efeito na nota: 3 km, sem corte; mas o bloco `rede`
nomeava uma loja de peças como concessionária).

`dealers_near()` (`app/integrations/google_places.py`) agora pede
`places.types`/`places.primaryType` e filtra com `_is_dealer()`: nome com
palavra de peças/oficina (autopeças, peças, acessórios, oficina, funilaria,
pneus…) é rejeitado sempre — inclusive nas respostas do cache de 24h
gravadas antes dos tipos existirem; tipo `car_dealer` aceita (mesmo com
`car_repair` junto, o centro de serviços da loja); tipos de peças/oficina/
locadora/lava-car sem `car_dealer` são rejeitados; sem evidência de tipo,
vale o nome. Se tudo for rejeitado, a lista volta vazia com o aviso e o
`nearest_dealer_google` responde `sem_dados` — o mesmo comportamento
gracioso de hoje (GWM da Josefa). Contrato da rodada 20 intacto: mesmas
faixas, mesmo selo "Google", nada gravado em base permanente. Testes com
mock em `tests/test_google_places.py` (loja de peças rejeitada tipada e sem
tipo, oficina rejeitada, concessionária com serviços aceita, tudo inválido
→ vazio gracioso).

# Rodada 21 — item B: cartão do "Cabe no bolso" mostra a nota da admissão

Achado do teste de personas da rodada 20: o cartão da sugestão do Rafael
mostrava a nota crua (35) com "Pouco indicado para você", embora a
admissão use a nota SEM o corte de tipo (58 — o piso da rodada 20) e o
texto da seção explique a saída do tipo pedido. A seção nunca deveria
exibir o selo que o seu próprio piso existe para barrar.

A sugestão agora carrega campos só de exibição — `nota_exibida`
(`_fit_sem_tipo`, a mesma base da admissão) e `fit_exibido`
(`fit_label(nota_exibida)`) — e o cartão os prefere quando presentes; a
`score`/`fit_label` do rec, a admissão e o ranking não mudam. O texto da
seção foi ajustado para continuar verdade: a nota exibida "já desconsidera
o tipo diferente do que você pediu". Teste em `tests/test_round19.py`
fixando o caso do Rafael (35 com o corte → exibe 58 / "Combina em parte";
`score` e `fit_label` originais intactos).
