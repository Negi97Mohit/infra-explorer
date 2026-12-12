"""Reproducible Milestone 3 retrieval benchmark runner comparing BM25, Dense, Hybrid, and Reranked."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from infrascape.config import Settings, get_settings
from infrascape.db import Database
from infrascape.eval.metrics import evaluate_ranking, percentile
from infrascape.models import Publication, RetrievalMethod, RetrievalSearchRequest
from infrascape.services.retrieval.embeddings import EmbeddingProvider
from infrascape.services.retrieval.reranker import CrossEncoderReranker
from infrascape.services.retrieval.service import RetrievalService

EVAL_ROOT = Path(__file__).resolve().parents[2] / "eval"
DEFAULT_DATASETS_DIR = EVAL_ROOT / "datasets"
DEFAULT_RESULTS_DIR = EVAL_ROOT / "results"
LATEST_RESULT_FILENAME = "retrieval_benchmark_latest.json"

METHODS: tuple[RetrievalMethod, ...] = ("bm25", "dense", "hybrid", "reranked")


def load_corpus_and_queries(
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
) -> tuple[list[Publication], list[dict[str, Any]], dict[str, Any]]:
    corpus_path = datasets_dir / "hep_corpus.jsonl"
    queries_path = datasets_dir / "hep_queries.jsonl"
    manifest_path = datasets_dir / "manifest.json"
    if not corpus_path.exists() or not queries_path.exists():
        raise FileNotFoundError(
            f"Benchmark dataset files not found in '{datasets_dir}'. "
            "Run 'python -m infrascape.eval.dataset_builder' first."
        )

    corpus = [
        Publication.model_validate_json(line)
        for line in corpus_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    queries = [
        json.loads(line)
        for line in queries_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    manifest = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.exists()
        else {}
    )
    return corpus, queries, manifest


def _seed_eval_database(corpus: list[Publication]) -> Database:
    db = Database("sqlite:///:memory:")
    db.initialize()
    with db.connection() as conn:
        for pub in corpus:
            conn.execute(
                """
                INSERT INTO publications (
                    canonical_id, inspire_recid, arxiv_id, doi, openalex_id,
                    title, abstract, publication_year, publication_date,
                    document_type, citation_count, record_json, provenance_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pub.canonical_id,
                    pub.inspire_recid,
                    pub.arxiv_id,
                    pub.doi,
                    pub.openalex_id,
                    pub.title,
                    pub.abstract,
                    pub.publication_year,
                    pub.publication_date,
                    pub.document_type,
                    pub.citation_count,
                    pub.model_dump_json(),
                    "[]",
                ),
            )
        conn.commit()
    return db


