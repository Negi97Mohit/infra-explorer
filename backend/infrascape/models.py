"""Canonical scientific domain models for INFRASCAPE."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

ProviderName = Literal["inspire", "arxiv", "openalex", "crossref"]


class SourceAttribution(BaseModel):
    """Links a normalized entity back to its upstream provider record."""

    provider: ProviderName
    source_id: str
    url: str
    retrieved_at: str


class ProvenanceCandidate(BaseModel):
    """One provider's value for a canonical field."""

    provider: ProviderName
    source_id: str
    url: str
    value: str


class FieldProvenance(BaseModel):
    """Tracks which provider supplied a canonical field and any alternatives."""

    field: str
    selected_from: ProviderName
    candidates: list[ProvenanceCandidate] = Field(default_factory=list)


class FieldConflict(BaseModel):
    """Explicitly surfaces provider disagreements instead of silently dropping them."""

    field: str
    values: list[ProvenanceCandidate]
    resolution: str


class InstitutionRef(BaseModel):
    """Lightweight institution reference attached to publications or authors."""

    name: str
    canonical_id: str | None = None
    inspire_recid: str | None = None
    ror: str | None = None
    openalex_id: str | None = None
    country: str | None = None
    country_code: str | None = None


class AuthorRef(BaseModel):
    """Normalized author entry with cross-catalogue identifiers."""

    name: str
    author_id: str | None = None
    inspire_bai: str | None = None
    inspire_recid: str | None = None
    orcid: str | None = None
    openalex_id: str | None = None
    affiliations: list[str] = Field(default_factory=list)
    institutions: list[InstitutionRef] = Field(default_factory=list)


class ReferenceItem(BaseModel):
    """A cited reference extracted from a publication."""

    canonical_id: str | None = None
    inspire_recid: str | None = None
    arxiv_id: str | None = None
    doi: str | None = None
    openalex_id: str | None = None
    title: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    raw_label: str | None = None
    source_provider: ProviderName


class Publication(BaseModel):
    """Canonical normalized publication aggregated across scientific catalogues."""

    canonical_id: str
    inspire_recid: str | None = None
    arxiv_id: str | None = None
    arxiv_version: str | None = None
    doi: str | None = None
    openalex_id: str | None = None

    title: str
    abstract: str | None = None
    authors: list[AuthorRef] = Field(default_factory=list)
    collaborations: list[str] = Field(default_factory=list)
    institutions: list[InstitutionRef] = Field(default_factory=list)

    publication_year: int | None = None
    publication_date: str | None = None
    document_type: str | None = None
    journal: str | None = None
    volume: str | None = None
    pages: str | None = None
    publisher: str | None = None

    citation_count: int = 0
    citation_count_without_self_citations: int | None = None
    reference_count: int = 0
    references: list[ReferenceItem] = Field(default_factory=list)

    topics: list[str] = Field(default_factory=list)
    primary_category: str | None = None
    open_access: bool = False
    pdf_url: str | None = None
    urls: list[str] = Field(default_factory=list)

    sources: list[SourceAttribution] = Field(default_factory=list)
    field_provenance: list[FieldProvenance] = Field(default_factory=list)
    conflicts: list[FieldConflict] = Field(default_factory=list)
    deduplication_notes: list[str] = Field(default_factory=list)


class PublicationSummary(BaseModel):
    """Compact publication representation for search results and profile lists."""

    canonical_id: str
    inspire_recid: str | None = None
    arxiv_id: str | None = None
    doi: str | None = None
    openalex_id: str | None = None
    title: str
    abstract: str | None = None
    authors: list[AuthorRef] = Field(default_factory=list)
    collaborations: list[str] = Field(default_factory=list)
    publication_year: int | None = None
    publication_date: str | None = None
    document_type: str | None = None
    journal: str | None = None
    citation_count: int = 0
    topics: list[str] = Field(default_factory=list)
    open_access: bool = False
    pdf_url: str | None = None
    sources: list[SourceAttribution] = Field(default_factory=list)


class AuthorProfile(BaseModel):
    """Normalized author profile resolved from INSPIRE Authors and/or OpenAlex."""

    author_id: str
    name: str
    inspire_bai: str | None = None
    inspire_recid: str | None = None
    orcid: str | None = None
    openalex_id: str | None = None
    affiliations: list[InstitutionRef] = Field(default_factory=list)
    research_areas: list[str] = Field(default_factory=list)
    works_count: int | None = None
    cited_by_count: int | None = None
    sources: list[SourceAttribution] = Field(default_factory=list)


