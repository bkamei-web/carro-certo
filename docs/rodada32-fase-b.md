# Rodada 32 — Fase B (parte reversível): entrada e refino unificado (Caminho curto)

**Data:** 2026-12-15. **Autorização:** Agente Breno (autoridade de código de 2026-12-15, com backup verificado + protocolo integral). **Base:** auditoria de simplificação de 2026-12-14, Seções 3.1, 3.2 e 5 (Fase B). **Fase C NÃO faz parte desta rodada** (plano em camadas é bloqueado por dados: exige a leitura da Fase A). **Commits:** código `c0f0086` sobre `e760714`; este documento entra no commit seguinte.

## Snapshot pré-mudança (obrigatório, verificado antes de qualquer código)

- Head de `origin/main`: `e76071438d7e20a32e6e883cef8d80c98277cd2a` (Fase A `f46ff15` + docs `e760714`); árvore remota `98d3ae81a8bab4632fffc8bbb24a13eb147b8552` — o espelho local em `repo-r32a` (commit `d148a3f`) teve hash de árvore **idêntico** ao remoto.
- Tag anotada `backup-2026-12-15-e760714` (objeto `3e86060a944e6b83273edaec65ba8ad1cae7c5a8` → `e760714`), criada e verificada via Git Data API.
- Arquivo local `~/workspace/carro-certo/backups/carro-certo-codigo-2026-12-15-e760714.tar.gz` (204 arquivos do commit + `MANIFEST.txt`), SHA-256 `ea47c59f744e155a59e4c1f974d0fec586c7f57ef2e8bb8c8ff820219b2e9ee7`; **0 `secrets.json`** (árvore recursiva remota, `git ls-tree` local e listagem do `.tar.gz`). Registrado em `~/workspace/carro-certo/backup-codigo.md`.

## Baseline pré-rodada

`~/workspace/carro-certo/rodada32b_pre/` — 39 arquivos de requisição (18 personas + sondas: payloads `simulate` + payloads de avaliação do usado + `.req.json`), capturados da produção no head `e760714` com o mesmo procedimento da Fase A (`rodada32b_run_pre.py`).

## Pontos de ajuste (todos executados, exceto onde indicado)

### B1 — Link do formulário completo rebaixado (auditoria 3.1) ✅
Na home, "Prefiro responder o formulário completo" deixou de ser um botão `btn ghost` competindo com "Ver meus carros" e virou **link de texto** (`linkbtn`) logo abaixo do CTA primário, com a cópia "Prefere o formulário completo, com todas as perguntas?". **Nada foi removido:** mesmo destino (`data-qfull` → passo `voce`, com o beacon `completo_inicio` da Fase A intacto), o wizard completo segue intacto e a 1 toque, e os caminhos CNPJ/rural/PcD dentro dele não mudaram. O botão "Ver um exemplo pronto" não foi tocado.

### B2 — Grade de prioridades 0–5 como último bloco do refino ✅
No caminho padrão (rápido), a grade de 7 eixos deixou de ser pedágio pré-resultado: ela é o **último bloco nomeado do refino pós-resultado** ("Quer pesar o que importa para você?"), alcançável em **1 toque** dos resultados (chip que abre o bloco inline), escrevendo no **mesmo `S.p.pr`** — respostas já dadas (por qualquer porta) aparecem marcadas. A grade vive num único construtor (`prioGridHTML()`), compartilhado com a Q4 do wizard: a saída renderizada de `fQ4()` é **byte-idêntica** à anterior (verificado por comparação direta, 7.715 caracteres), ou seja, quem entra pelo wizard encontra as mesmas telas de hoje. A grade **não** virou pergunta da fila do refino: fila, medidor de perfil (base 3+5) e ordem de impacto (troca → entrada → lugares → uso → renda) estão inalterados — só muda *quando* a pergunta é feita, nunca a nota: para o mesmo estado final, as notas são idênticas (provado pelo gate de integridade abaixo, diff zero).

### B3 — "Ajustar respostas" aponta para o refino unificado ✅
Onde "Ajustar respostas" aparece (barra de progresso dos passos `carros`, `plano` e `reserva`), o botão agora é a ação `data-ajustar`: abre o **refino sobre os resultados** (passo `carros` com `S.ui.refShow`), com todas as respostas correntes no mesmo `S.p`, pré-preenchidas — em vez de navegar para a primeira tela do wizard (`voce`) como um caminho paralelo. Para perfis do wizard (`ui.quick=false`), o refino continua **oculto por padrão** (invariante da rodada 28 preservada e testada); ele só aparece quando o comprador pede via "Ajustar respostas". Mesmo com a fila completa, o bloco final do refino (B2/B4) fica acessível por essa porta.