async def run_retrieval_benchmark(
    *,
    datasets_dir: Path = DEFAULT_DATASETS_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    settings: Settings | None = None,
    encoder: EmbeddingProvider | None = None,
    reranker: CrossEncoderReranker | None = None,
) -> dict[str, Any]:
    """Execute BM25, Dense, Hybrid RRF, and Cross-Encoder Reranking over the exact same queries."""
    cfg = settings or get_settings()
    corpus, queries, manifest = load_corpus_and_queries(datasets_dir)
    db = _seed_eval_database(corpus)

    svc = RetrievalService(
        db=db,
        settings=cfg,
        encoder=encoder,
        reranker=reranker,
    )

    try:
        # Warm embedding index once so query latency measures query-time retrieval cleanly
        sync_res = await svc.vector_store.sync_embeddings(corpus, force_reembed=False)
        caps = svc.capabilities()

        per_method_queries: dict[RetrievalMethod, list[dict[str, Any]]] = {
            m: [] for m in METHODS
        }
        method_errors: dict[RetrievalMethod, list[str]] = {m: [] for m in METHODS}

        for qrec in queries:
            qid = str(qrec["query_id"])
            qtext = str(qrec["query"])
            relevance: dict[str, int] = {
                str(k): int(v) for k, v in dict(qrec["relevance"]).items()
            }
            req = RetrievalSearchRequest(q=qtext, page=1, page_size=10, top_n=None)
            compared = await svc.compare_methods(req)

            for method in METHODS:
                res = compared.results[method]
                ranked_ids = [item.publication.canonical_id for item in res.items]
                metrics = evaluate_ranking(ranked_ids, relevance)
                tel = res.telemetry

                if tel.warnings:
                    for w in tel.warnings:
                        if w not in method_errors[method]:
                            method_errors[method].append(w)

                per_method_queries[method].append(
                    {
                        "query_id": qid,
                        "query": qtext,
                        "status": tel.status,
                        "reranker_applied": tel.reranker_applied,
                        "reranker_status": tel.reranker_status,
                        "retrieval_latency_ms": float(tel.latency_ms),
                        "reranking_latency_ms": float(tel.rerank_latency_ms or 0.0),
                        "top_k_ids": ranked_ids[:5],
                        "metrics": metrics,
                    }
                )

        summary: dict[RetrievalMethod, dict[str, Any]] = {}
        for method in METHODS:
            rows = per_method_queries[method]
            n = max(1, len(rows))
            ret_latencies = [r["retrieval_latency_ms"] for r in rows]
            rr_latencies = [r["reranking_latency_ms"] for r in rows]
            applied_count = sum(1 for r in rows if r["reranker_applied"])

            summary[method] = {
                "query_count": len(rows),
                "recall_at_5": round(sum(r["metrics"]["recall_at_5"] for r in rows) / n, 4),
                "recall_at_10": round(sum(r["metrics"]["recall_at_10"] for r in rows) / n, 4),
                "precision_at_5": round(sum(r["metrics"]["precision_at_5"] for r in rows) / n, 4),
                "mrr": round(sum(r["metrics"]["mrr"] for r in rows) / n, 4),
                "ndcg_at_10": round(sum(r["metrics"]["ndcg_at_10"] for r in rows) / n, 4),
                "retrieval_latency_mean_ms": round(sum(ret_latencies) / n, 2),
                "retrieval_latency_p50_ms": round(percentile(ret_latencies, 50.0), 2),
                "retrieval_latency_p95_ms": round(percentile(ret_latencies, 95.0), 2),
                "reranking_latency_mean_ms": round(sum(rr_latencies) / n, 2),
                "reranking_latency_p95_ms": round(percentile(rr_latencies, 95.0), 2),
                "reranker_applied_queries": applied_count,
                "warnings": method_errors[method],
            }

        executed_at = datetime.now(UTC).isoformat()
        report: dict[str, Any] = {
            "status": "EXECUTED",
            "executed_at": executed_at,
            "dataset": {
                "name": manifest.get("dataset_name", "infrascape_hep_retrieval_v1"),
                "version": manifest.get("dataset_version", "unknown"),
                "primary_source": manifest.get("primary_source", "INSPIRE-HEP API"),
                "corpus_size": len(corpus),
                "query_count": len(queries),
            },
            "configuration": {
                "embedding_model": svc.encoder.model_name,
                "embedding_model_version": svc.encoder.model_version,
                "embedding_dimensions": sync_res.dimensions,
                "embedding_batch_size": svc.encoder.batch_size,
                "embedding_sync_latency_ms": sync_res.latency_ms,
                "vector_backend": caps.vector_backend,
                "sqlite_vec_available": caps.sqlite_vec_available,
                "sqlite_vec_version": caps.sqlite_vec_version,
                "rrf_k": cfg.rrf_k,
                "reranker_model": svc.reranker.model_name,
                "reranker_top_n": cfg.reranker_top_n,
            },
            "summary": summary,
            "per_query": per_method_queries,
        }

        results_dir.mkdir(parents=True, exist_ok=True)
        latest_path = results_dir / LATEST_RESULT_FILENAME
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        archive_path = results_dir / f"retrieval_benchmark_{stamp}.json"
        serialized = json.dumps(report, indent=2)
        latest_path.write_text(serialized, encoding="utf-8")
        archive_path.write_text(serialized, encoding="utf-8")
        return report
    finally:
        db.close()


def main() -> None:
    report = asyncio.run(run_retrieval_benchmark())
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
