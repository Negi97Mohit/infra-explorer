"""FastAPI routes for intelligent scientific retrieval (BM25, Dense, RRF, Cross-Encoder)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request

from infrascape.models import (
    IndexSyncRequest,
    IndexSyncResponse,
    RetrievalCapabilitiesResponse,
    RetrievalCompareResponse,
    RetrievalSearchRequest,
    RetrievalSearchResponse,
)
from infrascape.services.retrieval.service import RetrievalService

router = APIRouter(prefix="/api/search", tags=["intelligent-retrieval"])


def get_retrieval_service(request: Request) -> RetrievalService:
    svc = getattr(request.app.state, "retrieval", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Retrieval service not initialized")
    return svc


RetrievalDep = Annotated[RetrievalService, Depends(get_retrieval_service)]


async def _execute_timed(
    service: RetrievalService,
    coro,  # type: ignore[no-untyped-def]
    *,
    timeout_seconds: float | None = None,
):
    try:
        return await service.run_with_timeout(coro, timeout_seconds=timeout_seconds)
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Retrieval operation timed out.",
        ) from exc


@router.get("/capabilities", response_model=RetrievalCapabilitiesResponse)
async def get_search_capabilities(service: RetrievalDep) -> RetrievalCapabilitiesResponse:
    """Return active retrieval models, vector storage backend, and corpus indexing counts."""
    return service.capabilities()


@router.post("/index", response_model=IndexSyncResponse)
async def sync_retrieval_index(
    body: IndexSyncRequest,
    service: RetrievalDep,
) -> IndexSyncResponse:
    """Incrementally embed newly ingested or modified publications in SQLite."""
    index_timeout = max(300.0, service.settings.retrieval_timeout_seconds)
    return await _execute_timed(
        service,
        service.sync_index(body),
        timeout_seconds=index_timeout,
    )


@router.post("/lexical", response_model=RetrievalSearchResponse)
async def search_lexical(
    body: RetrievalSearchRequest,
    service: RetrievalDep,
) -> RetrievalSearchResponse:
    """Run scientific BM25 lexical retrieval over stored (or freshly hydrated) publications."""
    return await _execute_timed(service, service.search_lexical(body))


@router.post("/semantic", response_model=RetrievalSearchResponse)
async def search_semantic(
    body: RetrievalSearchRequest,
    service: RetrievalDep,
) -> RetrievalSearchResponse:
    """Run dense vector semantic retrieval using normalized publication embeddings."""
    return await _execute_timed(service, service.search_semantic(body))


@router.post("/hybrid", response_model=RetrievalSearchResponse)
async def search_hybrid(
    body: RetrievalSearchRequest,
    service: RetrievalDep,
) -> RetrievalSearchResponse:
    """Combine BM25 and dense vector retrieval via Reciprocal Rank Fusion (RRF)."""
    return await _execute_timed(service, service.search_hybrid(body))


@router.post("/reranked", response_model=RetrievalSearchResponse)
async def search_reranked(
    body: RetrievalSearchRequest,
    service: RetrievalDep,
) -> RetrievalSearchResponse:
    """Rerank top-N hybrid RRF candidates with a lazy CPU cross-encoder."""
    return await _execute_timed(service, service.search_reranked(body))


@router.post("/compare", response_model=RetrievalCompareResponse)
async def compare_retrieval_methods(
    body: RetrievalSearchRequest,
    service: RetrievalDep,
) -> RetrievalCompareResponse:
    """Run BM25, dense, hybrid RRF, and reranked retrieval side-by-side on the same corpus."""
    return await _execute_timed(service, service.compare_methods(body))
