"""Scientific literature discovery, profile, citation, and provider-status routes."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from infrascape.models import (
    AuthorProfile,
    CollaborationProfile,
    InstitutionProfile,
    PaginatedPublications,
    ProviderEndpointCheck,
    ProviderName,
    Publication,
    ReferencesResponse,
    SavedPublicationEntry,
    SearchFilters,
    SearchHistoryEntry,
    SearchResponse,
)
from infrascape.providers.http import ProviderError
from infrascape.services.literature import LiteratureService

router = APIRouter(prefix="/api", tags=["scientific-discovery"])


def get_literature_service(request: Request) -> LiteratureService:
    svc = getattr(request.app.state, "literature", None)
    if svc is None:
        raise HTTPException(status_code=503, detail="Literature service not initialized")
    return svc


ServiceDep = Annotated[LiteratureService, Depends(get_literature_service)]


class SavePublicationBody(BaseModel):
    canonical_id: str
    notes: str = ""
    tags: list[str] = Field(default_factory=list)


class CollaborationDetailResponse(BaseModel):
    profile: CollaborationProfile
    publications: PaginatedPublications


def _handle_provider_error(exc: ProviderError) -> HTTPException:
    code = exc.status_code if exc.status_code in {400, 404, 429, 502, 503, 504} else 502
    return HTTPException(
        status_code=code,
        detail={"provider": exc.provider, "message": exc.message},
    )


@router.get("/providers/status", response_model=list[ProviderEndpointCheck])
async def providers_status(service: ServiceDep) -> list[ProviderEndpointCheck]:
    """Check health, latency, and cache state of INSPIRE-HEP, arXiv, OpenAlex, and Crossref."""
    return await service.check_providers_health()


@router.get("/search", response_model=SearchResponse)
async def search_publications(
    service: ServiceDep,
    q: str = "",
    title: str | None = None,
    author: str | None = None,
    abstract: str | None = None,
    doi: str | None = None,
    arxiv_id: str | None = None,
    inspire_id: str | None = None,
    institution: str | None = None,
    collaboration: str | None = None,
    year_from: Annotated[int | None, Query(ge=1800, le=2100)] = None,
    year_to: Annotated[int | None, Query(ge=1800, le=2100)] = None,
    document_type: str | None = None,
    min_citations: Annotated[int | None, Query(ge=0)] = None,
    topic: str | None = None,
    sources: Annotated[list[ProviderName] | None, Query()] = None,
    sort: Literal["relevance", "date", "citations"] = "relevance",
    page: Annotated[int, Query(ge=1, le=200)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchResponse:
    """Traditional and advanced multi-source scientific literature search."""
    filters = SearchFilters(
        q=q,
        title=title,
        author=author,
        abstract=abstract,
        doi=doi,
        arxiv_id=arxiv_id,
        inspire_id=inspire_id,
        institution=institution,
        collaboration=collaboration,
        year_from=year_from,
        year_to=year_to,
        document_type=document_type,
        min_citations=min_citations,
        topic=topic,
        sources=sources or ["inspire", "arxiv", "openalex", "crossref"],
        sort=sort,
        page=page,
        page_size=page_size,
    )
    return await service.search(filters)


@router.get("/publications/lookup", response_model=Publication)
async def lookup_publication(
    service: ServiceDep,
    id: Annotated[str, Query(min_length=1, description="Canonical ID, INSPIRE recid, arXiv ID, or DOI")],
    enrich: bool = True,
) -> Publication:
    """Fetch normalized publication metadata by any identifier (safe for slashes in DOIs)."""
    try:
        return await service.get_publication(id, enrich=enrich)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/references", response_model=ReferencesResponse)
async def lookup_references(
    service: ServiceDep,
    id: Annotated[str, Query(min_length=1)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ReferencesResponse:
    try:
        return await service.get_references(id, page=page, page_size=page_size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/citations", response_model=PaginatedPublications)
async def lookup_citations(
    service: ServiceDep,
    id: Annotated[str, Query(min_length=1)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedPublications:
    try:
        return await service.get_citations(id, page=page, page_size=page_size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/related", response_model=PaginatedPublications)
async def lookup_related(
    service: ServiceDep,
    id: Annotated[str, Query(min_length=1)],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> PaginatedPublications:
    try:
        return await service.get_related_papers(id, limit=limit)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/{canonical_id}", response_model=Publication)
async def get_publication_by_path(
    canonical_id: str,
    service: ServiceDep,
    enrich: bool = True,
) -> Publication:
    try:
        return await service.get_publication(canonical_id, enrich=enrich)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/{canonical_id}/references", response_model=ReferencesResponse)
async def get_publication_references(
    canonical_id: str,
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ReferencesResponse:
    try:
        return await service.get_references(canonical_id, page=page, page_size=page_size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/{canonical_id}/citations", response_model=PaginatedPublications)
async def get_publication_citations(
    canonical_id: str,
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedPublications:
    try:
        return await service.get_citations(canonical_id, page=page, page_size=page_size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/publications/{canonical_id}/related", response_model=PaginatedPublications)
async def get_publication_related(
    canonical_id: str,
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> PaginatedPublications:
    try:
        return await service.get_related_papers(canonical_id, limit=limit)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/authors/search", response_model=list[AuthorProfile])
async def search_authors(
    service: ServiceDep,
    q: Annotated[str, Query(min_length=1)],
    size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[AuthorProfile]:
    try:
        return await service.search_authors(q, size=size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/authors/{author_id}", response_model=AuthorProfile)
async def get_author_profile(
    author_id: str,
    service: ServiceDep,
) -> AuthorProfile:
    try:
        return await service.get_author(author_id)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/authors/{author_id}/publications", response_model=PaginatedPublications)
async def get_author_publications(
    author_id: str,
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedPublications:
    try:
        return await service.get_author_publications(author_id, page=page, page_size=page_size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/institutions/search", response_model=list[InstitutionProfile])
async def search_institutions(
    service: ServiceDep,
    q: str = "",
    size: Annotated[int, Query(ge=1, le=50)] = 10,
) -> list[InstitutionProfile]:
    try:
        return await service.search_institutions(q, size=size)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/institutions/{institution_id}", response_model=InstitutionProfile)
async def get_institution_profile(
    institution_id: str,
    service: ServiceDep,
) -> InstitutionProfile:
    try:
        return await service.get_institution(institution_id)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/institutions/{institution_id}/publications", response_model=PaginatedPublications)
async def get_institution_publications(
    institution_id: str,
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> PaginatedPublications:
    try:
        return await service.get_institution_publications(
            institution_id, page=page, page_size=page_size
        )
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/collaborations/{name}", response_model=CollaborationDetailResponse)
async def get_collaboration_profile(
    name: str,
    service: ServiceDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> CollaborationDetailResponse:
    try:
        profile, pubs = await service.get_collaboration(name, page=page, page_size=page_size)
        return CollaborationDetailResponse(profile=profile, publications=pubs)
    except ProviderError as exc:
        raise _handle_provider_error(exc) from exc


@router.get("/saved", response_model=list[SavedPublicationEntry])
async def list_saved(service: ServiceDep) -> list[SavedPublicationEntry]:
    return service.list_saved_publications()


@router.post("/saved", response_model=dict[str, str])
async def save_publication(
    body: SavePublicationBody,
    service: ServiceDep,
) -> dict[str, str]:
    service.save_publication(body.canonical_id, notes=body.notes, tags=body.tags)
    return {"status": "saved", "canonical_id": body.canonical_id}


@router.delete("/saved/{canonical_id}", response_model=dict[str, str])
async def delete_saved(
    canonical_id: str,
    service: ServiceDep,
) -> dict[str, str]:
    service.delete_saved_publication(canonical_id)
    return {"status": "deleted", "canonical_id": canonical_id}


@router.get("/history", response_model=list[SearchHistoryEntry])
async def list_history(
    service: ServiceDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> list[SearchHistoryEntry]:
    return service.list_search_history(limit=limit)
