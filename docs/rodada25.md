# Rodada 25 — Os 4 ajustes de exibição da revisão de ofertas

**Origem:** a revisão de exibição da rodada 24 (`~/workspace/carro-certo/rodada-24-ofertas-revisao.md`), que conferiu selo, bloco do plano e bloco de troca nas 18 personas e achou um disparo francamente errado (João), um texto degenerado ("parcela cai para R$ 0") e dois itens menores (selo de −0,6%, "mais perto" a 1.591 km). Os 4 ajustes foram aprovados pelo Breno em 2026-12-08. Commit de código: `64434a6` sobre `bdd33c3`.

**Regra de integridade (inegociável, a mesma da rodada 24):** os ajustes tocam só o conteúdo de exibição do bloco `ofertas` — nota, ordem, âncora e avaliações ficam byte a byte idênticos, provado pelo gate abaixo.

## Os 4 ajustes

**1. Disciplina de carroceria no bloco de troca** (`_ofertas_display`, B3):
- (a) Quem declarou picape(s) em `p.corp` só recebe oferta de picape (`picape`/`picapem`) — a carroceria vira requisito duro para esse comprador, com ou sem uso de trabalho. É o caso do João (Manaus): declarou picapes compacta e média e o bloco sugeria um SUV elétrico (Geely EX5) e um SUV híbrido (Haval H6), ambos `fora do perfil` nos próprios recs dele.
- (b) Qualquer outro disparo fora das categorias declaradas continua possível, mas carrega o campo `aviso_categoria` — "É de outra categoria — você declarou sedã/hatch." — renderizado no cartão, com a mesma honestidade do texto de abertura do "Cabe no bolso". Disparo dentro da categoria declarada não tem aviso; quem não declarou tipo não está sob nenhuma das duas regras.

**2. Base financiada zero lê "cabe à vista"** (B3): quando a entrada do comprador cobre o preço anunciado (base ≤ 0, parcela 0), o texto passa a ser "Anunciado a partir de R$ X (onde); a sua entrada de R$ E cobre esse preço — ele cabe à vista, sem parcela." (variante equivalente para oferta só de taxa zero), e o cartão troca o cabeçalho "R$ N/mês a menos na parcela" por "cabe à vista com a sua entrada" (campo `a_vista`). **Só texto — a conta não muda** (a parcela continua 0 e a economia continua a parcela atual inteira). No bloco do plano o caso não ocorre: a parcela a taxa zero usa a base do próprio CDC do carro, e `pricing.loan` devolve `None` para base não-positiva — nenhuma parcela zero é produzida lá; por isso o ajuste mora no bloco de troca, onde os 4 casos da revisão estavam (Camila–Kait, Fernanda ×2, João–EX5).

**3. Piso de 2% para o selo** (B1): `por_carro` só inclui oferta com `desconto_pct >= 2`. O selo do Basalt (−0,6%, R$ 600) some de todos os cartões. O bloco do plano continua mostrando o preço qualificado sub-2% como detalhe do carro escolhido — só o selo tem piso.

**4. "Mais perto de você" só até 300 km** (B2): `anunciante_proxima` só entra no bloco do plano quando a distância inferida é ≤ 300 km; além disso o bloco cai no fallback que já existia — só as UFs onde o modelo é anunciado. Casos da revisão: Eduardo (Cuiabá/MT, 1.591 km) e Renata (Painel/SC, 1.253 km).

## Verificação

- **Suíte local: 783 testes verdes, 25 pulados** (os vivos, por desenho) — 770 da rodada 24 + 11 novos em `tests/test_round25.py` (as 4 correções, incluindo chamada direta de `_ofertas_display` com registro fabricado e renderização em node do fallback de UFs) + os testes vivos novos, que rodam à parte.
- **Suíte viva: 25/25** (22 anteriores + 3 novos: picapes-só-para-o-João, aviso de categoria do Anderson, invariantes de exibição em 5 personas).
- **Gate de integridade: PASSOU.** Diff profundo das 18 personas + 5 sondas + valuations (`rodada25_diff.py`, `rodada24_raw/` × `rodada25_raw/`): nenhuma diferença fora da chave `ofertas` (e de `car.updated_at`, o carimbo renovado a cada deploy, a exceção documentada da rodada 24) — **com uma única exceção externa**: em `camila_valuation`, o campo de exibição `fipe_reference` voltou a aparecer (R$ 54.160, dezembro/2026) porque o espelho gratuito da FIPE respondeu desta vez; na captura da rodada 24 ele estava `None` (falha/limite do espelho, o mesmo fenômeno registrado no teste de personas da rodada 23). O valor de mercado e os três canais da avaliação estão idênticos (R$ 65.182; 64.732 / 53.450 / 51.494), e a rodada não toca nenhum código de avaliação.
- **Efeitos esperados, conferidos um a um no diff:**
  - João: troca antiga [EX5, Haval H6] → nova **[Poer P30 (picapem), Maverick (picape)]** — só picapes, e com ofertas reais.
  - Avisos de categoria presentes: Anderson (Kardian e Kait, "você declarou sedã/hatch"), Josefa (Basalt, "você declarou hatch"), Lucas (Kait, "você declarou hatch").
  - À vista: Camila–Kait ("a sua entrada de R$ 94.732 cobre esse preço") e Fernanda–Kait/Kardian (entrada de R$ 126.020), sem nenhum "para R$ 0".
  - Selo sub-2%: presente em 22 arquivos da captura antiga (o Basalt em `por_carro` de todas as personas), **zero** na nova.
  - Eduardo e Renata: `anunciante_proxima` de 1.591 km e 1.253 km removidos do plano; o bloco mostra só as UFs.

## Fora desta rodada

- Nenhum efeito de oferta em nota, ordem ou âncora (regra permanente).
- Varredura recorrente: decisão separada, ainda em aberto.
