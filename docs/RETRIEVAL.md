# INFRASCAPE — Intelligent Scientific Retrieval Architecture (Milestone 3)

This document specifies the design, algorithms, storage, API contracts, and Windows CPU deployment for INFRASCAPE's intelligent scientific retrieval subsystem (`backend/infrascape/services/retrieval/`).

---

## 1. Retrieval Pipeline Overview

INFRASCAPE compares and combines four transparent retrieval pipelines operating over normalized publication records persisted in SQLite (`publications` table, populated from INSPIRE-HEP, arXiv, OpenAlex, and Crossref):

1. **BM25 Lexical Retrieval** (`rank-bm25`, `BM25Okapi`)
2. **Dense Semantic Retrieval** (`SentenceTransformer("BAAI/bge-small-en-v1.5")` + `sqlite-vec` / NumPy cosine similarity)
3. **Hybrid Retrieval** (Reciprocal Rank Fusion, `RRF_score(d) = Σ 1 / (k + rank_i(d))`)
4. **Hybrid + Cross-Encoder Reranking** (`CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")` over top-N hybrid candidates)

Every stage preserves canonical publication identities (`canonical_id`, `inspire_recid`, `arxiv_id`, `doi`, `openalex_id`), provider provenance (`sources`), per-stage score breakdowns, and explicit degradation telemetry.

---

## 2. BM25 Lexical Retrieval & Scientific Tokenization

Implemented in `backend/infrascape/services/retrieval/tokenizer.py` and `bm25.py`:

- **Scientific Tokenization (`tokenize_scientific`)**:
  - Applies NFKC Unicode normalization and maps common LaTeX math symbols (`\to`, `\rightarrow`, `\ell`, Greek letters, `$...$`) to searchable plain tokens.
  - Extracts DOIs (`10.\d{4,9}/...`) and both modern (`1207.7214`) and legacy (`hep-ph/0208209`) arXiv identifiers intact (plus version-stripped forms) and strips matched ID spans before sub-splitting, preventing spurious partial-token false positives (`hep`, `ph`, `2012`) on identifier queries.
  - Preserves hyphenated scientific compounds (`b-tagging`, `anti-kt`, `hl-lhc`) alongside split sub-tokens and de-hyphenated concatenations (`btagging`).
  - Filters generic English stopwords while keeping short physics acronyms (`qcd`, `lhc`, `gnn`, `eft`, `bsm`, `sm`, `ml`).
- **Phrase Queries (`parse_query_terms_and_phrases`)**:
  - Quoted phrases (e.g. `"quantum chromodynamics"`) enforce full normalized phrase matching against publication text and apply exact-match boosts (`+6.0` for title matches, `+3.0` for abstract/metadata matches).
- **Field Weighting & Latency Protection**:
  - Title tokens (`3×`), identifiers/collaborations/topics/authors (`2×`, capped at 60 authors to keep 3,000-author LHC collaboration papers sub-millisecond per cached document), and abstract (`1×`).
  - Parsed `_IndexedDoc` structures are cached in-memory by `(canonical_id, title, len(abstract), len(authors))` so repeated queries do not re-tokenize multi-thousand-author records.

---

## 3. Dense Semantic Retrieval & Vector Storage

Implemented in `backend/infrascape/services/retrieval/embeddings.py` and `vector_store.py`:

- **Model**: Default `EMBEDDING_MODEL=BAAI/bge-small-en-v1.5` (384 dimensions, CPU inference, normalized L2 unit vectors). Query texts receive the standard BGE passage-retrieval prompt (`"Represent this sentence for searching relevant passages: ..."`), while passages use structured `Title: ...\n\nAbstract: ...` formatting.
- **Missing Abstracts**: Handled gracefully via title + metadata (`Collaborations`, `Topics`, `Journal`) fallback and flagged explicitly via `abstract_present=False` in both `publication_embeddings` and `RetrievalScoreBreakdown`.
- **Lazy Singleton & Event-Loop Isolation**:
  - Models load lazily once inside a `threading.Lock()` on first semantic/hybrid call.
  - Batch passage encoding (`EMBEDDING_BATCH_SIZE=16`) and query encoding execute via `asyncio.to_thread(...)` so FastAPI async request handling is never blocked.
- **SQLite Persistence & Incremental Sync (`SCHEMA_V3_SQL`)**:
  - `publication_embeddings` stores `canonical_id`, `content_hash` (`sha256(model_name, model_version, abstract_present, text)`), `model_name`, `model_version`, `dimensions`, `abstract_present`, `vector_blob` (`float32`), and `generated_at`.
  - Unchanged records matching the active `(content_hash, model_name, model_version)` are skipped (`skipped_unchanged`). Updating `EMBEDDING_MODEL` or `model_version` invalidates stale hashes and regenerates embeddings automatically.
