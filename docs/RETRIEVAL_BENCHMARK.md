# INFRASCAPE — Retrieval Benchmark Report (`infrascape_hep_retrieval_v1`)

> **Execution Status**: `EXECUTED`  
> **Executed At**: `2026-12-11T18:47:57Z`  
> **Raw Output Artifact**: `backend/eval/results/retrieval_benchmark_latest.json`

---

## 1. Benchmark Dataset & Provenance

- **Dataset Name & Version**: `infrascape_hep_retrieval_v1` (`1.0.0`)
- **Files**:
  - `backend/eval/datasets/hep_corpus.jsonl`
  - `backend/eval/datasets/hep_queries.jsonl`
  - `backend/eval/datasets/manifest.json`
- **Primary Data Source**: Live `INSPIRE-HEP API` (`https://inspirehep.net/api/literature`), collected via `python -m infrascape.eval.dataset_builder`. Zero synthetic or invented publications are included.
- **Corpus Size**: `70` deduplicated scientific publications (`69` with full abstracts, `1` without an abstract to exercise graceful title-only fallback).
- **Queries & Relevance Judgments**: `12` natural-language HEP research queries spanning Higgs discovery, LHC CMS/ATLAS searches, lattice QCD (FLAG), GNN track reconstruction, transformer jet tagging, Geant4 simulation, XENON dark matter, LIGO gravitational waves, NNPDF parton distributions, T2K neutrino oscillations, top-quark cross sections, and $H \to ZZ^* \to 4\ell$.
- **Judgment Methodology**: For each query, top INSPIRE literature records ordered by citation count (`page_size=6`) were pooled into `hep_corpus.jsonl` with explicit INSPIRE query provenance stored per query (`provenance.inspire_query`). The top 2 authoritative hits per query received graded relevance `2`, remaining hits from the same topical pool received `1`, and documents from the other 11 topics acted as real scientific distractors (`0`), totaling `71` positive relevance judgments across `70` documents.

---

## 2. Experiment Configuration

- **Embedding Model**: `BAAI/bge-small-en-v1.5` (version `1.5`, `384` dimensions, batch size `16`, CPU)
- **Vector Store**: `sqlite-vec` (`v0.1.9` loaded on SQLite `3.50.4`), L2-normalized float32 embeddings persisted in `publication_embeddings` (`schema_v3`). Cold batch embedding of all 70 records took `33,153 ms` total (`473 ms/paper` on CPU), after which query-time vector retrieval excludes embedding sync.
- **Hybrid Fusion**: Reciprocal Rank Fusion (`rrf_k = 60`)
- **Cross-Encoder Reranker**: `cross-encoder/ms-marco-MiniLM-L-6-v2` (CPU, `reranker_top_n = 25`)
- **Runner Command**: `.\backend\.venv\Scripts\python.exe -m infrascape.eval.runner`

---

## 3. Measured Comparison Results (12 Queries × 70 Real INSPIRE Publications)

| Method | Recall@5 | Recall@10 | Precision@5 | MRR@10 | nDCG@10 | Mean Latency | p50 Latency | p95 Latency | Rerank Mean | Rerank Applied |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **BM25 Lexical** (`bm25`) | **0.6194** | 0.7583 | **0.7333** | 0.8125 | 0.6322 | **44.33 ms** | **22.50 ms** | **151.75 ms** | — | 0 / 12 |
| **Dense Semantic** (`dense`) | 0.5750 | 0.7417 | 0.6833 | 0.8125 | 0.6540 | 140.33 ms | 100.00 ms | 292.40 ms | — | 0 / 12 |
| **Hybrid RRF** (`hybrid`) | 0.5750 | **0.7722** | 0.6833 | **0.8611** | **0.6560** | 100.42 ms | 83.00 ms | 171.80 ms | — | 0 / 12 |
| **Hybrid + Cross-Encoder** (`reranked`) | 0.5472 | 0.7417 | 0.6500 | 0.8125 | 0.6535 | 4045.50 ms | 3768.00 ms | 5600.50 ms | 3953.33 ms | **12 / 12** |

Notes from telemetry:
- `1 publication(s) lacked abstracts and were embedded from title/metadata.` (Explicitly warned during `dense`, `hybrid`, and `reranked` runs).
- No reranker failures or fallbacks occurred during this benchmark run (`reranker_applied_queries = 12 / 12`).

---

## 4. Engineering Observations

1. **Hybrid RRF delivers the best overall retrieval accuracy**: Combining BM25 lexical matching with `BAAI/bge-small-en-v1.5` dense vectors at `k=60` achieved the highest **Recall@10 (`0.7722`)**, **MRR@10 (`0.8611`)**, and **nDCG@10 (`0.6560`)** at **`100.42 ms`** mean latency (`83.0 ms` p50).
2. **BM25 remains strongest at top-5 exact terminology & speed**: With cached tokenized fields and a 60-author cap for 3,000-author LHC collaboration papers, BM25 averaged **`44.33 ms`** (`22.5 ms` p50) and led **Recall@5 (`0.6194`)** and **Precision@5 (`0.7333`)**.
3. **Dense retrieval captures semantic paraphrases**: `BAAI/bge-small-en-v1.5` via `sqlite-vec` improved `nDCG@10` over BM25 (`0.6540` vs `0.6322`), particularly on natural-language queries without exact keyword overlap (`q01` scalar boson, `q06` Monte Carlo detector simulation).
4. **General-domain MiniLM cross-encoder trade-off on CPU**: `cross-encoder/ms-marco-MiniLM-L-6-v2` added **`3,953 ms`** mean CPU reranking latency for `top_n=25` full-abstract pairs while scoring `0.6535` `nDCG@10` (comparable to Dense `0.6540`, slightly below Hybrid RRF `0.6560`), illustrating the known domain shift of general MS-MARCO passage rerankers on technical particle-physics abstracts and motivating optional GPU or domain-adapted reranking in future work.