class InstitutionProfile(BaseModel):
    """Normalized research institution profile."""

    institution_id: str
    name: str
    legacy_name: str | None = None
    inspire_recid: str | None = None
    ror: str | None = None
    openalex_id: str | None = None
    country: str | None = None
    country_code: str | None = None
    city: str | None = None
    urls: list[str] = Field(default_factory=list)
    works_count: int | None = None
    cited_by_count: int | None = None
    sources: list[SourceAttribution] = Field(default_factory=list)


class CollaborationProfile(BaseModel):
    """Normalized HEP experiment or scientific collaboration profile."""

    name: str
    inspire_recid: str | None = None
    long_name: str | None = None
    description: str | None = None
    accelerator: str | None = None
    experiment: str | None = None
    urls: list[str] = Field(default_factory=list)
    publication_count: int = 0
    sources: list[SourceAttribution] = Field(default_factory=list)


class ProviderExecutionStatus(BaseModel):
    """Per-provider execution outcome surfaced alongside search results."""

    provider: ProviderName
    status: Literal["ok", "error", "skipped"]
    latency_ms: int | None = None
    result_count: int = 0
    cached: bool = False
    error: str | None = None


class SearchFilters(BaseModel):
    """Normalized query and advanced filter parameters."""

    q: str = ""
    title: str | None = None
    author: str | None = None
    abstract: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    inspire_id: str | None = None
    institution: str | None = None
    collaboration: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    document_type: str | None = None
    min_citations: int | None = None
    topic: str | None = None
    sources: list[ProviderName] = Field(default_factory=lambda: ["inspire", "arxiv", "openalex", "crossref"])
    sort: Literal["relevance", "date", "citations"] = "relevance"
    page: int = 1
    page_size: int = 20


class SearchResponse(BaseModel):
    """Multi-source normalized search response with explicit provider telemetry."""

    query: SearchFilters
    total: int
    page: int
    page_size: int
    items: list[PublicationSummary]
    providers: list[ProviderExecutionStatus]
    deduplicated_count: int = 0


class PaginatedPublications(BaseModel):
    """Paginated publication list for citations, references, or profiles."""

    total: int
    page: int
    page_size: int
    items: list[PublicationSummary]
    providers: list[ProviderExecutionStatus] = Field(default_factory=list)


class ReferencesResponse(BaseModel):
    """Paginated references extracted from a publication."""

    canonical_id: str
    total: int
    page: int
    page_size: int
    items: list[ReferenceItem]


class ProviderEndpointCheck(BaseModel):
    """Live or cached diagnostic status for a scientific API provider."""

    provider: ProviderName
    name: str
    base_url: str
    status: Literal["healthy", "degraded", "error"]
    latency_ms: int | None = None
    rate_limit_rule: str
    cache_entries: int = 0
    checked_at: str
    sample_count: int | None = None
    error: str | None = None


class SavedPublicationEntry(BaseModel):
    """User-saved publication bookmark stored in SQLite."""

    canonical_id: str
    title: str | None = None
    notes: str = ""
    tags: list[str] = Field(default_factory=list)
    saved_at: str
    publication: PublicationSummary | None = None


class SearchHistoryEntry(BaseModel):
    """Recorded search history item."""

    id: int
    query: str
    search_mode: str
    filters: dict[str, Any] = Field(default_factory=dict)
    result_count: int
    created_at: str


RetrievalMethod = Literal["bm25", "dense", "hybrid", "reranked"]


class RetrievalScoreBreakdown(BaseModel):
    """Transparent per-stage retrieval and ranking scores for explainability."""

    bm25_score: float | None = None
    bm25_rank: int | None = None
    dense_score: float | None = None
    dense_rank: int | None = None
    rrf_score: float | None = None
    rrf_rank: int | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None
    matched_terms: list[str] = Field(default_factory=list)
    matched_fields: list[str] = Field(default_factory=list)
    explanation: str = ""
    abstract_present: bool = True
    embedding_model: str | None = None
    reranker_model: str | None = None


class RankedPublication(BaseModel):
    """Publication summary enriched with retrieval rank, score, and provenance."""

    publication: PublicationSummary
    rank: int
    score: float
    method: RetrievalMethod
    breakdown: RetrievalScoreBreakdown


