# INFRASCAPE Implementation Plan

This roadmap transforms `infra-explorer` from its current WLCG CRIC proof-of-concept into **INFRASCAPE: Scientific Intelligence & Discovery**, executed in six incremental, verified milestones.

---

## Milestone 1 — Repository Audit & Foundation (Completed)
**Goal**: Establish an accurate baseline, fix broken/mocked claims in docs, verify the existing app builds and runs locally, and stand up the Python backend skeleton + configuration contract.
- [x] Audit every file in `src/` and document real vs. mocked vs. missing capabilities (`docs/ARCHITECTURE.md`, `docs/DATA_SOURCES.md`, `docs/AI_EVALUATION.md`).
- [x] Verify existing frontend lint, typecheck, production build, and live dev server (`npm run dev` on `http://localhost:8080`).
- [x] Replace mocked CRIC UI overlays (hardcoded metrics in `app-shell.tsx`, `sites.index.tsx`, `reconciliation.tsx`, and `checks.tsx` fake `setTimeout` pipeline run) with live snapshot/refresh calls.
- [x] Initialize Python 3.13 backend workspace (`backend/`) with `pyproject.toml`, FastAPI app, structured logging, environment config (`.env.example`), health/readiness endpoints (`/api/health`, `/api/ready`), and `pytest` harness.
- [x] Verify Milestone 1 with automated tests (`pytest`, `ruff`, `tsc`, `eslint` on modified files, `vite build`) and live local server checks.

---

## Milestone 2 — Real Scientific Discovery (Completed)
**Goal**: Real publication, author, institution, and collaboration discovery with normalization, provenance, caching, and rate-limited connectors.
- [x] Implement async HTTP clients with interval rate limiting, retries, timeouts, and SQLite response caching for:
  1. INSPIRE-HEP API (primary)
  2. arXiv Atom API
  3. OpenAlex API
  4. Crossref API
- [x] Implement canonical `Publication`, `AuthorProfile`, `InstitutionProfile`, `CollaborationProfile`, `ReferenceItem`, `FieldProvenance`, and `FieldConflict` models + SQLite persistence & schema_v2 migrations.
- [x] Implement traditional & advanced search endpoints (`/api/search`, title, author, abstract, DOI, arXiv ID, INSPIRE recid, institution, collaboration, year range, document type, citation filters, sorting).
- [x] Implement publication detail (`/api/publications/lookup`), navigable references & citations, related papers, author/institution/collaboration profiles, saved bookmarks, and search history.
- [x] Build frontend discovery pages preserving WLCG/CRIC functionality and visual identity: `/discover`, `/search`, `/papers/$id`, `/authors/$id`, `/institutions/$id`, `/collaborations/$name`, `/sources`, `/saved`.
- [x] Add pytest fixture unit/integration tests (mocked transport, error handling, timeouts, 429 rate-limit retries, cache TTL) and live integration tests against real INSPIRE, arXiv, OpenAlex, and Crossref endpoints.
- [x] Fix OpenAlex legacy arXiv identifier parsing (`hep-ph/*` slashes/versions/URL-encoding) and INSPIRE `/experiments` lookup (`experiment.short_name`, real schema parsing), and complete Milestone 2 live acceptance verification (`docs/MILESTONE2_ACCEPTANCE.md`).

---

## Milestone 3 — Intelligent Retrieval (BM25, Embeddings, Hybrid, Reranking, Eval) (Completed)
**Goal**: Production-grade hybrid semantic search + reproducible IR evaluation.
- [x] Implement BM25 lexical index (`rank-bm25` + scientific tokenizer supporting LaTeX math, DOIs, legacy/modern arXiv IDs, hyphenated terms, phrase matching, and author-cap caching).
- [x] Implement dense embedding pipeline (`BAAI/bge-small-en-v1.5`, CPU `asyncio.to_thread`, configurable batches, content-hash incremental sync) and persistent vector storage (SQLite `schema_v3` `publication_embeddings` + `sqlite-vec` `vec0` / NumPy cosine similarity).
- [x] Implement Hybrid Search (Reciprocal Rank Fusion, configurable `RRF_K`) + lazy CPU Cross-Encoder reranking (`cross-encoder/ms-marco-MiniLM-L-6-v2`) with honest unavailability reporting.
- [x] Build FastAPI retrieval & capability routes (`/api/search/lexical`, `/api/search/semantic`, `/api/search/hybrid`, `/api/search/reranked`, `/api/search/compare`, `/api/search/index`, `/api/search/capabilities`, `/api/evaluation/retrieval`).
- [x] Build reproducible IR evaluation runner (`Recall@5`, `Recall@10`, `Precision@5`, `MRR`, `nDCG@10`, latency p50/p95) over 70 real INSPIRE-HEP publications & 12 queries and store JSON results (`docs/RETRIEVAL_BENCHMARK.md`).
- [x] Extend `/search` UI with BM25, Dense, Hybrid RRF, Reranked, and side-by-side 4-method Comparison modes, plus live AI Evaluation Dashboard (`/evaluation`).

---

## Milestone 4 — Python MCP Server
**Goal**: Expose INFRASCAPE's real service layer to AI clients via the official Model Context Protocol Python SDK.
- [ ] Implement MCP server (`backend/mcp_server.py`) using the official `mcp` Python SDK with validated Pydantic input/output schemas, pagination, timeouts, structured logging, and zero secret exposure.
- [ ] Expose tools backed directly by the application service layer:
  - `search_papers`, `get_paper`, `get_author`, `get_author_publications`, `get_references`, `get_citations`, `find_related_papers`, `semantic_search`, `search_institutions`, `get_research_topics`.
- [ ] Write unit & integration tests verifying MCP tool schemas, pagination, and error handling.
- [ ] Build the MCP Documentation page (`/mcp`) with real tool schemas and client connection instructions.

---

## Milestone 5 — Grounded AI Research Assistant & RAG
**Goal**: Evidence-grounded research assistant with passage-level citations, evidence inspection, and strict abstention.
- [ ] Implement OA full-text retrieval (arXiv PDF/e-print text extraction via `pypdf`/`pymupdf`) with explicit fallback to abstracts/metadata when full text is unavailable.
- [ ] Implement structure-aware chunker preserving section titles, page numbers, document IDs, and source URLs.
- [ ] Implement provider-agnostic `LLMProvider` abstraction (OpenAI, Anthropic, Gemini, Ollama) via environment variables.
- [ ] Implement RAG pipeline: query understanding → hybrid retrieval + rerank → context assembly → grounded answer generation with inline passage-level citations and explicit `full_text` vs `abstract_only` labeling → abstention when evidence is insufficient.
- [ ] Implement conversation history persistence and Research Workspace / Saved Publications / Search History workflows.
- [ ] Run RAG evaluation (`faithfulness`, `citation_correctness`, `unsupported_claim_rate`, `abstention_accuracy`) and record results.

---

## Milestone 6 — Production Readiness & Full UI Polish
**Goal**: Complete all 18 functional workflows, containerize, configure CI, and verify end-to-end.
- [ ] Complete minimalist scientific light/dark theme toggle, responsive layouts, and remaining workflows (Settings, Related Publications, Research Workspace, Saved Publications, Search History).
- [ ] Add `Dockerfile` (frontend + backend), `docker-compose.yml` (with optional PostgreSQL + pgvector profile), graceful shutdown, Prometheus/JSON metrics & structured logging.
- [ ] Add GitHub Actions CI workflow (Python `pytest` + `ruff`, Frontend `eslint` + `tsc` + `vitest` + `vite build`).
- [ ] Run full end-to-end verification and update all documentation with observed test results and known limitations.
