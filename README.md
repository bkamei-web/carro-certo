# Carro Certo — backend v0.2

A tool that walks someone through buying a new car in Brazil: it recommends models, values their used car from market data (not FIPE), compares credit options, estimates insurance and total cost of ownership, and ranks dealer offers. A FastAPI backend does all the calculations; the web client (`web/index.html`) only displays them.

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload          # http://localhost:8000  ·  API docs at /docs
pytest -q                              # 82 tests (offline; Banco Central, page captures, Claude and providers are mocked)
docker build -t carrocerto . && docker run -p 8000:8000 -v cc:/srv/state carrocerto   # or deploy on Railway (below)
```

On first start with an empty database, the app generates a **synthetic market** (about 42k listings and 7.5k transactions). Every row is marked `synthetic=1`, and the web app shows a warning banner whenever a valuation relies on synthetic data. Set `CARROCERTO_SYNTHETIC=0` in production.

## Deploy (Railway)
The repo deploys as-is from GitHub with the Dockerfile; `railway.json` sets the health check (`/api/health`) and restarts.

1. railway.com → sign in with GitHub → **New Project → Deploy from GitHub repo** → `carro-certo` (branch `main`).
2. Add a volume: right-click an empty area of the project canvas (or press ⌘K / Ctrl+K and type "volume"), create a volume, connect it to the `carro-certo` service and set the mount path to `/srv/state`. Services have no Volumes tab. Without it the database and keys are lost on every deploy.
3. Service → **Variables**:
   - `ANTHROPIC_API_KEY`: the agent (chat/WhatsApp) and the offer/review collectors.
   - `CARROCERTO_ADMIN_TOKEN`: a long random password of your own; enables `/api/admin/*` (imports, review queues).
   - `CARROCERTO_PUBLIC_URL`: the app's address (e.g. `https://carro-certo-production.up.railway.app`), used in the order links sent to dealers and customers.
   - E-mail notices: `BREVO_API_KEY` (or `RESEND_API_KEY`) and `EMAIL_FROM`. Railway blocks outbound SMTP below the Pro plan, so use an HTTPS API there; `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` still work elsewhere.
   - WhatsApp notices outside a 24 h conversation need approved utility templates in Meta: `WHATSAPP_TEMPLATE_DEALER` (body variables: car, hours, link) and `WHATSAPP_TEMPLATE_CUSTOMER` (dealer, car, link); `WHATSAPP_TEMPLATE_LANG` defaults to `pt_BR`.
   - `CARROCERTO_DEALER_SLA_HOURS` (optional, default 4): how long a partner dealer has to accept an order before it moves to the next one.
   - `YOUTUBE_API_KEY`: optional; review videos are then refreshed weekly inside the app.
   - `REEF_API_KEY`: the ReefAPI key for the Webmotors listings engine (create a free account at reefapi.com, copy the key from the dashboard — it is not emailed). Without it the daily collection cannot run and the valuation reports "sem dados suficientes".
   - `CARROCERTO_SYNTHETIC=0`: production never generates the synthetic market. Leave it unset (or `1`) only while there are no real listings: the used-car valuation then runs on a synthetic market and the site says so.
   - `CARROCERTO_VALUATION_MODE=median`: the valuation is the median of real regional ads (see "Trade-in valuation"). `regression` keeps the older hedonic model and is what the tests use.
   - `CARROCERTO_LISTINGS_COLLECT=daily`: how often the collection job runs (the schedule itself is the Railway Cron below).
   - `CARROCERTO_VAULT_KEY` and `CARROCERTO_HASH_SALT` are optional: if unset they are generated on first start and kept in `/srv/state/secrets.json`. Back up the volume: losing them makes stored plate hashes unreadable.
4. Click the service card → **Settings → Networking → Public Networking → Generate Domain** for a public `https://….up.railway.app` address (WhatsApp needs HTTPS), or add your own domain.

5. Open `https://<your-domain>/admin` and sign in with `CARROCERTO_ADMIN_TOKEN`: upload the Consumidor.gov.br CSV, the Latin NCAP and Inmetro PDFs and recall CSVs. Latin NCAP and Inmetro are decided by rule ("Manter só os mais recentes" re-applies the rules to everything already imported); the queues are for checking and undoing.

The first start builds a synthetic market of ~42k listings (about a minute). Chromium for the offer crawler makes the image large; the crawler runs only with `CARROCERTO_OFFER_CRAWL=weekly`.

### Daily listings collection (separate Railway Cron)
The used-car valuation reads ads collected once a day — never per click, so the wizard stays fast and the aggregator credits are not burned on every valuation. The job is a **separate Cron service**, not a thread in the web service: create a second service in the same Railway project from the same repo, set its start command to `python -m scripts.collect_listings`, add a Cron schedule (`0 3 * * *`, 03:00 Brasília) and the same `REEF_API_KEY` and `CARROCERTO_DB` volume variables. It fetches every family in `data/market_scope.json` (v1: the whole of Brazil, every model in the catalog) from Webmotors through ReefAPI and replaces the synthetic rows family by family; every run is recorded in `feed_runs` and visible on `/admin` ("Última coleta"). The admin panel also has a "Coletar anúncios agora" button, which starts the same job in the background (`POST /api/admin/listings/collect`).

## Conversational agent (no frontend)

The buyer chats in Portuguese; Claude (`claude-opus-5-5`) runs the conversation and gets every number from the backend through tools. The web client is optional.

```bash
export ANTHROPIC_API_KEY=...            # or an `ant auth login` profile
python -m app.agent                     # chat in the terminal
curl -X POST localhost:8000/api/chat -H 'content-type: application/json' \
     -d '{"session_id":"5541999990000","message":"Quero um SUV até 160 mil"}'
```

| Tool | What it does |
|---|---|
| `atualizar_dados` | Saves profile, used car (brand/model as free text, matched to the market base), credit and cost assumptions, chosen car |
| `recomendar_carros` | Ranks the full catalog for the profile (with a Chinese-brands filter) |
| `buscar_catalogo` | Searches versions by text, body type, engine type, origin, price |
| `avaliar_usado` | Market valuation by sales channel |
| `simular_pagamento_e_custos` | Cash vs. CDC vs. automaker rate, insurance, IPVA, energy, total cost of ownership |
| `comparar_custo_total` | Total cost of ownership for up to 5 versions |
| `comparar_propostas` | Ranks dealer offers by real cost |
| `ranking_avaliacoes` | Ranks versions by expert reviews (Autoesporte, Quatro Rodas, Autoentusiastas) and the brand's Reclame Aqui reputation |
| `registrar_oferta_recebida` | Saves a real offer to the market base (only with the buyer's permission) |

- **Sessions:** one per `session_id` (e.g. the WhatsApp number), stored in SQLite (`agent_sessions`): conversation history plus the buyer's data. The history is append-only and Claude's turns are stored unchanged, as the API requires for thinking blocks.
- **Model settings:** adaptive thinking, which is always on for this model; effort `medium` (`CARROCERTO_EFFORT`); automatic prompt caching; server-side refusal fallback (`fallbacks: "default"`); at most 12 tool rounds per message. A failing tool sends its error back to Claude instead of breaking the conversation.
- **Channels:** WhatsApp is built in (below). Telegram or others need only a webhook that forwards the text to `/api/chat` and sends back `reply`.

### WhatsApp (Cloud API)
`app/whatsapp.py` — `GET/POST /webhooks/whatsapp`.

1. In Meta for Developers, create an app of type Business, add the WhatsApp product and register the business number (the test number works to start).
2. In Meta Business Settings, create a System User with the `whatsapp_business_messaging` permission and generate a permanent token.
3. Set these environment variables: `WHATSAPP_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, `WHATSAPP_APP_SECRET` (App Settings → Basic), `WHATSAPP_VERIFY_TOKEN` (any random string), `ANTHROPIC_API_KEY`. Optional: `WHATSAPP_GRAPH_VERSION` (default `v25.0`).
4. Deploy behind public HTTPS. For local testing, expose port 8000 with a tunnel (e.g. `cloudflared tunnel --url http://localhost:8000`).
5. In WhatsApp → Configuration: callback URL `https://<domain>/webhooks/whatsapp`, the same verify token, then subscribe to the `messages` field.

How it behaves:
- **Security:** checks `X-Hub-Signature-256` (HMAC-SHA256 with the App Secret) on every POST and rejects requests without a valid signature.
- **Delivery:** answers 200 straight away and processes in the background, because Meta resends deliveries that are slow or fail. Each message id is processed once, since deliveries are at-least-once.
- **Order:** one conversation turn at a time per buyer, in arrival order.
- **While answering:** marks the message as read and shows the typing indicator. Converts Markdown to WhatsApp formatting and splits replies longer than 4,000 characters.
- **Message types:** text, plus buttons and list replies. Audio, images and other media get a reply asking for text.
- **Commands:** "recomeçar" restarts the conversation; "apagar meus dados" deletes the conversation and the buyer's data (LGPD).
- **Privacy:** sessions are keyed by a salted hash of the phone number, never the number itself.
- **24-hour window:** the agent only replies to messages the buyer sent, so it stays inside WhatsApp's 24-hour customer-service window. Reaching out to a buyer first (follow-ups, reminders) needs templates approved by Meta; this is not built.
- **Tests:** `tests/test_agent.py` runs the real SDK over a fake HTTP transport. It checks the request (model, fallback, caching, no forced tools) and drives a scripted two-turn conversation through every main tool.

## Plate lookup and multi-bank pre-analysis (`app/integrations/`)
**Plate lookup (`vehicle.py`).** The buyer sends the plate. The lookup returns model and year, plus auction, accident, theft, lien, debts (IPVA, licensing, fines), number of owners and open recalls.
- **Effect on the valuation:** the auction and accident adjustments, and "single owner", come from the record instead of what the buyer says. Debts come off what the buyer receives. An active theft record stops the valuation, and the buyer is told to check with the Detran.
- **Consent and storage:** explicit consent is recorded for each lookup. Reports are cached for 30 days, keyed by a salted hash of the plate.
- **Providers:** one interface for Serasa Extrato Veicular and distributors such as Assertiva, Connect or Adaptti; choose with `CARROCERTO_VEHICLE_PROVIDER`. Only `mock` is implemented. Real adapters are written from each provider's contract documentation; endpoints are not guessed.
- **Demo plates:** `CRT2C26` (clean), `LEI1L00` (auction, accident, debts), `GRV5A00` (lien and debts), `ROU8B00` (theft).

**Pre-analysis (`credit.py`).** As correspondente bancário, the proposal goes to several banks: the brand's captive bank plus retail banks. Each bank answers pre-approved, conditional (needs a larger down payment) or refused, with rate, installment and validity.
- **Effect on the simulation:** the best pre-approval becomes the CDC rate, labelled with the bank and its validity.
- **Not an approval:** the agent always says that the bank confirms after its final analysis and the documents.
- **Credere, checked on its site (25/11/2026):** Credere Vendas serves vehicle stores with a CNPJ and *their own* credentials at each bank, and talks to each bank through the store's own logins. It does not approve credit and charges only a fixed monthly fee per store (Básico R$ 340–748, Completo R$ 690–1,528). A digital channel without bank credentials cannot use it. The site does not describe the "Credere API" product (WhatsApp contact only). Its terms also let Credere offer insurance, warranties and consórcio directly to the end customer, which can compete with Carro Certo's insurance revenue. Banks integrated: Altis, AutoBanking, Bradesco, C6, Creditas, Daycoval, Fontecred, Honda, Hyundai, Itaú, Kuna, Pan, Safra, Santander, Volkswagen and Yamaha (GM, Stellantis, Toyota, Renault/Nissan, BV, Banco do Brasil and Caixa are not listed).
- **Providers:** `CARROCERTO_CREDIT_PROVIDER`. Only `mock` is implemented: it is deterministic per CPF and starts from each bank's real Banco Central average. A Credere adapter needs the contract, API credentials and Carro Certo's own access to the banks.

**Personal data (LGPD, `privacy.py`)**
- **CPF:** validated, then replaced by a masked placeholder before the message enters the conversation history. Claude never sees the number. It is held encrypted (Fernet, key in `CARROCERTO_VAULT_KEY`) only until the pre-analysis is sent, then erased. A test scans the database file to confirm the CPF is never stored.
- **Consents:** each bureau or bank query requires explicit consent, stored with purpose, text version and time (`consents` table).
- **API:** `POST /api/vehicle/lookup`, `POST /api/credit/pre-analysis`. Agent tools: `consultar_placa`, `pre_analise_credito`. The web used-car step has the plate field.

## Reviews ranking: experts and owners (`app/reviews/`)
Each catalog version gets a **reputation from 0 to 100** built from two kinds of source, kept apart because they measure different things:

| Source | What it measures | Level |
|---|---|---|
| **Autoesporte, Quatro Rodas, Autoentusiastas** (experts) | The car: road tests, comparisons, long-term tests | Version, or the whole model |
| **Reclame Aqui** (owners) | The automaker's after-sales service: warranty, recalls, dealer network | Brand |

**Experts (0-10).** Each review is put on 0-10 (a comparison place becomes a score: 1st of *n* = 10, last = 6) and weighted:
- **Recency:** half-life of 18 months; reviews older than 48 months are ignored (likely an earlier generation).
- **Match:** 1.0 when it tested this version, 0.75 when it tested the model in general. Versions match on whole words.
- **Type:** long-term test 1.2, comparison 1.1, road test 1.0, first impressions 0.6.
- **Balance between outlets:** reviews are averaged inside each publication first, and each publication's weight is capped at 1.5, so one that publishes a lot does not outvote the others.
- **Few reviews:** the result is pulled toward the average of rivals of the same type (one review's worth of weight), so a single review moves the score but does not set it.

**Owners (0-10).** The brand's most recent 6-month Reclame Aqui reputation, published or recomputed with RA's own formula: `(answered% × 2 + consumer score × 10 × 3 + solved% × 3 + would-return% × 2) / 100`. It is pulled toward the average of all brands with 50 evaluated complaints of weight. Under 10 evaluations there is no reputation (as on RA); periods ending more than 12 months ago are ignored. With `units_sold_12m` (Fenabrave) the output also shows complaints per thousand cars sold.

**Combined.** `60% experts + 40% owners`, each scaled by its confidence (expert weight ÷ 2; evaluations ÷ 200), labelled alta/média/baixa. With only one side, the reputation is that side. Owners weigh less because RA rates the company's service, not the car.

**Where it shows up:**
- **Buyer score:** a seventh priority, "Avaliações (imprensa e donos)", weighted by the buyer (default 3/5; 0 turns it off). Cars without reviews leave it out and the other priorities share its weight, so missing data never lowers a score. Level ótimo/bom/médio/fraco at 80/70/60, the same cut-offs as RA's bands.
- **Alert:** "Pós-venda da marca mal avaliado no Reclame Aqui" when the brand is Ruim or Não recomendada.
- **API:** `GET /api/reviews/ranking?body=&brand=&max_price=&origin=`, `GET /api/reviews/{car_id}`. **Agent:** `ranking_avaliacoes` (cites source and date, paraphrases verdicts, says when confidence is low). **Web:** a line on each car card and the new priority.

**Open data sources (`app/reviews/importers.py`, `youtube.py`).** All four are free and official. Some government sites refuse automated downloads from cloud networks, so a person downloads the file and uploads it (`POST /api/admin/reviews/import/{kind}` or `python -m app.reviews.importers KIND FILE`).

| Source | File | What it feeds | Review |
|---|---|---|---|
| **Consumidor.gov.br** (Senacon) — *not in the score since 03/12/2026* | Monthly open-data CSV (Indicadores → Dados Abertos), `;`, Latin-1 | Owners' side of the reputation, per brand, next to Reclame Aqui. Our 0-10 index uses RA's formula without "would return" (not asked there): `(answered% × 2 + score 0-10 × 10 × 3 + solved% × 3) / 80`. Only rows in the automakers' segment or vehicle area count, so a bank with the brand's name stays out. | Approved on import |
| **Latin NCAP** | "Todos os resultados desde 2020" PDF | Replaces the catalog's 1-5 equipment rating in the **Safety** priority: `0.4 adults + 0.2 children + 0.2 pedestrians/cyclists + 0.2 safety assist`; alert below 50% adult protection. Latin NCAP tests the least-equipped version. | Automatic: per model the most recent result stays ("desde <date/VIN>" over "até", "Novo X" over "X", crew cab over single cab) |
| **Inmetro PBEV** | Table PDF | Official city/highway km/l (gasoline or diesel column), kWh/100 km (from MJ/km) and EV range replace the catalog estimates; cards show "(Inmetro)". | Automatic: each table row is offered to every trim of its model; per catalog version only rows with the same powertrain (combustion/hybrid/plug-in/electric) and engine size (also from codes: 170/200 TSI and T200 = 1.0, T270 = 1.3, 250 TSI = 1.4) count; then a turbo row for a 'Turbo' version, the newest model year (MY27 > MY26 > none), the closest trim name. On the Jan/2026 table: 127 of 146 versions. |
| **Recalls** | Senacon "Recall - Campanhas de Chamamento" or a curated CSV (`marca;modelo;data_inicio;quantidade;defeito;risco`) | Alert "N recalls nos últimos 3 anos" per model. Not scored: a recall also shows an automaker acting on a defect. | Approved on import |

The Senatran recall dataset on dados.transportes.gov.br only has a national yearly total, so it is not used.

**YouTube.** `python -m app.reviews.youtube` (weekly; YouTube Data API v3, `YOUTUBE_API_KEY`) reads the uploads of the channels in `data/youtube_channels.json`: the publications (Autoesporte, Quatro Rodas, AutoPapo, Motor1 Brasil, Jornal do Carro, Webmotors) and the ten largest expert channels in Brazil (Opinião Sincera, Acelerados, Carro Chefe, Auto Super, Project Car Brasil, Mundo Sobre Rodas, DR Auto Mecânica...). Channels with a checked id are used as they are; a channel known only by its @ (`resolve: true`) is looked up with `channels.list forHandle` and used only if its title contains the expected name back 4 years. It uses `playlistItems.list` at 1 quota unit per 50 videos (a few hundred of the 10,000 daily units), not `search.list`, which is capped at 100 calls a day. Review-like titles are matched to catalog models: a comparison counts for every model in it, and a model only cited as a reference ("melhor que o Corolla", "preço de T-Cross", "rival da Hilux") does not. The first real run (03/12/2026) found 151 links covering 62 of the 89 catalog models. YouTube's API policies forbid mixing API data into outside scores and require refreshing or deleting stored data within 30 days, so videos are **links only** (title, channel, date, YouTube's view count), never part of the reputation, and rows older than 30 days are hidden and purged. A person who watches a review can still record the reviewer's own stated verdict as an expert review with source `youtube`.

**Getting the data (no scraping).** Reclame Aqui's terms forbid automated collection and the publications' reviews are copyrighted, so:
- **Curated feed (preferred):** `POST /api/admin/reviews/ingest/{consumer|expert}` with the formats in `data/feed_templates/consumer_reputation.csv` and `expert_reviews.csv`. Clean rows are approved; rows whose numbers do not add up (published RA score ≠ formula, link off the source's domain) wait for review. Store numbers, date, link and a short verdict in your own words, never the article text. For scale, ask Reclame Aqui about its company data products and the publishers about licensing.
- **Assisted collection:** `python -m app.reviews.collect consumer|expert [--brand BYD]` or `POST /api/admin/reviews/collect`. Claude searches only the sources' domains, keeps the numbers, date and link and paraphrases the verdict. **Every result waits for a person:** `GET /api/admin/reviews`, `POST /api/admin/reviews/{consumer|expert}/{id}/review`.
- **Status:** no review data ships with the app. Until rows are loaded, the ranking is empty and recommendation scores are unchanged. The template rows are examples (`synthetic=1`).

## Official spec sheets (`app/specs/`)
Each catalog version can carry its automaker's **ficha técnica**: dimensions, trunk or pickup bed, curb weight, tank, seats, power, torque, 0-100 km/h, battery, screen and digital cluster size, wireless/wired phone mirroring, wireless charger, connectivity, rear/360 cameras, airbags and driver assists (AEB, adaptive cruise, lane keeping, blind spot).

- **Finding and reading:** `python -m app.specs.collect [--brand X]` or the admin button searches the brand's own site (`data/spec_sources.json` plus the offer crawler's domains; without a curated domain the brand name must be in the host) for the newest sheet; when it is not there, a second web-wide pass looks for the automaker's own sheet hosted elsewhere (press site, dealer, file server). Documents compiled by third parties are refused, and classifieds and spec aggregators (`NOT_SOURCES` in `app/specs/extract.py`: Webmotors, Carros na Web, iCarros, OLX...) are never used. Prefers the PDF, honours robots.txt and stops at the first refusal. Claude reads the text and page images (per-trim ticks are often drawn) into a fixed schema. Sites that refuse automated downloads are listed first on `/admin` with "envie o PDF"; the upload uses the same reader.
- **Checking, no manual queue:** a number is kept only if it appears, as written, in the document text (with unit conversion: m→mm, kgfm→N·m, kW→cv) and is plausible; an equipment item only if its label appears in the text. Everything else is dropped. Body values (dimensions, trunk/bed, seats, tank) also go to the model's other trims, ranked below a value read for that exact trim; pickups' bed goes to `cargo_l`.
- **In the score:** official power, trunk/bed and seats replace the catalog estimates. **Tecnologia** is computed from screen (30%), digital cluster (20%), mirroring (20%), wireless charger, connectivity and 360 camera (10% each), replacing the 1-5 estimate. **Segurança** without a Latin NCAP result comes from airbags (45%), AEB (25%), lane keeping, blind spot and adaptive cruise (10% each). **Espaço** adds the wheelbase (25%), **Desempenho** the weight-to-power ratio (50%). Details say "ficha oficial" or "estimativa".
- **Where it shows:** `GET /api/specs/{car_id}`, a "Ficha oficial" line on the buyer cards, agent tool `ficha_tecnica` (up to 3 versions side by side), coverage table on `/admin`.
- **Consumidor.gov.br** is no longer part of the owners' score (loosely structured, not current enough); its importer remains (`CONSUMER_SOURCES_IN_SCORE` in `app/reviews/ranking.py`).
- **Licensed alternative:** JATO Dynamics sells complete, structured spec data with an API; the schema here maps onto it if a contract is signed.

## Trade-in valuation: based on the market, not on FIPE

FIPE is a monthly national average of asking prices. Throughout 2026 it has run ahead of closed deals: transaction indices and dealer appraisal data show popular models, Onix, Hilux and Civic among them, trading 10–15% below it. The valuation therefore never uses FIPE as an input — but the buyer sees the FIPE figure on screen as a reference they know (`fipe_reference`, fetched from the free FipeAPI mirror and hidden when it is unavailable), so they can compare it with the market range. If a buyer brings up FIPE, the agent explains why the valuation is based on the ads instead.

In production (`CARROCERTO_VALUATION_MODE=median`, the default) the valuation is the **median of real regional Webmotors ads** (`app/valuation/median.py`):

| Step | What it does | Data |
|---|---|---|
| 1. Comparable ads | Takes the last 120 days of real ads (`synthetic=0`) for the same model family and year, in the buyer's macro-region first, widened to the whole country when the region has fewer than 5 ads. Ads of the same version level (entry / intermediate / top, from the trim text) are preferred; when there are too few, the range mixes versions and says so. | `listings` |
| 2. Km adjustment | Each ad is adjusted to the buyer's km (−2.5% per 10,000 km above the ad's km, the same rate the resale curve uses). | `listings` |
| 3. Median and range | The median of the adjusted prices, after dropping outliers outside 70–130% of it. The result is shown as a P25–P75 range, not a single "true" price. **With fewer than 5 ads after cleaning there is no valuation at all** (HTTP 422) — the app never invents a number and never falls back to FIPE. | `listings` |
| 4. Sales channels | Private sale is the median itself. Dealer trade-in is the median × 0.82 and instant purchase × 0.79 — fixed reference values, labelled as estimates, because there is no closed-transaction feed in v1. | `transactions` (none yet) |
| 5. What listings can't show | Condition and accident or auction history are reference adjustments for now, and the response flags them as such (`priors_used`). They should be replaced with inspection data. | — |

The older hedonic model (`app/valuation/engine.py`, `value_used_regression()`) is kept for the tests and for when closed-transaction data exists: weighted ridge regression of `log(price / reference new price)` on age, age², km, region, seller type and recency, with per-channel ratios learned from transactions and a pooled-body fallback below 40 listings. `engine.value_used()` dispatches between the two by `VALUATION_MODE`; both return the same response shape.

The response includes the value for each channel with a range, the net amount after any outstanding loan, the recommended channel, the typical days to sell, the number of comparable ads, the confidence level and the share of synthetic data used. In median mode there is no monthly trend estimate (the field is `null` and the screen shows "—").

**Data the buyers themselves provide:** `POST /api/deals/report` stores the trade-in offers buyers type in the app as transactions. These feed the closing ratios directly, so the more people use the app, the better the dealer trade-in estimates get. The web client asks for this in step 3.

### Data sources for production (to be licensed; do not scrape)
- **Asking prices:** Webmotors through ReefAPI (`app/valuation/webmotors.py`, key in `REEF_API_KEY`), collected daily by `scripts/collect_listings.py` (see "Daily listings collection" above). Partner APIs from classifieds sites and stock feeds from dealer management systems can be added the same way. OLX is phase 2 (`app/valuation/olx.py` is a stub that fails loudly until a feed exists).
- **Closed prices:** transaction indices built from registered financing contracts (B3 vehicle liens) and dealer appraisal platforms; auction results for the instant-buyer and wholesale channels.
- **Matching listings to models:** `FamilyResolver` uses alias lists (longest alias wins, so "Onix Plus" is matched before "Onix"). Version level comes from the trim text (`classify_version`: entry / intermediate / top). The `fipe_code` column in `data/used_families.csv` is a join key for a future FIPE code ↔ version map; the FIPE code is used here only as an identifier, not as a price.

Feed formats: `data/feed_templates/*.csv`. Load with `python -m scripts.ingest listings file.csv`, or `POST /api/admin/ingest/{listings|transactions}` with the `x-admin-token` header. Then run `python -m scripts.ingest purge-synthetic`.

## How the score works (as the buyer sees it)
Each version gets a 0–100 score with a band: **85+ combina muito com você**, **70–84 combina bem**, **50–69 combina em parte**, **<50 pouco indicado para você**.
- **Priority score:** how the car does on the six things the buyer weighted (running cost, safety, space, tech, performance, resale), each shown as ótimo/bom/médio/fraco with a concrete detail. Running cost, space, performance and resale are compared with rivals of the same type (SUV compacto vs. SUV compacto, picape média vs. picape média; minivans grouped with large SUVs): the level is the car's position among them (top quarter = ótimo … bottom quarter = fraco), and the detail shows the typical rival's figure, e.g. "~R$ 667/mês em combustível e revisões (típico dos SUVs compactos: R$ 681)". Safety and tech are absolute 1–5 ratings. The 0–100 score itself still compares across the whole catalog, so a car that is cheap to run for a pickup still scores lower on running cost than a hatch for an economy-minded buyer.
- **Adjustments:** each conflict with a stated need removes points, shown with its reason (over budget, too few seats, manual gearbox, body type not chosen, not electrified/flex/diesel, EV without home charging, unsuitable for dirt roads). Small bonuses are added for a pickup in rural use and for an electrified car in city use. The priority score plus the adjustments always equals the final score.
- **Alerts that don't change the score:** new brand in Brazil, faster depreciation, higher insurance, EV with high mileage.
- **Where to find it:** `recommend()` returns `fit_label` and `explain`; the agent has the `explicar_nota` tool, and the web cards have "Por que essa nota?".

## New-car catalog
`data/catalog_new.csv` has 146 versions from 23 brands, including the Chinese brands: BYD, GWM, Caoa Chery, Omoda, Jaecoo, Geely, Leapmotor, GAC, Zeekr and JAC, plus GM's China-built EVs. `price_source` marks each price as `press_2026` (a published price found in the press) or `estimate` (my estimate, to be confirmed). Next step: a daily price feed from the automakers. Prices for Chinese brands change often, with frequent promotional batches.

The annual depreciation assumed for each brand (`dep_rate`) drives the cost-of-ownership calculation and the "Resale" score. Chinese newcomers are set to 0.19–0.22 a year, against 0.08–0.10 for Toyota/Honda. These should be recalibrated with the valuation engine once real data is flowing.

## API
| Method | Route | Purpose |
|---|---|---|
| GET | `/api/health` | Data volumes and synthetic share |
| GET | `/api/catalog?body=&fuel=&brand=&origin=cn&max_price=&q=` | New-car catalog |
| GET | `/api/used/families` | Used-car models (brand → model → years) |
| POST | `/api/used/valuation` | Market valuation of a used car |
| GET | `/api/used/market/{family_id}` | Prices by year, trend, days to sell |
| POST | `/api/deals/report` | Buyer-reported offer or sale |
| POST | `/api/simulate` | Full scenario: recommendation, used car, credit, costs, total cost of ownership, offers |
| GET | `/api/reviews/ranking` | Versions ranked by expert and owner reviews |
| GET | `/api/reviews/{car_id}` | Every review behind one version's reputation |
| POST | `/api/admin/ingest/{kind}` | Feed upload (token required) |
| POST | `/api/admin/listings/collect` | Start the daily listings collection in the background (token required) |

## Live financing conditions (`app/rates.py`)
- **Banco Central:** three public sources with no API key, cached in SQLite for 24 h. If the Banco Central is down, the last good data is used, then the fallback values in `config.py`.
  - The weekly average rate of each bank for vehicle loans to individuals (Olinda OData API, "Aquisição de veículos - Prefixado").
  - The monthly market average (SGS 20749).
  - The Selic rate (SGS 432); dates in the future are ignored.
- **Banks shown:** truck, farm-machinery and motorcycle banks are dropped, as are 0% entries. Banks are labelled as automaker bank (GM, Hyundai, RCI, Stellantis, VW, Toyota, Honda…), retail or other lender. BYD, GWM and the other Chinese brands have no captive bank in the data; they lend through partner banks.
- **Automaker campaigns:** collected weekly from the official sites (next section). `data/promotions.csv` holds manual entries, which also expire on their end date.
- **How the simulation uses them:** any rate the buyer leaves empty is filled with live data.
  - **CDC rate:** the median of the example rates that retail banks publish for *new* cars (at least 3 banks, seen in the last 21 days), which removes the used-car mix in the Banco Central average. Until there is enough bank data, the Banco Central market average, labelled as including used cars and so tending to overstate a new car's rate.
  - **CDI:** Selic − 0.10.
  - **Automaker option:** the active campaign. With no campaign, the brand bank's average rate on the negotiated price. When a campaign exists, the brand's bank is offered next to it, because the campaign often requires a down payment the buyer doesn't have.
  - **Rates the buyer types in** (from a real offer) always take precedence.
  - **Cost of ownership comparisons:** each car is financed on its own brand's conditions.
- **Where the buyer sees them:** `GET /api/rates?brand=`, the agent tool `taxas_financiamento`, and the "Taxas de hoje" panel in the web payment step. `POST /api/admin/rates/refresh` forces a refresh.
- **Caveat shown to buyers:** these are weekly averages across every contract a bank signed (new and used cars, all customer profiles). A buyer's own rate depends on credit score, down payment and term.

## Weekly crawl of automaker and bank offers (`app/offers/`)
**Why:** the official pages are the most accurate source for campaigns. They are often only in banner images, with validity and conditions in collapsed fine print. News coverage is incomplete: the article we had used gave Nissan's taxa zero as brand-wide, but the official site shows it applies to the Kait, while the Kicks has a R$ 28,000 bonus instead.

**Capture (`capture.py`, Playwright):**
- **Pages:** the start URLs in `data/offer_sources.json`, plus offer-looking links found on the same site (up to 4 pages per source).
- **On each page:** checks robots.txt, rejects cookies, closes pop-ups, expands "aviso legal / condições / regulamento", then takes up to 6 screenshots from top to bottom plus the visible text and the fine print.
- **Blocked sites:** a 403/429 or challenge page is recorded as blocked and never bypassed. Chevrolet, Fiat, Toyota, Caoa Chery and VW Ofertas blocked automated access from this environment on 21/11/2026; it may differ from a production server.

**Extraction (`extract.py`, Claude `claude-opus-5-5`, effort high):**
- **Input and output:** the screenshots and text go to Claude, which returns a fixed JSON structure. Offers include rate, down payment, term, list/offer price, used-car bonus, audience, validity, conditions, a verbatim evidence quote, and whether that evidence was in the text or only in an image. Bank pages give the "a partir de" rate, the example rate and CET, for new cars, used cars or both.
- **Safety:** page content is treated as data; the extraction call has no tools.
- **Blocked or unverified sites:** a separate call uses web search restricted to the official domain plus auto-news sites, then the same structured extraction.

**Validation and status (`store.py`):**
- **Rejected:** wrong brand, expired, implausible numbers, or a rate/price without a value.
- **Auto-approved:** the number is found again in the page's own text, the validity date and down payment are present, and Claude reported high confidence.
- **Needs review:** everything else, including image-only readings and every result from web search.
- **Ended:** offers no longer on the official page in a later crawl.
- **Shown to buyers:** only auto-approved and approved offers.

**Running it:**
- **Weekly:** `python -m scripts.crawl_offers` from cron (`15 6 * * 1`), or `CARROCERTO_OFFER_CRAWL=weekly` for the in-app scheduler (Mondays from 06:00 Brasília).
- **Admin endpoints:** `GET /api/admin/offers?status=needs_review` (queue and recent runs), `POST /api/admin/offers/{offer|bank_rate}/{id}/review`, `POST /api/admin/offers/crawl?sources=byd,nissan`.
- **Public:** `GET /api/offers?brand=` and the agent tool `ofertas_vigentes`.
- **Requirements:** `ANTHROPIC_API_KEY` and Chromium.

## Reference assumptions (`app/config.py`, Nov/2026)
Fallbacks when the Banco Central is unavailable: CDC rate 1.96% a.m., CDI 13.65% a.a. (15% income tax deducted); contract fees R$1,200; IOF 0.38% + 0.0082% per day; IPVA by state; fuel at R$6.25 gasoline, R$4.19 ethanol, R$6.05 diesel, R$0.95/kWh at home and R$2.00/kWh public. Insurance is an estimate based on ~3.1% of the car's value adjusted for driver profile, state, model and electrification. It should be replaced with quotes from an insurance partner.

## Roadmap
1. Licensed listing and transaction feeds; remove the synthetic data.
2. Valuation at version level (trim tiers) and inspection data for condition.
3. Automaker price feed and promotions; daily catalog updates.
4. Real credit and insurance quotes (Open Finance / partners).
5. Postgres, jobs to refit the model on each data load, monitoring of valuation error against reported closed deals.

## Orders at the national price

Customers close the order in the last step at the automaker's national price (official offer when live, else list price), with no haggling.
The order goes to the nearest partner dealer of the brand (same city, then same state; out-of-area sales share margin under Lei 6.729, art. 5º).
The dealer opens `/concessionaria/<token>` and accepts the price and the trade-in value (subject to inspection) or refuses; with no answer before
the deadline the order moves on. Customers follow everything at `/pedido/<id>`. Register partner dealers in `/admin` → "Pedidos e concessionárias parceiras".
Dealer notifications go out by WhatsApp when it is configured; messages outside a 24 h conversation need an approved Meta template.
