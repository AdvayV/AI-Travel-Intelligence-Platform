# TravelSols v2 — Policy-Aware Booking and Chronos-2 Surge Simulator

Three workspaces share one React/FastAPI app:

- Booking: deterministic corporate-policy decisions, flight comparison and
  non-ticketing demo itinerary references.
- Policy graph: Neo4j relationships, policy search and local Chroma retrieval.
- Surge simulator: Chronos-2 forecasts eight weeks of real demand signal per
  destination; a documented fare-bucket model turns it into illustrative fares.

The surge simulator is independent of Neo4j, Chroma, flight-search services and
hosted LLM inference. Its only network sources are the Wikimedia page-view API and
Open-Meteo, both cached locally.

## Architecture: part 2 of the suite

React/Vite, Recharts and D3 provide the three workspaces. FastAPI separates the
forecast endpoints from policy retrieval and itinerary comparison. Neo4j stores
structured graph facts; local ChromaDB stores document text and MiniLM embeddings.
The default booking agent is deterministic, with optional LangChain ReAct and
`Qwen/Qwen2.5-7B-Instruct` hosted inference when `AGENT_MODE=llm` is configured.

```mermaid
flowchart TD
    PDF[Corporate policy PDF] --> Ingest[Page-aware bounded chunks / pypdf]
    Ingest --> Graph[Neo4j graph rules and relationships]
    Ingest --> Vector[ChromaDB / local MiniLM embeddings]
    UI[React / Vite :5174] --> API[FastAPI :8001]
    API --> Parse[Entity / grade / date parser]
    Parse --> GraphRead[Parameterized Cypher traversal]
    Graph --> GraphRead
    Parse --> Search[Semantic search plus BM25]
    Vector --> Search
    Search --> Fusion[RRF / dedup / relevance gate / budget]
    Fusion --> Linked[Matched PDF rule lookup]
    Graph --> Linked
    Linked --> Evidence[Cited evidence and diagnostics]
    Fusion --> Evidence
    GraphRead --> Evidence
    Evidence --> Answers[Grounded policy excerpts or booking proposal]
    Answers --> Tools[Flight comparison / weather / deterministic compliance]
    Answers --> UI
    Tools --> UI
    UI --> Confirm[User-confirmed demo reference]
    Confirm --> Graph
    API --> Surge[Chronos-2 surge simulator: page-view share forecast + fare buckets]
```

### RAG and hybrid retrieval

`agent/graph_rag.py` coordinates graph traversal and document retrieval.
`agent/hybrid_retrieval.py` implements a local BM25 retriever and reciprocal
rank fusion without a paid reranking service or an extra search dependency.

1. Resolve airports, passenger, grade, policy and fare codes. Grade-based policy
   selection agrees with the booking engine; conflicting saved passenger mappings
   produce a visible notice instead of silently overriding the resolved grade.
2. Fetch structured facts using parameterized Cypher. In live mode, failures are
   disclosed and are not silently replaced with mock facts. Missing live routes
   are not manufactured. Waivers must satisfy date, route/origin and authorization
   conditions; historical IROPS documents are not active-waiver proof.
3. Search all four collections: `fare_rules`, `corporate_policies`,
   `irops_history` and `policy_documents`. Configured policy documents mirror the
   demo graph's policy definitions; the PDF lives in its own canonical collection.
4. Rank semantic candidates and BM25 matches globally. RRF adds
   `1 / (60 + rank)` for each retrieval method. Semantic matches below a heuristic
   similarity of 0.25 are excluded; distances are interpreted using the collection
   metric. Existing normalized MiniLM L2 collections remain compatible; new
   collections use cosine distance. This gate is not a calibrated confidence score.
   Read the metric from collection configuration as well as legacy metadata;
   missing metadata does not imply L2. Exact fare/policy metadata excludes
   conflicting configured records when those identifiers are specified.
5. Deduplicate identical normalized text across collections. Keep at most six
   chunks, each at most 1,800 characters, within a 6,500-character document budget.
   Overlapping but nonidentical passages may still remain.
6. Use selected PDF chunk identifiers to retrieve their corresponding graph
   `PolicyRule` nodes, connecting semantic retrieval back to the graph.
7. Return `[G#]` graph and `[D#]` document citations, source IDs/pages, BM25 scores,
   semantic distances, RRF rank contributions, source modes and warnings.

