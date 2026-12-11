# Design tradeoffs: plain language and technical

Each decision: what I chose, what I gave up, and how I'd explain it to a non-engineer and
to an engineer. Evidence points to [`RESULTS.md`](../travelsolsv2/backend/evals/RESULTS.md)
where a number backs it.

---

### 1. Rules decide, the LLM only explains

- **Plain:** A booking decision has to come out the same every time and point to the rule
  behind it. A language model can't promise that, so code makes the call and the model, if
  used, explains it.
- **Technical:** `evaluate_policy_checks` is a pure function over the policy record, the
  grade decision, the offer, the date and eligible waivers. It returns an ordered trail of
  `{rule, observed, status, source}`. The LangChain/Qwen ReAct path is optional
  (`AGENT_MODE=llm`) and receives the same cited context.
- **Gave up:** flexibility for rules nobody wrote down, and some of the "AI" wow factor.
- **Evidence:** engine 44/46 vs naive 22/46 correct decisions; 1 vs 16 unsafe passes.

### 2. Hybrid retrieval (dense + BM25) instead of vector-only

- **Plain:** Meaning-based search finds "dangerous country" when the policy says "High
  Risk". Keyword search finds "Uber Black" or "CP-002" exactly. Using both means neither
  kind of question falls through.
- **Technical:** MiniLM (all-MiniLM-L6-v2) cosine search per collection, plus local BM25
  over the same corpus, fused with reciprocal rank fusion `Σ 1/(60 + rank)`. A 0.25
  similarity gate drops weak semantic matches.
- **Gave up:** a little overall accuracy on paraphrased questions; one more ranking stage.
- **Evidence:** Hit@3: hybrid 92%, dense 94%, BM25 81%. On exact-term questions hybrid is
  100% vs dense 91%. Hybrid is about robustness, not the top score. A reranker is the next
  experiment.

### 3. Neo4j for policy relationships instead of plain tables

- **Plain:** "Grade 7 → policy CP-002 → allowed fare classes" and "this route → these
  waivers" are chains of connections. A graph database stores and follows those
  connections directly.
- **Technical:** nodes for Airport, Airline, CorporatePolicy, FareClass, Waiver,
  PolicyDocument/Section/Rule, Booking; uniqueness constraints on IDs; parameterised Cypher
  only. Retrieved PDF chunks link back to `PolicyRule` nodes by chunk ID.
- **Gave up:** operational simplicity. It's one more service to run, and my Aura free
  instance was deleted after inactivity. The app keeps working on clearly labelled mock
  graph data when Neo4j is down.

### 4. Local MiniLM embeddings instead of a hosted embedding API

- **Plain:** The model runs on the laptop, so policy text never leaves the machine, it
  costs nothing per query, and it works offline.
- **Technical:** 384-dimension sentence-transformer on CPU. After the fixes each query is
  embedded once per request (not once per collection) and cached for repeats.
- **Gave up:** some quality compared with larger hosted embedding models.

### 5. Show failures and estimates instead of hiding them

- **Plain:** If the live fare lookup or the database fails, the app says so and labels any
  estimate, rather than showing made-up data as real.
- **Technical:** responses carry `graph_mode` (live/mock/degraded), retrieval warnings,
  `is_live_price`, `fare_class_estimated` and fallback reasons. Live comparison fares are
  never multiplied or discounted.
- **Gave up:** a cleaner-looking demo.

### 6. Caching, with invalidation on every write

- **Plain:** If nothing changed, don't redo the work. When a document is uploaded, forget
  what you remembered.
- **Technical:** cached query embeddings (LRU 256), collection handles, documents, counts
  and BM25 tokenisation. Every `add/replace/delete` clears that collection's caches. The
  weather tool now uses the shared feed (30-minute TTL, disk cache, one fetch at a time per
  airport).
- **Gave up:** memory; correctness depends on all writes going through the client (they
  do; it's a single-process API).
- **Evidence:** new policy question 78 → 25 ms; repeated 90 → 9 ms; booking with cached
  weather 846 → 10 ms. Retrieval rankings identical before and after.

### 7. Threads instead of asyncio for parallel lookups

- **Plain:** The slow parts are waiting on networks (database, weather, fares). Running
  them at the same time instead of one by one cuts the wait to the slowest one.
- **Technical:** a shared `ThreadPoolExecutor` fans out graph lookups, document search and
  booking tools. `contextvars` carry the request timer into worker threads, and results
  are read back in a fixed order so citations stay deterministic. I chose threads because
  the Neo4j driver, Chroma and the tools are synchronous; converting everything to asyncio
  would be a rewrite for the same gain.
- **Gave up:** a little thread overhead (under 1 ms) when everything is local.

### 8. Measure on a fresh index, and split cold from warm

- **Plain:** A benchmark that repeats the same question makes a cache look like magic, and
  an index that changes between runs makes scores wobble. I set up the measurements so
  they can't fool me.
- **Technical:** the retrieval eval builds a fresh Chroma index from the source documents
  each run, because the app's startup re-seeding churns the HNSW index and shifts near-tie
  rankings. The latency benchmark reports first-time vs repeated questions and cold vs warm
  weather, and the "before" was re-run on the pre-fix commit with the same script.

### 9. Deterministic policy eval labelled from the written rules

- **Plain:** I wrote down the right answer for 46 bookings from the policy text itself,
  not by running my code, so the test can catch my code being wrong.
- **Technical:** labels cite the rule (R1–R9) behind each one. Mismatches are reported and
  engine code wasn't changed to pass. It found a hard-coded LHR/JFK lead-time exception and
  a weather waiver applied to only one policy.
- **Gave up:** time. Hand-labelling is slow, and the set is small.
