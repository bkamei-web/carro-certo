# Rodada 37 — Fechamento dos buracos de dados do nicho eletrificado chinês + correção do Jaecoo 5

Origem: na noite de 2026-12-16, ao fechar o escopo do nicho do piloto
(9 marcas chinesas eletrificadas — BYD, GWM, Caoa Chery, Omoda & Jaecoo,
Geely, GAC, Caoa Changan, Leapmotor e Jetour, esta incluída por decisão
expressa do Breno), o Breno ordenou: "Faça os fechamentos destes buracos"
(2026-12-16 22:12) — completar catálogo e rede das marcas do nicho, sem
tocar em coleta diária, ReefAPI, Apify ou sweep do Instagram.

A rodada parou no gate de integridade das personas (relatório
`rodada37-gate-bloqueio.md`, 2026-12-17 00:32–01:05): os dados novos
mudaram #1/âncoras/notas de personas porque os scores têm componentes
relativos ao conjunto do catálogo. Em 2026-12-17 07:33 o Breno autorizou
a conclusão — "Corrija o jaecoo 5 e pode seguir com a publicação" —
aceitando os diffs como consequência intencional da expansão e ordenando
a correção do Jaecoo 5 (item próprio abaixo). A publicação seguiu o
protocolo completo da rodada.

## Backup (antes de qualquer mudança)

Backup pré-rodada verificado: tag `backup-2026-12-16-cca3939`, SHA do tar
`ab1dc48a…` conferindo com `~/workspace/carro-certo/backup-codigo.md`.
Baseline de produção pré-deploy capturada em `rodada37_pre/` (39 arquivos,
18 personas + sondas + avaliações).

## O que entrou — catálogo 187 → 208 versões

21 linhas novas, nenhuma linha pré-existente reprecificada ou alterada
(a única exceção é a correção do Jaecoo 5, abaixo). Preços de tabela
vigentes em dez/2026, verificados 1 a 1 contra fontes oficiais ou
imprensa especializada verificável (incl. reajustes de 04/12/2026 de
Omoda/Jaecoo lidos do site oficial via Notícias Automotivas; AVATR 11 no
site oficial avatr.caoachangan.com.br):

- **Caoa Changan (marca nova no catálogo, 3 versões):** CS55 Ultra Hybrid
  PHEV — R$ 194.990; AVATR 11 (5 lugares) — R$ 599.990; AVATR 11
  (4 lugares) — R$ 619.900.
- **Jetour (marca nova no catálogo, 10 versões, 100% PHEV):** S06 Advance
  R$ 199.900, S06 Premium R$ 229.900, T1 Advance R$ 249.900, T1 Premium
  R$ 264.900, S08 Premium R$ 259.900, T2 Advance R$ 289.900, T2 Premium
  R$ 299.900, T2 XWD R$ 349.900, G700 (5 lugares) R$ 469.900, G700
  (6 lugares) R$ 499.900.
- **Caoa Chery:** Tiggo 9 PHEV — R$ 309.990 (completa a linha eletrificada).
- **Omoda:** 5 SHS-H (HEV) Luxury R$ 167.990 e Prestige R$ 186.990;
  E5 (BEV) R$ 160.990 e R$ 185.990; 7 SHS PHEV Prestige R$ 279.990.
- **Jaecoo:** 7 SHS-P Elite R$ 190.990 e Prestige R$ 257.990.

`data/equipment.csv`: +5 linhas de equipamentos das versões novas.

## Correção do Jaecoo 5 (ordem expressa do Breno, 2026-12-17)

O Jaecoo 5 é vendido no Brasil **somente** como híbrido (SHS-H), mas
estava catalogado como ICE ("1.6 Turbo", 147 cv). Corrigidas as duas
linhas em `data/catalog_new.csv`, seguindo o padrão das demais linhas
HEV do catálogo:

- `fuel`: ice → **hev**; versão: "Comfort/Prestige 1.6 Turbo" →
  **"SHS-H Comfort/Prestige"**; potência 147 → **224 cv** (1.5 turbo
  135 cv + elétrico 204 cv = 224 cv combinados); consumo 9,6/11,2 →
  **15,5/13,7 km/l** (Inmetro, gasolina, não-flex). Fontes: Webmotors,
  Notícias Automotivas, AutoEntusiastas.
