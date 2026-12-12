# INFRASCAPE AI & Retrieval Evaluation Framework

> **Integrity Rule**: Never fabricate benchmark scores, latency numbers, or LLM faithfulness metrics. All unexecuted experiments and pending datasets must be explicitly labeled `NOT_EXECUTED` until run deterministically against reproducible fixtures or captured corpora.

---

## 1. Evaluation Objectives

INFRASCAPE treats search and RAG as measurable engineering subsystems. The evaluation suite compares four retrieval pipelines and measures end-to-end RAG grounding quality.

### 1.1 Retrieval Configurations Under Test
1. **BM25 (Lexical Baseline)**: `rank-bm25` (BM25Okapi) over normalized title, abstract, authors, collaborations, and subject tags.
2. **Dense Retrieval (Semantic Baseline)**: Sentence-Transformers (`BAAI/bge-small-en-v1.5` or configurable `EMBEDDING_MODEL`) cosine similarity over normalized embeddings.
3. **Hybrid Retrieval**: Reciprocal Rank Fusion (RRF, `k=60`) combining BM25 and dense retrieval scores.
4. **Hybrid + Cross-Encoder Reranking**: Top-$K$ hybrid candidates reranked by a cross-encoder (`cross-encoder/ms-marco-MiniLM-L-6-v2` or configurable `RERANKER_MODEL`).

---

## 2. Metrics Tracked

### 2.1 Information Retrieval Metrics (BEIR-compatible)
- **Recall@5** and **Recall@10**: Fraction of relevant documents retrieved in top 5 / top 10.
- **Precision@5** and **Precision@10**: Fraction of retrieved top-$k$ documents that are relevant.
- **MRR@10** (Mean Reciprocal Rank): Position of the first relevant document.
- **nDCG@10** (Normalized Discounted Cumulative Gain): Graded relevance ranking quality.
- **Retrieval Latency (p50 / p95 ms)**: Wall-clock query latency broken down by lexical, dense, fusion, and reranking stages.

### 2.2 RAG Grounding & Citation Metrics
- **Context Relevance**: Whether retrieved passages actually address the user's scientific question.
- **Answer Faithfulness**: Fraction of atomic claims in the generated response directly entailed by the retrieved passages.
- **Citation Correctness**: Whether every inline `[doc_id:chunk_id]` citation points to a valid retrieved passage that supports the cited sentence.
- **Evidence Coverage**: Fraction of key reference facts covered by retrieved chunks.
- **Unsupported Claim Rate**: Fraction of generated claims lacking support in provided context (target: `< 5%`, with explicit abstention when evidence is missing).
- **Abstention Accuracy**: On unanswerable / out-of-corpus queries, whether the assistant explicitly states insufficient evidence instead of hallucinating.

---

## 3. Reproducible Datasets & Experiment Layout

Evaluation artifacts live under `backend/eval/`:
- `backend/eval/datasets/hep_corpus.jsonl` & `hep_queries.jsonl`: `12` HEP research queries and `70` real INSPIRE-HEP publication records (`infrascape_hep_retrieval_v1`, v1.0.0) with graded relevance judgments (`0, 1, 2`) anchored to real INSPIRE recids/DOIs/arXiv IDs.
- `backend/eval/results/retrieval_benchmark_latest.json`: Timestamped JSON experiment reports served live by `GET /api/evaluation/retrieval` to the AI Evaluation Dashboard (`/evaluation`), clearly distinguishing `EXECUTED` runs from `NOT_EXECUTED` states.
- `eval/datasets/rag_qa.jsonl` (Planned Milestone 5): Scientific QA pairs for grounded RAG faithfulness & abstention evaluation.

---

## 4. Measured Retrieval Results & Milestone Status

| Experiment / Dataset | Status | Summary / Notes |
| :--- | :--- | :--- |
| BM25 vs Dense vs Hybrid vs Reranker (`infrascape_hep_retrieval_v1`, 12 queries / 70 INSPIRE papers) | **`EXECUTED`** (`2026-12-11`) | Hybrid RRF (`k=60`): MRR `0.8611`, nDCG@10 `0.6560`, Recall@10 `0.7722` (`100.4 ms` mean). Dense (`BAAI/bge-small-en-v1.5`, `sqlite-vec`): nDCG@10 `0.6540` (`140.3 ms`). BM25: Recall@5 `0.6194`, Precision@5 `0.7333` (`44.3 ms`). Cross-Encoder (`ms-marco-MiniLM-L-6-v2`): nDCG@10 `0.6535` (`4045.5 ms` total / `3953.3 ms` rerank CPU). Full report: [RETRIEVAL_BENCHMARK.md](./RETRIEVAL_BENCHMARK.md). |
| RAG Faithfulness & Citation Audit (`rag_qa.jsonl`) | `NOT_EXECUTED` | Scheduled for Milestone 5 after grounded RAG pipeline and passage chunker implementation. |