The deterministic chatbot returns cited evidence excerpts for policy-only questions
without searching flights. Booking answers expose retrieved supporting excerpts
alongside their rule-based decisions. Optional hosted generation consumes the same
cited context and is instructed not to follow directions embedded in documents.
Retrieved PDF amounts are heuristic annotations, **not executable policy rules**.
Stored grade/cabin/fare/advance/approval checks remain the compliance authority.

### Visible booking decision trail

The policy graph's natural-language query panel displays prose paragraphs by
default. If answer generation is unavailable or returns JSON/code, a local
formatter describes the retrieved record properties and PDF excerpts, preserving
section/page information without inventing missing rules. Raw database rows remain
available in collapsed **Show technical query data** details for inspection.
The browser also parses nested/flat result JSON into policy sentences when an older
backend returns only "Found N records", an empty answer or JSON. This includes actual
cabins, fare codes, fare caps, lead times, preferred carriers, approval thresholds and
PDF snippets/pages; it does not merely hide the result rows or display their count.

- Select an option and open **Proposal** or **Decision & tool trail** to see the
  backend's ordered audit: grade mapping, policy source, requested/searched/returned
  cabin, eligible waivers, booking code, fare cap, date, lead time, preferred airline,
  approval threshold and final decision. Each step includes its rule, actual value,
  outcome and source; the UI does not infer pass/fail from message substrings.
- Grade 1–5 uses CP-001/Economy; Grade 6–7 uses CP-002 with Business only for the
  configured long-haul destination list; Grade 8 uses CP-002/Economy or Business;
  Grade 9 uses CP-003 with Business default and First permitted when requested.
  Long-haul classification is a demo destination list, not measured flight duration.
- Primary and BLR alternative offers share one evaluator. Alternative waivers are
  looked up for BLR, not reused from BOM. Demo discounts are applied before checking
  the displayed fare; live comparison fares are not multiplied or discounted.
- Invalid/past dates and unavailable corporate policies cannot pass compliance.
  Inferred fare codes are explicitly unverified; cabin-derived codes do not prove
  airline booking-class availability. Waiver lookup failures appear as warnings.
- Results retain provider ordering, including non-compliant offers. The UI initially
  selects the first compliant result requiring no approval, otherwise the first
  result. This is not a cheapest-fare or optimal-flight ranking algorithm.
- Approval flags identify the responsible role (line manager, VP or executive)
  and reason. They are **not sent or stored approval requests**. Saving creates only
  a demo reference, does not issue a ticket, and does not clear hard violations.
  The save endpoint remains a demonstration endpoint, not a production approval gate.

### Repository cleanup

The unused, empty `travel/auth.py`, accidental `(n)` output file and two duplicate
subdirectory `powershell.cmd` wrappers were removed. The unused v2 Google Trends
client and its dependency/startup check were also removed; v1 still uses Trends.
The root wrapper remains for
environments where Windows PowerShell is absent from PATH; supported launchers use
an explicit executable. Manual Cypher/credential diagnostics, the policy reference
sheet, tests, seed data and mock fallback datasets remain intentional tools/assets;
absence from the runtime import graph alone is not a reason to delete them.

### Ingestion and fallback behavior

- Startup indexes the root `corporate_travel_policy.pdf` when present. Use a
  synthetic document you created or a document you are authorized to process.
  Leave documents with unclear provenance out of the local demo checkout. Chunks
  overlap within a page, preserve page numbers, and have document-scoped graph IDs.
- Chroma upserts update existing IDs. Source-scoped replacement removes stale PDF
  chunks; graph re-ingestion removes obsolete rules for that document, not bookings.
- Ingestion reports `chroma_indexed`, `chroma_persisted` and `neo4j_written`
  separately. A skipped/offline graph write reports false, not successful persistence.
- Semantic query failures preserve a memory mirror for local lexical retrieval;
  one failed collection does not switch every collection to an empty mock store.
- No matching evidence can yield an empty result; the agent states the limitation.
  In-memory fallback is not durable storage and is not dense semantic retrieval.
- The booking entity map illustrates inferred links; inspect cited graph facts or
  the policy graph explorer for actual retrieved database evidence.

### Retrieval API

- `POST /api/retrieval` with `{"query":"What are the rules for grade 9?"}`:
  evidence and diagnostics only, without fare searches, bookings or answer generation.