- **Preços intocados** (R$ 154.990 / R$ 179.990). Observação registrada,
  sem aplicação nesta rodada: a tabela oficial de dez/2026 já exibe
  R$ 155.990 / R$ 180.990 (reajuste de 04/12/2026).
- Porta-malas mantido em 480 L: uma fonte de clube de proprietários cita
  410 L, sem fonte oficial — não se altera número sem fonte oficial.

Efeito direto da correção: o Jaecoo 5 entra nos rankings de eletrificados
— localmente vira o #1 e a âncora do Eduardo (ver gate) e ao vivo entra
no top-3 dele.

## Rede de concessionárias

- **Jetour: +85 lojas de venda** construídas do localizador oficial
  (23 UFs, geocodificadas). `dealer_network.csv` registra 88 pontos —
  os 85 de venda + 3 pontos só de pós-vendas, que ficam **fora** da base
  de vendas. Cobertura da Jetour registrada como completa.
- Geely (75), GAC (80), Leapmotor (66) e Omoda & Jaecoo (106, rede
  compartilhada) já estavam completas — a auditoria da rodada corrigiu
  um relatório anterior que as dava como gap.

## Gate de integridade — diffs aceitos pelo Breno (2026-12-17)

Os scores têm componentes relativos ao conjunto do catálogo; expandir
187 → 208 versões e corrigir o Jaecoo 5 moveram personas. O Breno
aceitou os diffs abaixo ao autorizar a publicação; os pins foram
atualizados para eles (precedente: Rodada 19, item 6):

