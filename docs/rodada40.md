# Rodada 40 — Redes Caoa Changan, BYD, GWM e Leapmotor completas na base de lojas

**Data:** 2026-12-22 · **Autorização:** Breno aprovou ("Sim", 22/12/2026) a
passagem pelos localizadores oficiais e a inclusão das redes como rodada
normal (backup verificado, suíte completa, gate de integridade, documento),
nos moldes da Rodada 37. Escopo: somente a base de lojas das 4 marcas —
nenhuma coleta de anúncios, sweep, integração de terceiros ou decisão de
negócio foi tocada.

**Heads:** backup `93d95c4` (tag `backup-2026-12-22-93d95c4`) → código
`eec83bb` → docs (este commit).

## Fontes (extrações dos localizadores oficiais, 22/12/2026, navegador real)

| Marca | Fonte oficial | Arquivo de extração |
|---|---|---|
| Caoa Changan | https://caoachangan.com.br/concessionarias | `rede-caoa-changan-localizador-2026-12-22.md` |
| BYD | https://www.byd.com/br/find-store (aba Vendas) | `rede-byd-localizador-2026-12-22.md` |
| GWM | https://www.gwmmotors.com.br/pt/concessionarias | `rede-gwm-localizador-2026-12-22.md` |
| Leapmotor | https://www.leapmotor.com.br/concessionarias.html | `rede-leapmotor-localizador-2026-12-22.md` |

Notas de fidelidade das extrações (transcritas, não corrigidas): o domínio
oficial da GWM é `gwmmotors.com.br` (`gwm.com.br` é uma empresa de medicina
do trabalho); o site `byd.com.br` apresentou certificado TLS inválido e a
extração entrou pelo domínio global oficial; a BYD Ananindeua aparece com
campo cidade "Belem" no localizador (a base registra a cidade real,
Ananindeua — nome da loja e endereço, BR-316 km 1, Castanheira); CEPs
truncados na visualização (Itumbiara, uma loja de Goiânia, São Carlos e São
Bernardo do Campo na Changan) foram mantidos como exibidos.

**Registro de processo:** os arquivos de extração foram reformatados/
regenerados durante a execução desta rodada (mtimes 01:10–01:44 de
23/12/2026). Antes do documento, a base final foi **reconciliada entrada a
entrada com os arquivos atuais**: BYD 258 = 258, Caoa Changan 42 = 42,
Leapmotor 108 entradas com as mesmas exclusões por critério, GWM 135
entradas com as mesmas exclusões — as únicas diferenças são as exclusões e
consolidações registradas abaixo. Uma divergência entre versões da
extração da GWM fica registrada: a primeira versão listava 3 lojas a mais
em MT (Várzea Grande, Primavera do Leste e Lucas do Rio Verde); a versão
corrigida — e a travessia do localizador, cuja conferência cruzada
(capital × Sinop) retorna o mesmo conjunto estadual — traz 4 lojas em MT.
A base segue a extração corrigida; se as 3 lojas existirem fora do
localizador, elas entram numa rodada futura de conferência.

## Critérios de inclusão (uniformes, aplicados às 4 marcas)

1. **Entram** pontos com venda de veículos: concessionária, showroom e
   ponto de venda (PV). **Não entram** entradas só-oficina nem só-peças.
2. Leapmotor: as **12 entradas marcadas [*]** na extração (visíveis só na
   primeira carga da página, nunca reexibidas) ficam **fora** — pendentes
   de confirmação futura (lista no fim deste documento).
3. **Deduplicação** por nome+endereço normalizados (regra do pipeline).
   Duas entradas no **mesmo endereço físico** (loja principal + seu
   anexo showroom/PV) contam como **um** ponto: GWM Araguaína/TO
   (Canopus + Canopus Shopping Araguaína, Alameda Araguaia 142) e
   Leapmotor Pouso Alegre/MG (Via Mondo + seu PV no mesmo km 107).
4. Endereços/telefones **transcritos como exibidos** (quirks preservados);
   nada inventado ou completado. Na BYD, o CEP de 8 dígitos que o
   localizador embute no fim do endereço foi retirado do campo endereço
   (a base nunca carregou CEP nesse campo); a cidade foi canonizada
   contra `data/municipios.json` pela regra do pipeline (única cidade sem
   canonização exata: "Monlevade" da BYD João Monlevade, mantida como
   publicada).
5. Totais reconciliados com os localizadores sob estes critérios
   (antes/depois e exclusões abaixo).