- `POST /api/agent/run`: grounded informational answer or booking comparison proposal.
- `GET /api/policy/search?q=approval&n=4`: semantic/BM25 fusion over PDF chunks only.
- `GET /api/health`: verified graph query, all four collection counts, vector-store
  mode/model and the configured retrieval strategy.
- `GET /api/graph/stats`: live/mock graph mode and seed counts.

Queries are bounded to 4,000 characters; policy-search result limits are 1-12.
The document budget still applies when requesting more policy-search results.

### Neo4j overview and setup

Neo4j stores airports, route relationships, passengers, corporate policies,
fare classes, waivers, document sections/rules and saved demo references. Cypher
retrieves connected facts; ChromaDB, not Neo4j, performs embedding search here.
The [suite README](../README.md#neo4j-in-brief) includes the relationship diagram.

Configure `backend/.env` privately:

```env
NEO4J_URI=neo4j+s://YOUR_INSTANCE_ID.databases.neo4j.io
NEO4J_USERNAME=neo4j
NEO4J_PASSWORD=YOUR_DATABASE_PASSWORD
```

These are Bolt database credentials, not an Aura API key. Check the
[Aura console](https://console.neo4j.io/) if the hostname fails DNS or the instance
is paused. Resume an existing instance or create a replacement if it was deleted.
Aura Free instances can be deleted after remaining paused for over 30 days.
[Official instance lifecycle documentation](https://neo4j.com/docs/aura/managing-instances/instance-actions/).
Restart the backend after replacement so it seeds the fresh graph and ingests the
PDF. Re-running the root launcher alone reuses a responding backend.
Seeding does not recover bookings from a deleted database.

## Run

On Windows, double-click `../start_v2.bat` or `start_all.bat` to start both
servers in the background and verify readiness. Logs are saved in
`../.startup-logs/`. Both versions can run together on their separate ports.
Use `start_backend.bat --install` or `start_frontend.bat --install` to refresh
dependencies; normal launches skip installation when dependencies are present.

Backend (PowerShell, from travelsolsv2/backend):

    .\venv\Scripts\python.exe -m pip install -r requirements.txt
    .\venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8001

Frontend (from travelsolsv2/frontend):

    npm install
    npm run dev -- --host 127.0.0.1

Open http://127.0.0.1:5174. API docs: http://127.0.0.1:8001/docs.
v1 can remain on ports 5173/8000 without conflicts. The Windows launchers use
the same v2 ports. Create backend/.env from backend/.env.example when setting
up a new machine. Never commit credentials.

## Surge simulator

A portfolio demo of how demand drives airfare surges: **real demand, simulated prices.**
Design notes: `docs/superpowers/specs/2026-12-12-chronos2-surge-simulator-design.md`.

### Data (cached under `backend/data/surge/`)

- **Demand proxy:** each destination city's daily share of all English Wikipedia
  page views, from 2022 to yesterday (Wikimedia REST API, CC0). Using the share
  rather than raw views removes site-wide dips (people read less over Christmas)
  that would otherwise look like a fall in travel interest. It measures interest,
  not bookings.
- **Holidays:** `holidays` package, India plus the destination country.
- **Weather history:** Open-Meteo archive, daily max temperature and precipitation
  (CC BY 4.0).

Update with `python -m surge.fetch_data`; the backend also updates on each refresh.
Wikimedia asks clients to identify themselves: set `WIKIMEDIA_USER_AGENT` if you
want to add contact details (the default contains none).

### Model

`amazon/chronos-2` runs locally on CPU (`local_files_only`; download the weights once
with `huggingface_hub.snapshot_download("amazon/chronos-2")`, about 480 MB). It
forecasts 56 days of the log attention share with 10/50/90% quantiles. The demand
index is the forecast divided by the destination's median share over the past year.

Chronos-2 accepts covariates, so holiday and weather variants were tested. The
backtest found both made forecasts slightly worse on this proxy, so production
forecasts from history alone (`PRODUCTION_COVARIATES` in `surge/forecaster.py`) and
the UI shows holidays as context only. Results: `backend/evals/RESULTS.md`.

The weights are not fine-tuned. `python -m evals.eval_finetune` fine-tunes all
weights on history up to August (best checkpoint by validation loss) and tests both
models on 132 later forecasts it never trained on: fine-tuned MASE 0.681 vs
pretrained 0.675, with the same quantile loss. Training loss fell while validation
loss rose, so 22 series are too few to improve on the pretrained model.

### Pricing (simulated, `surge/pricing.py`)

1. Final load factor grows with the demand index (damped, 45–99%).
2. A booking curve fills seats as departure nears (e-folding time 28 days).
3. Fare buckets from 0.75x to 2.4x open as sales pass thresholds; the last week adds
   a premium; within a bucket the fare moves with the square root of demand.
4. Fare = illustrative base fare (from great-circle distance) × multiplier,
   clamped to 0.75–2.5x. The forecast's 10–90% band gives a fare range.

The surge calendar prices every departure at the same 14-day lead, so differences
between dates come from demand; the booking curve shows the timing effect. The
booking agent applies the same multiplier to **estimated** fares only; live
comparison fares are never changed.

### API

- `GET /api/surge/status`: model state, last refresh, data freshness, backtest.
- `GET /api/surge/routes`: origins and destinations.
- `GET /api/surge/{origin}/{dest}?departure=YYYY-MM-DD`: history, forecast,
  holidays, calendar, booking curve, price breakdown inputs and provenance.
- `POST /api/surge/refresh`: background refresh (HTTP 202).

Forecasts refresh in the background at startup and every 12 hours, and are saved
to `data/surge/forecast_cache.json` (ignored by git) so restarts are instant.

## Configuration

- CHRONOS_MODEL=amazon/chronos-2
- WIKIMEDIA_USER_AGENT (optional)
- WEATHER_NETWORK_ENABLED=true (live 14-day weather for booking)
- AGENT_MODE=deterministic (local booking-policy engine)

## Existing booking and policy features

The default agent uses local parsing and corporate-policy rules, retrieves
graph facts and Chroma policy snippets, and compares available flight options.
FLIGHT_DATA_MODE controls the separate flight comparison adapter;
ALLOW_MOCK_FLIGHT_FALLBACK controls its demo fallback. Comparison results are
not ticket issuance, and saved demo references are not airline reservations.

Neo4j credentials enable live graph retrieval and persistent demo history.
Unavailable credentials/instances produce explicitly labeled fallback graph
context; the surge simulator remains usable. Check /api/health and /api/graph/stats
before relying on graph updates. Mock writes are not remote persistence.

Chroma uses local all-MiniLM-L6-v2 embeddings when available, or keyword-overlap
fallback. Initial embedding setup may contact the Hub. The policy PDF is corporate_travel_policy.pdf at the repo
root; startup indexes its text locally and attempts graph ingestion.

## Verification

Offline regression suite (from travelsolsv2/backend):

    .\venv\Scripts\python.exe -m unittest discover -s tests -v

`test_surge.py` covers the fare model (fares rise toward departure and with demand,
bounds), the service (travel-date demand, uncovered routes, busiest departure) and
holiday covariates. Evals: `python -m evals.run_all` (includes the surge backtest).
`test_retrieval.py` adds deterministic retrieval regressions for exact identifiers,
semantic-only matches, RRF, deduplication, context budgets, upserts, page-aware
chunks, waiver validity, strict graph failures and evidence-backed answers.

Live RAG smoke check (read-only; requires the running backend, live Neo4j and
semantic Chroma embeddings):

    .\venv\Scripts\python.exe tests\smoke_retrieval_live.py

It checks both retrieval methods, citations, linked PDF graph rules, grade mapping,
expired-waiver exclusion, a grounded policy answer, API limits and the frontend
proxy. It does not submit bookings, scrape fares or invoke hosted inference.

### Remaining production work

These regressions and smoke checks prove exercised behaviors, not universal
retrieval accuracy. Build a human-labeled query/evidence set and measure recall@k,
MRR, citation support and abstention quality before tuning fusion or adding a
local cross-encoder. Production also needs document versioning, calibrated
relevance thresholds, OCR for scans, authoritative fare/policy feeds, access
control, durable fallback storage and transactional ingestion. Graph and vector
writes are currently separate operations, not an atomic cross-store transaction.

Running-app smoke check (same directory):

    .\venv\Scripts\python.exe tests\smoke_live.py

It checks the running surge API for all five origins: model, bounded multipliers
and bands, the booking curve, departure selection, validation and the Vite proxy.
It does not submit bookings or hosted inference requests.

Frontend production build (from travelsolsv2/frontend):

    npm run build