- **Renata:** #1 local Spin Premier → Jeep Commander Longitude; o
  Commander entra também na lista de âncoras esperadas (a âncora dourada
  Spin Premier não mudou). No why do Tiggo 8 Pro, a linha da 3ª fileira
  passa a carregar o veredito no formato atual ("serve para
  adolescentes, com 193 L de porta-malas com os 7 lugares em uso
  (testes da imprensa)").
- **Fernanda:** #1 local Virtus Sense AT → Honda City EX.
- **Bianca:** #1 local HB20 Limited TGDI → GM Tracker (base).
- **Eduardo:** #1 local e âncora Yaris Cross XRE HEV → **Jaecoo 5
  Comfort** (efeito direto da correção para HEV).
- **Sônia (PcD):** cartões acima do teto 99 → **106** (+7 das versões
  novas).
- **Camila:** Tracker 87 → **88**.
- **Song Pro GS (DEFAULT_STATE):** priority_score **fica 77** no estado
  canônico (ver "dois estados da suíte", abaixo); score final 10
  inalterado.
- **Paulo:** ver abaixo — o líder não muda em nenhum dos estados.
- Pins mecânicos de catálogo: watchlist de dealer-ads 98 → **107**
  pares; EXPECTED_TERMS (F7) +9 termos (Caoa Changan AVATR 11/CS55,
  Tiggo 9, Jetour G700/S06/S08/T1/T2, Omoda E5).

### Os dois estados da suíte (divergência pré-existente, documentada)

A suíte local tem dois estados reprodutíveis, e dois pins dependem de
qual deles vale:

1. **Estado canônico (suíte completa):** `tests/test_depreciation.py`
   roda antes das personas douradas e ingere 30 anúncios reais do
   Leapmotor C10 na base compartilhada (é o comportamento projetado
   daquele teste); os componentes relativos ao mercado leem o C10 com
   depreciação **medida**.
2. **Estado parcial (subconjuntos):** sem esse ingest, numa base temp
   fresca, os mesmos componentes leem o C10 por **estimativa**.

Os diffs medidos na auditoria de retomada (subconjunto) eram do estado
parcial: Paulo com super_oferta Nivus Highline e Song Pro com
priority_score 78. No estado canônico — o da suíte completa, que é o
gate da rodada — os valores finais são:

- **Paulo:** o maior nota local passa a ser o próprio Corolla Cross XRE
  (86, contra 85 do Kardian Techno, o maior nota pré-rodada): a regra de
  faixa não dispara localmente porque não há o que promover — **o líder
  é o mesmo carro que a regra promovia**. O teste do Paulo foi
  reescrito para esse comportamento, mantida a guarda do preço dentro da
  faixa [80%, 105%]. Ao vivo a regra segue disparando para o Paulo,
  idêntica ao baseline (promovido Corolla Cross XRX Hybrid,
  super_oferta Tiggo 7 Sport) — e segue guardada por
  `tests/test_live_anchor.py`.
- **Song Pro GS:** priority_score **77** (inalterado); o 78 do estado
  parcial fica registrado aqui, sem pin.

Nenhum outro pin depende do estado: todos os demais diffs aceitos valem
nos dois.

## Testes

- Subconjunto afetado (8 arquivos): 294 passed / 0 failed.
- Suíte completa, execução 1 (pins da auditoria, estado parcial):
  893 passed / 2 failed / 25 skipped — as 2 falhas eram exatamente os
  dois pins de estado (Paulo e Song Pro), o que expôs a divergência.
- **Suíte completa, execução final (gate): 895 passed / 0 failed /
  25 skipped em 885,27 s** — verde integral, com os pins no estado
  canônico. Log: `r37_suite_final2.log`.

## Verificação live (produção, pós-deploy — commit de código `fc807d0b`)

- `GET /api/health`: `catalog_versions: 208`, `listings: 59649`,
  `synthetic_share: 0`, `as_of: 2026-11`.
- `GET /api/catalog`: 208 itens; Caoa Changan (3) e Jetour (10)
  presentes; Jaecoo 5 Comfort/Prestige com `fuel: hev`, versão SHS-H,
  224 cv, 15,5/13,7 km/l e preços intocados.
- Replay das 18 personas contra a baseline `rodada37_pre/` (39 arquivos
  comparados, diff profundo sem `updated_at`):
  - **#1 muda só onde foi aceito:** Bianca Onix Premier → **Tracker**
    (86). Nenhuma âncora muda; nenhum carro-plano muda fora a Bianca.
  - **Eduardo:** #1/âncora Yaris Cross XRE HEV intactos; o Jaecoo 5
    Comfort corrigido entra no top-3 ao vivo (81) e o Prestige é o 4º
    (78); Omoda 5 SHS-H é o 5º (77).
  - **Paulo:** faixa idêntica ao baseline (promovido XRX Hybrid,
    super_oferta Tiggo 7 Sport); só o 3º do top-3 muda (Tiggo 5X Pro →
    Kicks Advance).
  - **Renata:** #1 Tiggo 8 Pro intacto (91 → 93); Commander Longitude
    entra no top-3 (89), como aceito.
  - Drifts de nota em #1 inalterados: Eduardo +1, Fernanda +1,
    Renata +2, Ricardo +1 (componentes relativos ao catálogo).
  - 3º slot do top-3 muda ainda em José (Virtus Comfortline → Tiggo 7
    Sport), Marcos (Song Pro GL → Yaris Cross XRX HEV) e Ricardo
    (Corolla GLi HEV → GWM H6 HEV2) — recomposições relativas, com
    #1/âncora intactos.
  - `avaliacoes_na_base`: 182 → 190 (as 8 famílias novas com avaliação).
  - As demais personas: #1/top-3/âncora byte-idênticos ao baseline.

## Ausências verificadas e gaps (não resolvidos nesta rodada)

- **Rede Caoa Changan: não extraível via web** — cobertura registrada
  como `nao`/0 lojas. Nenhuma loja inventada.
- **Refresh de endereços BYD (201) e GWM (67): não extraível via web**
  nesta rodada; os totais de rede já estavam no `dealer_network.csv`.
- **AVATR 11:** potência no catálogo 578 cv; imprensa cita 585 cv —
  mantido o valor da fonte usada no cadastro, divergência registrada.
- **Jaecoo 7:** `ev_range_km` 90 herdado do cadastro; imprensa/Inmetro
  MY2027 cita 79 km — mantido e registrado para revisão com fonte
  oficial.
- **Jaecoo 5:** porta-malas 480 L (catálogo) vs 410 L (fonte de clube);
  tabela oficial dez/2026 em R$ 155.990/180.990 vs R$ 154.990/179.990
  catalogados — ambos registrados na seção da correção, sem aplicação.

## Não tocado (por ordem do Breno)

Coleta diária de anúncios, ReefAPI, Apify e sweep do Instagram —
nenhuma integração nova ou alterada. `secrets.json` permanece só local:
árvore remota pós-push com 233 arquivos e **0 secrets.json**.

## Commits

- Código + dados + pins: `fc807d0bfd9db4a18b8ce8bfdf98bdd369e57a84`
  (sobre `cca3939a62db45e620c4217fca046a2be82276e7`).
- Este documento: commit seguinte, via o mesmo helper
  (`gh_push_round37.py docs`).