6. **Cobertura completa** somente onde a travessia sustenta: as 4 marcas
   viram `completa=sim`, e a regra da loja mais próxima (com o demérito
   por distância) passa a valer para elas — consequência esperada e
   autorizada desta rodada. Para essas marcas, o fallback do Google
   Places deixa de ser consultado (comportamento desenhado na Rodada 20).

## Antes / depois por marca

| Marca | Base atual | Extraídas | Excluídas (critério) | Nova base | UFs |
|---|---|---|---|---|---|
| Caoa Changan | 0 | 42 | 0 | **42** | 17 |
| BYD | 201 | 258 | 0 | **258** | 27 |
| GWM | 67 | 135 | 3 só-oficina + 1 mesmo endereço | **131** | 27 |
| Leapmotor | 66 | 108 | 12 não confirmadas [*] + 9 só-oficina + 2 só-peças + 1 mesmo endereço | **84** | 27 |
| **Total da base** | **4.002** | | | **4.183** | |

Exclusões nominadas — GWM só-oficina: Germânica (Oficina Ribeirão Preto),
Euroville (Oficina Uberlândia), Navesa (Oficina Goiânia); mesmo endereço:
Canopus (Shopping Araguaína). Leapmotor só-oficina: Stefanini Piracicaba,
Marajo Bauru, Bari Petrolina, Comauto Rio Branco, Primavia Palmas, Ascia
Sinop, Trentino Brusque, Strasbourg Blumenau, Iesa Passo Fundo;
só-peças: Saga Peças, MVC Peças; mesmo endereço: Via Mondo Pouso Alegre
PV. Lojas da base antiga sem correspondente identificado na nova extração
(casamento por nome/endereço; parte são renomeações do localizador, que
deixou de usar o sufixo "Showroom" e nomes de grupo): BYD 8 (Juazeiro
Showroom, Raja Showroom, Go Green, Poços Showroom, Guiauto Sete Lagoas,
Varzea Showroom, Porto Velho Showroom, Riomar), GWM 4 (Betral Macapa
Shopping, Adtsa Shopping Caruaru, Dahruj Atibaia, Germanica Shopping
Piracicaba), Leapmotor 2 (La Belle Arapiraca, Autofoz Foz do Iguaçu —
ambas reaparecem na extração como ponto de venda: LA BELLE ARAPIRACA PV
e AUTOFOZ FOZ DO IGUAÇU PV, incluídas).

## Merge e geocodificação (mesma via das linhas atuais)

- Arquivos alterados: `data/dealer_stores.csv` (só as 4 marcas; todas as
  demais linhas byte-idênticas), `data/dealer_stores_coverage.csv`
  (4 linhas: completa=sim, contagens novas, data 2026-12; fonte da GWM
  corrigida para a página do localizador), `data/dealer_network.csv`
  (BYD 252→258 pontos; GWM 130→135 entradas listadas com nota de 131
  vendas; linhas novas de Caoa Changan, 42, e Leapmotor, 108 listadas /
  84 vendas). Fontes brutas atualizadas em `dealer_stores_raw/` e o mapa
  COMPLETE de `merge_dealer_stores.py` alinhado, para um merge futuro
  não regredir a cobertura.
- Coordenadas: **320 preservadas** da base atual (casamento por nome 280,
  endereço 33, rua+número 7) e **195 geocodificadas** via Nominatim na
  mesma política do `geocode_stores.py` (95 por endereço, 100 por
  cidade/sede). **Zero linhas sem coordenada** nas 4 marcas — nenhuma
  loja fica invisível à regra da loja mais próxima.

## Suíte local (estado canônico, completa)

- 1ª corrida completa: **912 passed / 2 failed / 25 skipped** — as 2
  falhas eram pins do comportamento antigo, ambos explicados por esta
  rodada e atualizados com registro: `test_core` (BYD Sorriso/MT passou
  a ter loja na cidade; o caso negativo virou Tangará da Serra) e
  `test_golden_personas` João/BYD (a invariante "sem corte de distância"
  se mantém — agora porque há loja BYD em Manaus, não mais por falta de
  base). Pins também atualizados em `test_round37` (total 4002→4183;
  cobertura da Changan) e `test_round20` (exibição por UF da BYD agora
  deriva da base, origem "lojas" — MG segue com 27 lojas).
