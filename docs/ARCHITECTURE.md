# INFRASCAPE Architecture — Audit & Target System Design

> **Status**: Milestone 1 Audit & Target Architecture Specification  
> **Repository**: `infra-explorer` (transforming WLCG CRIC Technical POC → **INFRASCAPE: Scientific Intelligence & Discovery**)

---

## 1. Existing Repository Audit (As-Is)

### 1.1 Technology Stack & Runtime
- **Frontend & SSR Shell**: React `19.2.0`, TanStack Start (`1.168.32`), TanStack Router (`1.170.18`), TanStack Query (`5.101.1`), Vite (`8.1.5`) configured via `@lovable.dev/vite-tanstack-config`, Nitro (`3.0.260603-beta`, preset `netlify` in `netlify.toml`), TypeScript `5.8.3` (`strict: true`, `noUncheckedIndexedAccess: true`, `exactOptionalPropertyTypes: true`).
- **Styling & UI**: Tailwind CSS v4 (`@tailwindcss/vite`), Radix UI primitives (`src/components/ui/*`), `lucide-react`, `recharts`, `react-simple-maps`, `framer-motion`. Light (`:root`) and dark (`.dark`) OKLCH tokens exist in `src/styles.css`, though no theme switcher UI is currently exposed.
- **Server Entry**: `src/server.ts` (SSR error boundary wrapper around `@tanstack/react-start/server-entry`) and `src/start.ts` (error + CSRF middleware for `createServerFn`).
- **Python**: Only a standalone slide-generation script (`scripts/generate_presentation.py` → `WLCG_CRIC_Presentation.pptx`) exists. **No Python backend or FastAPI service exists in the repository**, despite aspirational references in `README.md`, `src/routes/api.tsx`, and `src/routes/about.tsx` to `http://localhost:8000`.
- **Database / Persistence / Auth / Tests / CI**: None exist. The only state is a 60-second in-memory `cached` snapshot in `src/lib/pipeline.functions.ts`.

### 1.2 Real vs. Mocked vs. Missing Inventory

| Component / Route | Current Status | Details |
| :--- | :--- | :--- |
| `src/lib/pipeline/providers/gocdb.ts` | **Real (Live)** | Fetches live XML from `https://goc.egi.eu/gocdbpi/public/?method=get_site_list`, parses via `src/lib/pipeline/xml.ts`, trims `GIIS_URL` whitespace with `warning` findings, preserves `raw`. |
| `src/lib/pipeline/providers/osg.ts` | **Real (Live)** | Fetches live XML from `https://topology.opensciencegrid.org/rgsummary/xml`, parses `ResourceGroup`/`Site`/`Resource`/`Service`, preserves `raw`. |
| `src/lib/pipeline/providers/bdii.ts` | **Snapshot Fallback** | Reads hardcoded 28-entry `BDII_SNAPSHOT` (`bdii-snapshot.ts`, captured `2026-08-28T09:14:00Z`) because raw LDAP port `2170` is unreachable in serverless edge runtimes; supports `BDII_BRIDGE_URL` env var if provided externally. |
| `src/lib/pipeline/reconciliation.ts` | **Real** | Deterministic grouping via `identityKey(name)`, scoring (`+40` domain ID, `+20` country, `-15` country disagreement, `+25` shared endpoint host, `+15` coordinates `< 0.5°`), provenance tracking, conflict detection. |
| `src/lib/pipeline/validation.ts` | **Real** | 11 server-side integrity checks (`no-record-lost`, `no-double-count`, `unique-canonical-id`, `services-preserved`, `evidence-backed`, etc.). |
| `src/lib/pipeline.functions.ts` | **Real** | TanStack Start `createServerFn` endpoints: `getSnapshot`, `getProviders`, `getSite`, `getValidation`, `getRecords` (with 60s in-memory cache). |
| `/` (`src/routes/index.tsx`) | **Real** | Renders live `snapshotQueryOptions` counts, provider health, confidence breakdown, and conflict cards. |
| `/map` (`src/routes/map.tsx`) | **Real** | Plots `snapshot.sites` coordinates via `react-simple-maps` (`world-atlas@2` CDN TopoJSON) with spoke markers and side panel. |
| `/sites/$id` (`src/routes/sites.$id.tsx`) | **Real** | Renders `siteQueryOptions`, canonical fields, evidence trace, conflict cards, comparison matrix, raw records, and quality findings. |
| `/data` (`src/routes/data.tsx`) | **Real** | Server-filtered paginated browser over `snapshot.records` (`getRecords`). |
| `src/components/app-shell.tsx` | **Partially Mocked** | Header badge hardcodes `"828 GOCDB · 1 BDII · 124 OSG"` instead of live provider counts. |
| `/sites` (`src/routes/sites.index.tsx`) | **Partially Mocked** | Top 4 summary metric cards render static `CRIC_SUMMARY_METRICS` and `"1 (IISAS)"` from `cric-demo.ts`; merges `DEMO_CANONICAL_SITES` if absent; table below uses live `snapshot.sites`. |
| `/reconciliation` (`src/routes/reconciliation.tsx`) | **Partially Mocked** | Hero `IISAS-Bratislava` inspector uses hardcoded numbers/strings (`85 / 100`, `gocdb:41`, `IISAS_EVIDENCE_BREAKDOWN`) and merges `DEMO_CANONICAL_SITES`; inventory list below uses `snapshot.sites`. |
| `/checks` (`src/routes/checks.tsx`) | **Partially Mocked** | Section 1 (`Trigger Pipeline Run`) is a `setTimeout` UI simulation that does not call any backend; adapter cards use `CRIC_ADAPTER_HEALTH`; Section 2 uses static `INGESTION_QUALITY_LOG`. Only Section 3 (`Formal Invariant Checks`) is real (`validationQueryOptions`). |
| `/api` (`src/routes/api.tsx`) | **Mocked / Aspirational** | Documents a non-existent `http://localhost:8000` FastAPI server. |
| `/data-flow`, `/guide`, `/learn`, `/about` | **Static Docs** | Informational pages describing the WLCG CRIC POC (`about.tsx` erroneously lists `"Python FastAPI"` as active). |
| Literature Search / RAG / Embeddings / MCP | **Missing** | No scientific literature APIs, no vector/lexical search, no LLM/RAG orchestration, no MCP server, no persistence, no test suite. |