### B4 — Ramos por declaração dentro do refino (auditoria 3.2) ✅
O refino ganhou o bloco de declaração **"A compra é por CNPJ ou como produtor rural?"**: ao declarar CNPJ, abrem regime + desconto de venda direta (os mesmos campos de `fQ1`); ao declarar produtor rural, abre só o desconto VD; quem declara CPF **não vê nenhum campo fiscal**. Quem não declara, nunca vê regime nem desconto. O toggle PcD permanece onde já estava: na pergunta "uso" do refino (e na Q2 do wizard). O comportamento de ramos do wizard completo não mudou (testado).

### B5 — Diretriz A7 (pagamento primeiro): parcela-alvo opcional no fluxo rápido ✅
A home ganhou o campo **opcional** "Parcela-alvo por mês" escrevendo em `p.parcMax` — o campo **já existia** no perfil e **já fluía** para o payload do `simulate`; é só hierarquia de entrada, sem campo novo e sem matemática nova (testado: informado, o valor vai ao payload; não informado, permanece `null`). A cópia do campo registra a doutrina das rodadas 26/27: "Se não informar, nada é presumido sobre a sua parcela" — nenhuma afirmação é derivada de um `parcMax` não informado (todas as guardas existentes de `S.p.parcMax` no front e no servidor seguem como estavam). Se o comprador informa só a faixa de preço, o app continua falando em termos de faixa.

### B6 — Reserva em dois estágios: VERIFICAÇÃO (sem construção) ✅ documentado abaixo
O fluxo de pedido atual **não foi alterado** nesta rodada, e a futura reserva mínima com sinal Pix (spec de transação, Onda 2) permanece um objeto **separado** do pedido atual — ver a seção própria.

## Mudanças em testes existentes (divulgadas)
- `tests/test_round28.py` e `tests/test_round29.py`: **uma asserção de cópia cada** atualizada para o novo texto do link do formulário completo (mudança de cópia projetada do B1) — nenhuma outra asserção mudou.
- `tests/test_round32b.py` (**novo, 8 testes**): B1 (link, não botão; abaixo do CTA; `data-qfull` preservado), B5 (campo presente; flui ao payload; não informado = `null`), B2 (Q4 do wizard intacta; bloco final do refino abre em 1 toque com respostas marcadas; grade fora da fila/medidor), B4 (campos fiscais só após declaração CNPJ/rural; wizard Q1 intacto), B3 (`data-ajustar` substitui a navegação; refino oculto para wizard até ser aberto; fila completa mostra só o bloco final).
- `app/eventos.py` **não** foi tocado: a lista fechada da Fase A segue exata (as respostas dos blocos novos recalculam pelo caminho normal de simulate; `empresa`/`prio` não são dimensões de `refino_resposta` — decisão consciente para não reabrir a lista fechada nesta rodada).

## B6 — Verificação da reserva em dois estágios (somente leitura de código)

**Pergunta:** o `POST /api/orders` atual aceitaria criar o pedido com identificação mínima (nome/contato/cidade + carro escolhido) e completar o restante depois?

**(a) Campos estritamente exigidos hoje para criar um pedido** — modelo `OrderIn` (`app/main.py:2401–2415`) e validações de `create_order` (`app/main.py:2440–2505`):
- Obrigatórios no corpo: `state` (o estado completo do app — dele saem UF, carro do plano e o `simulate` que recalcula preço/troca/pagamento no servidor), `nome` (≥2 caracteres), `contato` (≥6; precisa passar em `_contact_ok`: e-mail válido ou ≥10 dígitos), `cidade` (≥2; precisa constar da lista de municípios da UF do perfil — `_city_in_uf`), `consent=true` (sem consentimento, 400).
- Já **opcionais** hoje: `telefone`, `email`, `cpf`, `endereco`, `cep`, `interesses`; `com_troca` tem default. Se informados, `cpf` precisa ser válido (dígito verificador) e `email` precisa passar em `_contact_ok`.
- Condicional: se o `simulate` do estado resultar em compra CNPJ/rural (`r.cnpj`), `documento` válido (inscrição estadual de 8–14 dígitos para rural; CNPJ com dígito válido para empresa) e, para empresa, `razao_social` são exigidos **na criação** (422 sem eles).
- No servidor, `orders.create()` (`app/orders/__init__.py`) exige carro, preço, emplacamento, pagamento, UF, cidade, nome e contato — todos derivados do `simulate`, nunca do cliente.
- No front, o submit (`web/index.html`, formulário `pedido-form`) exige nome, WhatsApp **ou** e-mail, cidade validada, consentimento e — quando há `R.cnpj` — o documento; o CPF só é barrado se preenchido inválido.