class RetrievalSearchRequest(BaseModel):
    """Validated request contract for lexical, semantic, hybrid, and reranked retrieval."""

    q: str = Field(min_length=1, max_length=500)
    year_from: int | None = Field(default=None, ge=1800, le=2100)
    year_to: int | None = Field(default=None, ge=1800, le=2100)
    author: str | None = Field(default=None, max_length=200)
    collaboration: str | None = Field(default=None, max_length=120)
    document_type: str | None = Field(default=None, max_length=80)
    min_citations: int | None = Field(default=None, ge=0)
    topic: str | None = Field(default=None, max_length=120)
    page: int = Field(default=1, ge=1, le=200)
    page_size: int = Field(default=10, ge=1, le=50)
    top_n: int | None = Field(default=None, ge=1, le=200)
    rrf_k: int | None = Field(default=None, ge=1, le=1000)
    hydrate_live: bool = False
    sources: list[ProviderName] | None = None

    @model_validator(mode="after")
    def validate_query_and_years(self) -> RetrievalSearchRequest:
        if not self.q.strip():
            raise ValueError("Query 'q' must not be empty or whitespace")
        if (
            self.year_from is not None
            and self.year_to is not None
            and self.year_from > self.year_to
        ):
            raise ValueError("'year_from' must be less than or equal to 'year_to'")
        return self


class RetrievalStatusDetail(BaseModel):
    """Explicit retrieval telemetry, latency breakdown, and reranking status."""

    method: RetrievalMethod
    status: Literal["ok", "degraded", "unavailable", "error"]
    latency_ms: int
    bm25_latency_ms: int | None = None
    dense_latency_ms: int | None = None
    fusion_latency_ms: int | None = None
    rerank_latency_ms: int | None = None
    corpus_size: int
    filtered_corpus_size: int = 0
    embedded_count: int = 0
    newly_embedded_count: int = 0
    pending_unembedded_count: int = 0
    rrf_k: int = 60
    reranker_applied: bool = False
    reranker_status: Literal["applied", "unavailable", "error", "skipped"] = "skipped"
    reranker_model: str | None = None
    reranker_error: str | None = None
    embedding_model: str | None = None
    embedding_error: str | None = None
    vector_backend: str = "numpy"
    warnings: list[str] = Field(default_factory=list)
    providers: list[ProviderExecutionStatus] = Field(default_factory=list)


class RetrievalSearchResponse(BaseModel):
    """Response envelope for intelligent retrieval endpoints."""

    query: str
    method: RetrievalMethod
    total: int
    page: int
    page_size: int
    items: list[RankedPublication]
    telemetry: RetrievalStatusDetail


class RetrievalCompareResponse(BaseModel):
    """Side-by-side comparison across all four retrieval approaches."""

    query: str
    corpus_size: int
    results: dict[RetrievalMethod, RetrievalSearchResponse]


class IndexSyncRequest(BaseModel):
    """Incremental embedding/indexing synchronization request."""

    q: str | None = Field(default=None, max_length=300)
    sources: list[ProviderName] | None = None
    page_size: int = Field(default=20, ge=1, le=50)
    limit: int | None = Field(default=None, ge=1, le=500)
    force_reembed: bool = False


class IndexSyncResponse(BaseModel):
    """Outcome of incremental embedding and index synchronization."""

    corpus_size: int
    embedded_total: int
    newly_embedded: int
    skipped_unchanged: int
    pending_unembedded: int = 0
    missing_abstracts: int
    model_name: str
    model_version: str
    dimensions: int
    vector_backend: str
    latency_ms: int
    embedding_error: str | None = None


class StoredEmbeddingModelInfo(BaseModel):
    """Counts per stored embedding model/version in SQLite."""

    model_name: str
    model_version: str
    dimensions: int
    count: int


class RetrievalCapabilitiesResponse(BaseModel):
    """Discovery endpoint describing available retrieval methods, models, and corpus state."""

    corpus_size: int
    publications_with_abstract: int
    embedded_count: int
    sqlite_vec_available: bool
    sqlite_vec_version: str | None = None
    vector_backend: str
    embedding_model: str
    embedding_model_loaded: bool
    embedding_dimensions: int | None = None
    embedding_batch_size: int
    reranker_model: str
    reranker_model_loaded: bool
    reranker_top_n: int
    rrf_k: int
    last_indexed_at: str | None = None
    models_stored: list[StoredEmbeddingModelInfo] = Field(default_factory=list)
    methods: list[RetrievalMethod] = Field(
        default_factory=lambda: ["bm25", "dense", "hybrid", "reranked"]
    )
