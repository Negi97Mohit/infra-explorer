"""Unified retrieval orchestration service for BM25, dense, hybrid RRF, and reranking."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

import httpx
import structlog

from infrascape.config import Settings
from infrascape.db import Database
from infrascape.models import (
    IndexSyncRequest,
    IndexSyncResponse,
    ProviderExecutionStatus,
    Publication,
    RankedPublication,
    RetrievalCapabilitiesResponse,
    RetrievalCompareResponse,
    RetrievalSearchRequest,
    RetrievalSearchResponse,
    RetrievalStatusDetail,
    SearchFilters,
)
from infrascape.providers.http import ProviderError
from infrascape.services.retrieval.bm25 import BM25Retriever
from infrascape.services.retrieval.embeddings import EmbeddingProvider, ModelUnavailableError
from infrascape.services.retrieval.filtering import matches_retrieval_filters
from infrascape.services.retrieval.hybrid import HybridRRFRetriever
from infrascape.services.retrieval.reranker import CrossEncoderReranker
from infrascape.services.retrieval.vector_store import EmbeddingSyncStats, SQLiteVectorStore

if TYPE_CHECKING:
    from infrascape.services.literature import LiteratureService

logger = structlog.get_logger(__name__)


def _paginate(
    items: list[RankedPublication],
    *,
    page: int,
    page_size: int,
) -> list[RankedPublication]:
    start = (page - 1) * page_size
    end = start + page_size
    return items[start:end]


class RetrievalService:
    """Orchestrates lexical, dense, hybrid RRF, and cross-encoder retrieval over stored publications."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        *,
        literature: LiteratureService | None = None,
        encoder: EmbeddingProvider | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.literature = literature
        self.bm25 = BM25Retriever()
        self.encoder = encoder or EmbeddingProvider(
            settings.embedding_model,
            batch_size=settings.embedding_batch_size,
            allow_download=settings.retrieval_allow_model_download,
        )
        self.vector_store = SQLiteVectorStore(
            db,
            self.encoder,
            vector_backend=settings.vector_backend,
        )
        self.hybrid = HybridRRFRetriever(default_k=settings.rrf_k)
        self.reranker = reranker or CrossEncoderReranker(
            settings.reranker_model,
            allow_download=settings.retrieval_allow_model_download,
            default_top_n=settings.reranker_top_n,
        )

    def load_stored_publications(self) -> list[Publication]:
        """Load all normalized Publication records persisted in SQLite."""
        with self.db.connection() as conn:
            rows = conn.execute(
                """
                SELECT record_json
                FROM publications
                ORDER BY citation_count DESC, updated_at DESC, canonical_id ASC
                """
            ).fetchall()
        pubs: list[Publication] = []
        for r in rows:
            pubs.append(Publication.model_validate_json(r["record_json"]))
        return pubs

    async def _prepare_corpus(
        self,
        req: RetrievalSearchRequest,
    ) -> tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]]:
        providers: list[ProviderExecutionStatus] = []
        warnings: list[str] = []

        if req.hydrate_live and self.literature is not None:
            try:
                live_res = await self.literature.search(
                    SearchFilters(
                        q=req.q.strip(),
                        author=req.author,
                        collaboration=req.collaboration,
                        year_from=req.year_from,
                        year_to=req.year_to,
                        document_type=req.document_type,
                        min_citations=req.min_citations,
                        topic=req.topic,
                        sources=req.sources or ["inspire", "arxiv", "openalex", "crossref"],
                        page=1,
                        page_size=20,
                    )
                )
                providers = live_res.providers
                for p in providers:
                    if p.status == "error":
                        warnings.append(f"Live hydration provider {p.provider} failed: {p.error}")
            except (ProviderError, httpx.HTTPError, ValueError) as exc:
                logger.warning("retrieval.live_hydration_failed", error=str(exc))
                warnings.append(f"Live hydration failed: {exc}")

        all_pubs = self.load_stored_publications()
        filtered = [p for p in all_pubs if matches_retrieval_filters(p, req)]
        return all_pubs, filtered, providers, warnings

    def _record_history(self, req: RetrievalSearchRequest, mode: str, total: int) -> None:
        self.db.record_search_history(
            req.q,
            f"retrieval:{mode}",
            req.model_dump(exclude={"q", "hydrate_live"}, exclude_none=True),
            total,
        )

    async def search_lexical(
        self,
        req: RetrievalSearchRequest,
        *,
        corpus_state: tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]]
        | None = None,
        record_history: bool = True,
    ) -> RetrievalSearchResponse:
        t0 = time.perf_counter()
        all_pubs, filtered, providers, warnings = corpus_state or await self._prepare_corpus(req)

        bm25_t0 = time.perf_counter()
        ranked = self.bm25.search(filtered, req.q, top_k=req.top_n)
        bm25_ms = int((time.perf_counter() - bm25_t0) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)

        embedded_cnt, _, _, _ = self.vector_store.get_embedding_summary()
        page_items = _paginate(ranked, page=req.page, page_size=req.page_size)
        if record_history:
            self._record_history(req, "bm25", len(ranked))

        logger.info(
            "retrieval.search",
            method="bm25",
            corpus_size=len(all_pubs),
            filtered_size=len(filtered),
            result_count=len(ranked),
            latency_ms=total_ms,
        )
        return RetrievalSearchResponse(
            query=req.q.strip(),
            method="bm25",
            total=len(ranked),
            page=req.page,
            page_size=req.page_size,
            items=page_items,
            telemetry=RetrievalStatusDetail(
                method="bm25",
                status="degraded" if warnings and not ranked else "ok",
                latency_ms=total_ms,
                bm25_latency_ms=bm25_ms,
                corpus_size=len(all_pubs),
                filtered_corpus_size=len(filtered),
                embedded_count=embedded_cnt,
                rrf_k=req.rrf_k or self.settings.rrf_k,
                reranker_applied=False,
                reranker_status="skipped",
                vector_backend=self.vector_store.active_backend_name(),
                warnings=warnings,
                providers=providers,
            ),
        )

    async def search_semantic(
        self,
        req: RetrievalSearchRequest,
        *,
        corpus_state: tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]]
        | None = None,
        record_history: bool = True,
    ) -> RetrievalSearchResponse:
        t0 = time.perf_counter()
        all_pubs, filtered, providers, warnings = corpus_state or await self._prepare_corpus(req)
        warnings = list(warnings)

        dense_t0 = time.perf_counter()
        ranked: list[RankedPublication] = []
        sync_stats: EmbeddingSyncStats | None = None
        emb_error: str | None = None
        status: str = "ok"

        try:
            ranked, sync_stats = await self.vector_store.search(
                filtered,
                req.q,
                top_k=req.top_n,
                sync_missing=True,
                max_to_embed=self.settings.inline_embed_limit,
            )
            if sync_stats.missing_abstracts > 0:
                warnings.append(
                    f"{sync_stats.missing_abstracts} publication(s) lacked abstracts and were embedded from title/metadata."
                )
            if sync_stats.pending_unembedded > 0:
                warnings.append(
                    f"Embedded {sync_stats.newly_embedded} publication(s) inline; "
                    f"{sync_stats.pending_unembedded} older record(s) still await POST /api/search/index."
                )
        except ModelUnavailableError as exc:
            emb_error = str(exc)
            status = "unavailable"
            warnings.append(f"Dense retrieval unavailable: {emb_error}")
        except Exception as exc:
            emb_error = f"{type(exc).__name__}: {exc}"
            status = "error"
            warnings.append(f"Dense retrieval failed: {emb_error}")
            logger.exception("retrieval.dense_failed", error=emb_error)

        dense_ms = int((time.perf_counter() - dense_t0) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)
        embedded_cnt = sync_stats.embedded_total if sync_stats else self.vector_store.get_embedding_summary()[0]

        page_items = _paginate(ranked, page=req.page, page_size=req.page_size)
        if record_history:
            self._record_history(req, "dense", len(ranked))

        logger.info(
            "retrieval.search",
            method="dense",
            status=status,
            corpus_size=len(all_pubs),
            filtered_size=len(filtered),
            result_count=len(ranked),
            latency_ms=total_ms,
        )
        return RetrievalSearchResponse(
            query=req.q.strip(),
            method="dense",
            total=len(ranked),
            page=req.page,
            page_size=req.page_size,
            items=page_items,
            telemetry=RetrievalStatusDetail(
                method="dense",
                status=status,  # type: ignore[arg-type]
                latency_ms=total_ms,
                dense_latency_ms=dense_ms,
                corpus_size=len(all_pubs),
                filtered_corpus_size=len(filtered),
                embedded_count=embedded_cnt,
                newly_embedded_count=sync_stats.newly_embedded if sync_stats else 0,
                pending_unembedded_count=sync_stats.pending_unembedded if sync_stats else 0,
                rrf_k=req.rrf_k or self.settings.rrf_k,
                reranker_applied=False,
                reranker_status="skipped",
                embedding_model=self.encoder.model_name,
                embedding_error=emb_error,
                vector_backend=self.vector_store.active_backend_name(),
                warnings=warnings,
                providers=providers,
            ),
        )

    async def _run_hybrid_internal(
        self,
        req: RetrievalSearchRequest,
        *,
        corpus_state: tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]],
        sync_missing: bool = True,
    ) -> tuple[
        list[RankedPublication],
        RetrievalStatusDetail,
    ]:
        t0 = time.perf_counter()
        all_pubs, filtered, providers, base_warnings = corpus_state
        warnings = list(base_warnings)
        rrf_k = req.rrf_k or self.settings.rrf_k

        # Compute BM25 lexical candidates
        bm25_t0 = time.perf_counter()
        bm25_error: str | None = None
        try:
            bm25_results = self.bm25.search(filtered, req.q, top_k=None)
        except (ValueError, RuntimeError) as exc:
            bm25_results = []
            bm25_error = f"{type(exc).__name__}: {exc}"
            warnings.append(f"BM25 branch failed: {bm25_error}")
        bm25_ms = int((time.perf_counter() - bm25_t0) * 1000)

        # Compute Dense semantic candidates
        dense_t0 = time.perf_counter()
        dense_results: list[RankedPublication] = []
        sync_stats: EmbeddingSyncStats | None = None
        emb_error: str | None = None
        try:
            dense_results, sync_stats = await self.vector_store.search(
                filtered,
                req.q,
                top_k=None,
                sync_missing=sync_missing,
                max_to_embed=self.settings.inline_embed_limit,
            )
            if sync_stats.missing_abstracts > 0:
                warnings.append(
                    f"{sync_stats.missing_abstracts} publication(s) lacked abstracts and were embedded from title/metadata."
                )
            if sync_stats.pending_unembedded > 0:
                warnings.append(
                    f"Embedded {sync_stats.newly_embedded} publication(s) inline; "
                    f"{sync_stats.pending_unembedded} older record(s) still await POST /api/search/index."
                )
        except ModelUnavailableError as exc:
            emb_error = str(exc)
            warnings.append(f"Dense branch unavailable (using BM25 fallback in RRF): {emb_error}")
        except Exception as exc:
            emb_error = f"{type(exc).__name__}: {exc}"
            warnings.append(f"Dense branch failed (using BM25 fallback in RRF): {emb_error}")
            logger.exception("retrieval.hybrid_dense_failed", error=emb_error)
        dense_ms = int((time.perf_counter() - dense_t0) * 1000)

        fusion_t0 = time.perf_counter()
        fused = self.hybrid.fuse(
            bm25_results,
            dense_results,
            k=rrf_k,
            top_n=req.top_n,
        )
        fusion_ms = int((time.perf_counter() - fusion_t0) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)
        embedded_cnt = sync_stats.embedded_total if sync_stats else self.vector_store.get_embedding_summary()[0]

        status: str = "ok"
        if bm25_error and emb_error:
            status = "error"
        elif bm25_error or emb_error:
            status = "degraded"

        telemetry = RetrievalStatusDetail(
            method="hybrid",
            status=status,  # type: ignore[arg-type]
            latency_ms=total_ms,
            bm25_latency_ms=bm25_ms,
            dense_latency_ms=dense_ms,
            fusion_latency_ms=fusion_ms,
            corpus_size=len(all_pubs),
            filtered_corpus_size=len(filtered),
            embedded_count=embedded_cnt,
            newly_embedded_count=sync_stats.newly_embedded if sync_stats else 0,
            pending_unembedded_count=sync_stats.pending_unembedded if sync_stats else 0,
            rrf_k=rrf_k,
            reranker_applied=False,
            reranker_status="skipped",
            embedding_model=self.encoder.model_name,
            embedding_error=emb_error,
            vector_backend=self.vector_store.active_backend_name(),
            warnings=warnings,
            providers=providers,
        )
        return fused, telemetry

    async def search_hybrid(
        self,
        req: RetrievalSearchRequest,
        *,
        corpus_state: tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]]
        | None = None,
        record_history: bool = True,
        sync_missing: bool = True,
    ) -> RetrievalSearchResponse:
        state = corpus_state or await self._prepare_corpus(req)
        fused, telemetry = await self._run_hybrid_internal(
            req, corpus_state=state, sync_missing=sync_missing
        )
        page_items = _paginate(fused, page=req.page, page_size=req.page_size)
        if record_history:
            self._record_history(req, "hybrid", len(fused))
        logger.info(
            "retrieval.search",
            method="hybrid",
            status=telemetry.status,
            corpus_size=telemetry.corpus_size,
            result_count=len(fused),
            latency_ms=telemetry.latency_ms,
        )
        return RetrievalSearchResponse(
            query=req.q.strip(),
            method="hybrid",
            total=len(fused),
            page=req.page,
            page_size=req.page_size,
            items=page_items,
            telemetry=telemetry,
        )

    async def search_reranked(
        self,
        req: RetrievalSearchRequest,
        *,
        corpus_state: tuple[list[Publication], list[Publication], list[ProviderExecutionStatus], list[str]]
        | None = None,
        record_history: bool = True,
        sync_missing: bool = True,
    ) -> RetrievalSearchResponse:
        t0 = time.perf_counter()
        state = corpus_state or await self._prepare_corpus(req)
        # Retrieve hybrid candidates first (without over-truncating below rerank candidate budget)
        top_n = req.top_n or self.settings.reranker_top_n
        hybrid_req = req.model_copy(update={"top_n": max(top_n, req.page * req.page_size)})
        fused, hybrid_tel = await self._run_hybrid_internal(
            hybrid_req, corpus_state=state, sync_missing=sync_missing
        )

        rerank_t0 = time.perf_counter()
        outcome = await self.reranker.rerank(fused, req.q, top_n=top_n)
        rerank_ms = int((time.perf_counter() - rerank_t0) * 1000)
        total_ms = int((time.perf_counter() - t0) * 1000)

        warnings = list(hybrid_tel.warnings)
        status = hybrid_tel.status
        if not outcome.applied and outcome.error:
            warnings.append(f"Cross-encoder reranking unavailable ({outcome.status}): {outcome.error}")
            if status == "ok":
                status = "degraded"

        final_items = outcome.items[: req.top_n] if req.top_n else outcome.items
        page_items = _paginate(final_items, page=req.page, page_size=req.page_size)
        if record_history:
            self._record_history(req, "reranked", len(final_items))

        logger.info(
            "retrieval.search",
            method="reranked",
            status=status,
            reranker_applied=outcome.applied,
            reranker_status=outcome.status,
            corpus_size=hybrid_tel.corpus_size,
            result_count=len(final_items),
            latency_ms=total_ms,
        )

        telemetry = hybrid_tel.model_copy(
            update={
                "method": "reranked",
                "status": status,
                "latency_ms": total_ms,
                "rerank_latency_ms": rerank_ms,
                "reranker_applied": outcome.applied,
                "reranker_status": outcome.status,
                "reranker_model": self.reranker.model_name,
                "reranker_error": outcome.error,
                "warnings": warnings,
            }
        )
        return RetrievalSearchResponse(
            query=req.q.strip(),
            method="reranked",
            total=len(final_items),
            page=req.page,
            page_size=req.page_size,
            items=page_items,
            telemetry=telemetry,
        )

    async def compare_methods(self, req: RetrievalSearchRequest) -> RetrievalCompareResponse:
        """Run BM25, dense, hybrid RRF, and cross-encoder reranking over the exact same corpus."""
        corpus_state = await self._prepare_corpus(req)
        bm25_res = await self.search_lexical(
            req, corpus_state=corpus_state, record_history=False
        )
        dense_res = await self.search_semantic(
            req, corpus_state=corpus_state, record_history=False
        )
        hybrid_res = await self.search_hybrid(
            req, corpus_state=corpus_state, record_history=False, sync_missing=False
        )
        reranked_res = await self.search_reranked(
            req, corpus_state=corpus_state, record_history=False, sync_missing=False
        )
        self._record_history(req, "compare", reranked_res.total)
        return RetrievalCompareResponse(
            query=req.q.strip(),
            corpus_size=len(corpus_state[0]),
            results={
                "bm25": bm25_res,
                "dense": dense_res,
                "hybrid": hybrid_res,
                "reranked": reranked_res,
            },
        )

    async def sync_index(self, req: IndexSyncRequest) -> IndexSyncResponse:
        if req.q and req.q.strip() and self.literature is not None:
            await self.literature.search(
                SearchFilters(
                    q=req.q.strip(),
                    sources=req.sources or ["inspire", "arxiv", "openalex", "crossref"],
                    page=1,
                    page_size=req.page_size,
                )
            )
        pubs = self.load_stored_publications()
        try:
            stats = await self.vector_store.sync_embeddings(
                pubs,
                force_reembed=req.force_reembed,
                max_to_embed=req.limit,
            )
            return IndexSyncResponse(
                corpus_size=stats.corpus_size,
                embedded_total=stats.embedded_total,
                newly_embedded=stats.newly_embedded,
                skipped_unchanged=stats.skipped_unchanged,
                pending_unembedded=stats.pending_unembedded,
                missing_abstracts=stats.missing_abstracts,
                model_name=self.encoder.model_name,
                model_version=self.encoder.model_version,
                dimensions=stats.dimensions,
                vector_backend=stats.vector_backend,
                latency_ms=stats.latency_ms,
            )
        except ModelUnavailableError as exc:
            active_cnt, active_dim, _, _ = self.vector_store.get_embedding_summary()
            return IndexSyncResponse(
                corpus_size=len(pubs),
                embedded_total=active_cnt,
                newly_embedded=0,
                skipped_unchanged=0,
                missing_abstracts=sum(
                    1 for p in pubs if not (p.abstract and p.abstract.strip())
                ),
                model_name=self.encoder.model_name,
                model_version=self.encoder.model_version,
                dimensions=active_dim or 0,
                vector_backend=self.vector_store.active_backend_name(),
                latency_ms=0,
                embedding_error=str(exc),
            )

    def capabilities(self) -> RetrievalCapabilitiesResponse:
        with self.db.connection() as conn:
            row = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN abstract IS NOT NULL AND TRIM(abstract) != '' THEN 1 ELSE 0 END) AS with_abs
                FROM publications
                """
            ).fetchone()
        corpus_size = int(row["total"]) if row and row["total"] is not None else 0
        with_abs = int(row["with_abs"]) if row and row["with_abs"] is not None else 0
        embedded_cnt, dims, last_at, models_stored = self.vector_store.get_embedding_summary()

        return RetrievalCapabilitiesResponse(
            corpus_size=corpus_size,
            publications_with_abstract=with_abs,
            embedded_count=embedded_cnt,
            sqlite_vec_available=self.db.sqlite_vec_available,
            sqlite_vec_version=self.db.sqlite_vec_version,
            vector_backend=self.vector_store.active_backend_name(),
            embedding_model=self.encoder.model_name,
            embedding_model_loaded=self.encoder.is_loaded,
            embedding_dimensions=dims,
            embedding_batch_size=self.encoder.batch_size,
            reranker_model=self.reranker.model_name,
            reranker_model_loaded=self.reranker.is_loaded,
            reranker_top_n=self.reranker.default_top_n,
            rrf_k=self.hybrid.default_k,
            last_indexed_at=last_at,
            models_stored=models_stored,
        )

    async def run_with_timeout(self, coro, *, timeout_seconds: float | None = None):  # type: ignore[no-untyped-def]
        return await asyncio.wait_for(
            coro,
            timeout=timeout_seconds
            if timeout_seconds is not None
            else self.settings.retrieval_timeout_seconds,
        )