- **Windows Vector Search (`sqlite-vec` + NumPy)**:
  - Tested cleanly on Windows 11 with Python 3.13.9, SQLite `3.50.4`, and `sqlite-vec 0.1.9` (`ENABLE_LOAD_EXTENSION=True`).
  - Full-corpus searches query the `vec_publications` `vec0` virtual table directly (`WHERE embedding MATCH ? AND k = ?`, converting unit L2 distance to cosine similarity via `1 - d^2 / 2`).
  - Filtered subsets (e.g., `collaboration=ATLAS`, `year_from=2020`) or fallback configurations (`VECTOR_BACKEND=numpy`) compute exact float32 cosine similarity via NumPy matrix multiplication over the filtered SQLite rows.

---

## 4. Hybrid Retrieval (RRF) & Cross-Encoder Reranking

Implemented in `backend/infrascape/services/retrieval/hybrid.py` and `reranker.py`:

- **Reciprocal Rank Fusion (`HybridRRFRetriever`)**:
  - Computes `RRF_score(d) = Σ 1 / (k + rank_i(d))` across BM25 and dense lists with configurable `RRF_K=60`.
  - Deduplicates strictly on `canonical_id` and records `bm25_score`, `bm25_rank`, `dense_score`, `dense_rank`, `rrf_score`, and human-readable explanations.
  - If the dense embedding model is unavailable (`ModelUnavailableError`), hybrid retrieval degrades transparently to BM25-only RRF, setting `telemetry.status="degraded"` and surfacing `embedding_error` and `warnings`.
- **Cross-Encoder Reranking (`CrossEncoderReranker`)**:
  - Default `RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2` on CPU (`device="cpu"`, lazy singleton lock, `asyncio.to_thread` inference).
  - Reranks the top `RERANKER_TOP_N=25` (configurable) hybrid candidates, preserving all upstream BM25/Dense/RRF scores alongside `rerank_score` and `rerank_rank`.
  - Reports explicit status (`reranker_applied: true/false`, `reranker_status: "applied" | "unavailable" | "error" | "skipped"`, `reranker_error`). Never silently claims reranking ran when the model cannot load.

---

## 5. FastAPI API Contracts

All retrieval endpoints live in `backend/infrascape/routers/retrieval.py`:

- `GET /api/search/capabilities`: Reports corpus size, abstract coverage, active embedding & reranker model metadata, `sqlite-vec` availability/version, dimensions, `rrf_k`, and stored model counts.
- `POST /api/search/index`: Triggers incremental live hydration (optional `q`) + batch embedding synchronization (`force_reembed` supported).
- `POST /api/search/lexical`: BM25 lexical retrieval over stored (or optionally live-hydrated) publications with metadata filters and pagination.
- `POST /api/search/semantic`: Dense vector semantic retrieval. Returns `telemetry.status="unavailable"` explicitly if embeddings cannot load.
- `POST /api/search/hybrid`: BM25 + Dense Reciprocal Rank Fusion.
- `POST /api/search/reranked`: Hybrid RRF + Cross-Encoder reranking.
- `POST /api/search/compare`: Runs all four approaches over the exact same corpus snapshot and filter criteria for side-by-side comparison.
- `GET /api/evaluation/retrieval`: Serves latest reproducible benchmark results (`backend/eval/results/retrieval_benchmark_latest.json`) or explicit `NOT_EXECUTED` state.

---

## 6. Local Windows CPU Setup & Model Caching

No NVIDIA GPU or external vector daemon is required:

```powershell
# 1. Install CPU-only PyTorch first to avoid multi-GB CUDA wheels
.\backend\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
.\backend\.venv\Scripts\python.exe -m pip install -e .\backend[dev]

# 2. Optional: pre-cache Hugging Face models locally (~220 MB total)
.\backend\.venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer, CrossEncoder; SentenceTransformer('BAAI/bge-small-en-v1.5', device='cpu'); CrossEncoder('cross-encoder/ms-marco-MiniLM-L-6-v2', device='cpu')"
```

Models cache automatically under `%USERPROFILE%\.cache\huggingface\hub\`. Setting `RETRIEVAL_ALLOW_MODEL_DOWNLOAD=false` restricts loading strictly to cached local files and surfaces clean unavailability states when absent.