- Corrida final completa: **914 passed / 0 failed / 25 skipped**.
- Testes novos: `tests/test_round40.py` (6 testes: contagens, critérios
  de inclusão, geocodificação/fonte/data das linhas novas, concordância
  cobertura/rede, spot-checks e loja mais próxima respondendo para as
  4 marcas a partir de Belo Horizonte).
- Nota (lição da Rodada 37 reafirmada): rodar `test_golden_personas.py`
  isolado produz 2 falhas (Josefa e Paulo) que **não** ocorrem no estado
  canônico da suíte completa — artefato do estado parcial, já documentado
  na Rodada 37; o gate é a suíte completa.

## Gate de integridade (replay ao vivo, pré × pós-deploy)

Baseline capturado de produção ANTES do push (23 personas/probes +
16 avaliações de seminovo) e replay idêntico depois do deploy:

- **Avaliações de seminovo: 16/16 idênticas** (a base de lojas não toca
  avaliação).
- **#1, carro do plano e âncora: inalterados nas 23 personas/probes.**
- **Mudanças de nota: somente em carros das 4 marcas** (nenhum carro de
  outra marca mudou de nota, ordem relativa ou posição por outro motivo):
  - *Caoa Changan* (a marca não tinha base — o demérito passa a existir):
    CS55 e AVATR 11 caem onde a loja mais próxima é longe — Irene
    (39→33; Londrina/PR a 296 km), João (39→33; Belém/PA a 1.291 km),
    Josefa (118 km), Lucas (241 km), Valdir (831 km). Todos em posições
    profundas do ranking (74ª–208ª); nenhum #1/âncora afetado.
  - *Leapmotor* (base 66→84, loja mais próxima mais perto): Eduardo e
    Eduardo_RS veem B10/C10 **subirem** (60→63, 54→57, 52→55) — o
    demérito antigo diminui/some com a rede mais completa.
  - *BYD e GWM*: nenhuma nota mudou; mudaram os blocos de rede e os
    textos de distância (agora da base, sem "via Google"). Ex.: Valdir —
    GWM mais próxima passa de "Lucas do Rio Verde/MT, 64 km (Google)"
    para "Sinop/MT, 80 km" (mesma faixa de demérito ×0,95, nota igual) —
    ver a divergência registrada nas Fontes.
  - Os demais diffs são os próprios blocos `rede` (pontos, cidades por
    UF derivadas da base, loja mais próxima e notas de fonte) — a
    consequência direta e pretendida da rodada.
- **Nenhum diff não explicado.** Gate aprovado.

## Verificação ao vivo (produção, pós-deploy)

- `GET /api/health`: ok — 208 versões de catálogo, 59.649 anúncios,
  7.570 transações, `synthetic_share` 0, `as_of` 2026-11.
- Árvore remota pós-push: 239 arquivos, **0 `secrets.json`**.
- Lojas mais próximas respondidas pela base nova (replay ao vivo):
  - *Anderson (Rio de Janeiro/RJ)*: BYD Barra da Tijuca, 0 km · GWM
    Líder Niterói, 18 km · Caoa Changan A21 Barra, 19 km · Leapmotor
    Potenza Botafogo, 5 km.
  - *Sônia (Belo Horizonte/MG)*: BYD Carlos Luz, 0 km · GWM Bamaq Raja,
    5 km · Caoa Changan A21 Estoril, 5 km · Leapmotor Strada Belo
    Horizonte, 5 km.
  - Contagens ao vivo nos blocos de rede: BYD 258 pontos, GWM 135
    listados (131 vendas na base), Caoa Changan 42, Leapmotor 108
    listados (84 vendas na base).

## Pendentes registrados (fora do escopo desta rodada)

- Leapmotor [*] (12, para confirmação futura): Sagae Interlagos, Allma
  Barra Funda, Germanica Barra Funda, T-Line São Paulo Lapa, Dahruj
  Campinas, Sagae São Paulo Vila Prudente, Germanica São Paulo Morumbi,
  Allma São Paulo Itaim, Allma Santos, T-Line São José dos Campos,
  Germanica Sorocaba, Allma Alphaville.
- Divergência GWM/MT entre versões da extração (ver Fontes) — conferência
  pontual futura, se o Breno quiser.
- Resíduos pré-existentes (não tocados): Chevrolet sem base própria
  (fallback Places), Caoa Chery parcial (146/151), Kia e Mitsubishi
  parciais, conflito Renault (localizador × ABRARE), Volvo (snapshot
  2026-08).