---

## 2. Target Architecture: INFRASCAPE (Scientific Intelligence & Discovery)

To preserve all working TypeScript/TanStack Start infrastructure while delivering genuine Python scientific IR, hybrid/semantic search, grounded RAG, evaluation harnesses, and a Python MCP server, INFRASCAPE adopts a **clean two-tier architecture** communicating over typed HTTP/JSON contracts:

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    Frontend: TanStack Start + React 19                  │
│   Discovery · Search · Publication Detail · Author/Inst/Collab Profiles │
│   Citations · AI Research Assistant · Workspace · Eval · System Health  │
│   (Preserves existing WLCG CRIC routes under /wlcg/* or unified nav)    │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ Typed REST + SSE (VITE_API_BASE_URL)
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                 Backend Service Layer: Python 3.13 + FastAPI            │
│   ┌──────────────┐ ┌──────────────┐ ┌──────────────┐ ┌──────────────┐   │
│   │  Connectors  │ │  Search & IR │ │ Grounded RAG │ │  Evaluation  │   │
│   │ INSPIRE-HEP  │ │  BM25 (rank) │ │ Query Parse  │ │ Recall/MRR/  │   │
│   │ arXiv        │ │  Embeddings  │ │ Structure    │ │ nDCG@10      │   │
│   │ OpenAlex     │ │  Hybrid RRF  │ │ Chunker      │ │ Faithfulness │   │
│   │ Crossref     │ │  Cross-Enc   │ │ CitationMap  │ │ Latency      │   │
│   └──────┬───────┘ └──────┬───────┘ └──────┬───────┘ └──────┬───────┘   │
│          └────────────────┴────────────────┴────────────────┘           │
│                           Domain Service Layer                          │
└──────────────────┬─────────────────────────────┬────────────────────────┘
                   │                             │
                   ▼                             ▼
┌──────────────────────────────────┐  ┌───────────────────────────────────┐
│  Persistence & Index Layer       │  │  Python MCP Server (FastMCP/stdio │
│  SQLite (local dev) / PostgreSQL │  │  & Streamable HTTP)               │
│  - Normalized Publications       │  │  Calls the exact same Python      │
│  - Authors, Institutions, Collabs│  │  service layer (search_papers,    │
│  - Chunks + Dense Embeddings     │  │  get_paper, get_references,       │
│  - BM25 / FTS5 Index             │  │  semantic_search, etc.)           │
│  - Response Cache & Provenance   │  └───────────────────────────────────┘
│  - Saved Papers / History / Chat │
└──────────────────────────────────┘
```

### 2.1 Why This Architecture Fits the Repository
1. **Preserves the Existing App**: The TanStack Start React 19 frontend, Tailwind v4 design system, and live WLCG CRIC pipeline remain intact and working. Mocked CRIC UI controls (`checks.tsx`, `sites.index.tsx`, `reconciliation.tsx`, `api.tsx`) can be wired to real data/refresh calls without discarding working code.
2. **Real Python IR & AI Ecosystem**: Python 3.13 (`FastAPI`, `httpx`, `pydantic`, `rank-bm25`, `sentence-transformers`, `numpy`/`faiss` or `sqlite-vec`/`pgvector`, `mcp` official Python SDK) gives native access to scientific NLP models, cross-encoder rerankers, BEIR-style IR evaluation, and the official Python MCP SDK—without dragging heavy ML runtimes into Node/Nitro serverless bundles.
3. **Zero-Friction Local Dev + Production Path**:
   - Local development defaults to **SQLite + SQLite FTS5 / in-process BM25 + numpy/FAISS vector index** (zero external DB daemon required to run out of the box), with a clean repository/store abstraction supporting **PostgreSQL + pgvector** via `DATABASE_URL` in Docker Compose / production.
   - All LLM providers (OpenAI-compatible, Anthropic, Gemini, local Ollama) sit behind a single `LLMProvider` interface in Python (`services/rag/llm.py`) configured purely via environment variables.
4. **Shared Service Layer for REST & MCP**: Both FastAPI routes and the Python MCP server invoke the same `LiteratureService`, `SearchService`, `GraphService`, and `RagService` modules—guaranteeing zero duplicated business logic and zero fake MCP responses.

---

## 3. Milestone 2 Implemented Components

### 3.1 Python Backend (`backend/infrascape/`)
- **`models.py`**: Canonical `Publication`, `PublicationSummary`, `AuthorProfile`, `InstitutionProfile`, `CollaborationProfile`, `ReferenceItem`, `FieldProvenance`, `FieldConflict`, `SourceAttribution`, and `ProviderExecutionStatus` Pydantic v2 models.
- **`providers/http.py` & `services/cache.py`**: Async `ProviderHttpClient` with per-provider `AsyncIntervalLimiter` (`3.0s` spacing for arXiv, `0.25s` INSPIRE, `0.12s` OpenAlex, `0.15s` Crossref), `Retry-After` / exponential backoff on `429`/`5xx`/timeouts, and SQLite `http_cache` TTL persistence excluding secret keys.
- **`providers/{inspire,arxiv,openalex,crossref}.py`**: Async adapters for INSPIRE-HEP REST JSON, arXiv Atom XML, OpenAlex Works/Authors/Institutions (with `abstract_inverted_index` reconstruction), and Crossref Works (with JATS XML stripping).
- **`services/normalization.py`**: Union-Find cross-provider deduplication by DOI, arXiv ID, INSPIRE recid, OpenAlex ID, plus normalized title+year+first-author fallback; non-destructive field precedence, `FieldProvenance`, and `FieldConflict` preservation.
- **`services/literature.py` & `routers/discovery.py`**: Multi-source parallel search, publication lookup & enrichment, navigable references & citations, related works, author/institution/collaboration profiles, saved publications, search history, and `/api/providers/status`.

### 3.2 Frontend Discovery Routes (`src/`)
- **`src/lib/api/infrascape.ts` & `src/lib/api/queries.ts`**: Typed client + TanStack Query options targeting `VITE_API_BASE_URL` with explicit error propagation (`ApiRequestError`).
- **Routes**: `/discover`, `/search`, `/papers/$id`, `/authors/$id`, `/institutions/$id`, `/collaborations/$name`, `/sources`, `/saved`, and `/evaluation`, integrated into `src/components/app-shell.tsx` while preserving all WLCG CRIC routes (`/`, `/sites`, `/sites/$id`, `/map`, `/reconciliation`, `/checks`, `/data`, `/data-flow`, `/guide`, `/learn`, `/api`, `/about`).

---

## 4. Milestone 3 Implemented Components (Intelligent Retrieval & Evaluation)

- **`db.py` (`SCHEMA_V3_SQL`)**: Adds `publication_embeddings` metadata/blob table (`model_name`, `model_version`, `dimensions`, `content_hash`, `abstract_present`, `vector_blob`, `generated_at`) and dynamic `sqlite-vec` (`v0.1.9`) extension loading (`vec_publications` virtual table).
- **`services/retrieval/`**:
  - `tokenizer.py` & `bm25.py`: Scientific tokenizer (`LaTeX`, DOIs, legacy/modern arXiv IDs, hyphenated terms, quoted phrases) + `BM25Okapi` with cached tokenized docs and multi-field weights.
  - `embeddings.py` & `vector_store.py`: Lazy CPU `SentenceTransformer` (`BAAI/bge-small-en-v1.5`), batch encoding via `asyncio.to_thread`, incremental hash-based SQLite persistence, and `sqlite-vec` / NumPy exact cosine search.
  - `hybrid.py` & `reranker.py`: Reciprocal Rank Fusion (`RRF_K=60`), non-destructive provenance & score breakdown, and lazy CPU `CrossEncoder` (`cross-encoder/ms-marco-MiniLM-L-6-v2`) with explicit `reranker_status` telemetry.
  - `service.py` & `routers/retrieval.py`: `POST /api/search/{lexical,semantic,hybrid,reranked,compare,index}` and `GET /api/search/capabilities`.
- **`eval/` & `routers/evaluation.py`**: Real INSPIRE-HEP corpus dataset builder (`backend/eval/datasets/`), IR evaluator (`Recall@5`, `Recall@10`, `Precision@5`, `MRR`, `nDCG@10`, latency p50/p95), JSON result archive (`backend/eval/results/`), and `GET /api/evaluation/retrieval`. See [RETRIEVAL.md](./RETRIEVAL.md) and [RETRIEVAL_BENCHMARK.md](./RETRIEVAL_BENCHMARK.md).