**(b) Criar com o mínimo e completar depois?**
- **Criar com o mínimo: quase lá para PF.** Para pessoa física sem troca declarada, o mínimo de B6 (nome + contato + cidade + carro escolhido via `state`) **já é aceito** pela API hoje — CPF/endereço/CEP/e-mail são opcionais na criação.
- **Completar depois: não existe caminho.** O módulo de pedidos não tem nenhuma operação de atualização do comprador: as rotas são criar (`POST /api/orders`), ver (`GET /api/orders/{id}`), cancelar, decisão da concessionária, `mark_task` (só tarefas/status) e superfícies admin de aviso/tarefas. Não há endpoint `PATCH/PUT` nem função `orders.update_*` para os dados do comprador; os dados tardios (CPF, endereço, CEP, documento, razão social) ficam cifrados dentro do JSON `comprador` gravado na criação, sem escrita posterior prevista. Para PJ/rural há um segundo bloqueio: a validação do documento acontece **na criação**, então um pedido PJ mínimo teria o documento exigido já no estágio 1.

**(c) Achado:** **viável com uma mudança pequena de código** (descrita, **não feita** nesta rodada):
1. um endpoint de completar (ex.: `POST /api/orders/{id}/completar`) + uma função `orders.update_comprador()` que grave os campos tardios no JSON `comprador` com a mesma cifra e as mesmas validações de `create_order`, aceito apenas enquanto o pedido não estiver `aceito` (a concessionária só vê os dados do comprador depois do aceite — `dealer_view` já revela `comprador` só com `decision='aceito'`, então completar antes do aceite não muda o que a loja vê nem quando vê);
2. para PJ/rural, adiar a validação de `documento`/`razao_social` da criação para esse endpoint quando o pedido nascer declarado como incompleto.
**Nenhuma mudança de operação de concessionária é necessária**: SLA, roteamento, aceite/recusa e revelação pós-aceite ficam como estão. O formulário atual em um estágio só continua válido enquanto essa mudança não for rodada própria.

**Separação de objetos (explícita):** o **pedido atual** (`POST /api/orders`, preço nacional, aceite da concessionária) é o que esta verificação descreve. A **reserva mínima com sinal Pix** da spec de transação (Onda 2 — protocolo, preço travado, benefícios) é outro objeto, ainda não construído, e ocuparia o mesmo lugar no caminho curto quando existir; nada desta rodada a antecipa.

## Verificação (evidência)

- **Suíte local completa, resultado terminal:** **850 passed, 25 skipped** (baseline da Fase A: 842/25; **+8 testes novos** da Fase B; nenhuma falha).
- **Push:** commit de código `c0f00868ff4a74c27451f4ad227b255f103aef8f` sobre `e760714` via Git Data API, lista explícita de 4 arquivos (`web/index.html`, `tests/test_round32b.py`, `tests/test_round28.py`, `tests/test_round29.py`); árvore remota com **0 `secrets.json`**.
- **Produção:** `GET /api/health` ok (59.649 anúncios, 187 versões, `synthetic_share` 0); a página servida contém os marcadores novos (link "Prefere o formulário completo, com todas as perguntas?", campo "Parcela-alvo por mês (opcional)", `data-ajustar`, blocos do refino) e **não** contém mais a cópia antiga do botão.
- **Gate de integridade:** replay dos 39 arquivos da baseline `rodada32b_pre/` contra a produção pós-deploy, com deep-diff (descartando só `updated_at`): **TOTAL_DIFFS 0** — nenhum payload de `simulate` ou de avaliação do usado diferiu, nem mesmo ruído de rolagem de taxas do BCB (baseline e replay na mesma janela). Checagem de invariantes separada: **violações = 0** — identidade e ordem dos `recs`, notas, âncora, carro do plano e `state.car` idênticos; **todas** as avaliações do usado idênticas. **Chaves de apresentação novas em payloads: nenhuma** — a Fase B é só ordem/hierarquia do front, como projetado.

## O que fica

- Fase C (plano em camadas + eventual formulário de reserva em dois estágios, se a mudança pequena do B6 for aprovada em rodada própria) continua **bloqueada por dados**: a primeira leitura honesta do funil da Fase A é em ≥4 semanas de coleta ou ≥1.000 `inicio_view`.
- Nenhuma mudança de nota, ordem, âncora, avaliação, oferta ou matemática do `simulate` foi feita ou é necessária para esta fase.
