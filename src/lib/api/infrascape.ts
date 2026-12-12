/**
 * Typed client for the INFRASCAPE Python/FastAPI scientific discovery backend.
 * Never fabricates fallback records: upstream errors throw ApiRequestError.
 */

export type ScientificProvider = "inspire" | "arxiv" | "openalex" | "crossref";

export interface SourceAttribution {
  provider: ScientificProvider;
  source_id: string;
  url: string;
  retrieved_at: string;
}

export interface ProvenanceCandidate {
  provider: ScientificProvider;
  source_id: string;
  url: string;
  value: string;
}

export interface FieldProvenance {
  field: string;
  selected_from: ScientificProvider;
  candidates: ProvenanceCandidate[];
}

export interface FieldConflict {
  field: string;
  values: ProvenanceCandidate[];
  resolution: string;
}

export interface InstitutionRef {
  name: string;
  canonical_id?: string | null;
  inspire_recid?: string | null;
  ror?: string | null;
  openalex_id?: string | null;
  country?: string | null;
  country_code?: string | null;
}

export interface AuthorRef {
  name: string;
  author_id?: string | null;
  inspire_bai?: string | null;
  inspire_recid?: string | null;
  orcid?: string | null;
  openalex_id?: string | null;
  affiliations: string[];
  institutions: InstitutionRef[];
}

export interface ReferenceItem {
  canonical_id?: string | null;
  inspire_recid?: string | null;
  arxiv_id?: string | null;
  doi?: string | null;
  openalex_id?: string | null;
  title?: string | null;
  authors: string[];
  year?: number | null;
  raw_label?: string | null;
  source_provider: ScientificProvider;
}

export interface PublicationSummary {
  canonical_id: string;
  inspire_recid?: string | null;
  arxiv_id?: string | null;
  doi?: string | null;
  openalex_id?: string | null;
  title: string;
  abstract?: string | null;
  authors: AuthorRef[];
  collaborations: string[];
  publication_year?: number | null;
  publication_date?: string | null;
  document_type?: string | null;
  journal?: string | null;
  citation_count: number;
  topics: string[];
  open_access: boolean;
  pdf_url?: string | null;
  sources: SourceAttribution[];
}

export interface Publication extends PublicationSummary {
  arxiv_version?: string | null;
  institutions: InstitutionRef[];
  volume?: string | null;
  pages?: string | null;
  publisher?: string | null;
  citation_count_without_self_citations?: number | null;
  reference_count: number;
  references: ReferenceItem[];
  primary_category?: string | null;
  urls: string[];
  field_provenance: FieldProvenance[];
  conflicts: FieldConflict[];
  deduplication_notes: string[];
}

export interface ProviderExecutionStatus {
  provider: ScientificProvider;
  status: "ok" | "error" | "skipped";
  latency_ms?: number | null;
  result_count: number;
  cached: boolean;
  error?: string | null;
}

export interface SearchFiltersInput {
  q?: string | undefined;
  title?: string | undefined;
  author?: string | undefined;
  abstract?: string | undefined;
  doi?: string | undefined;
  arxiv_id?: string | undefined;
  inspire_id?: string | undefined;
  institution?: string | undefined;
  collaboration?: string | undefined;
  year_from?: number | undefined;
  year_to?: number | undefined;
  document_type?: string | undefined;
  min_citations?: number | undefined;
  topic?: string | undefined;
  sources?: ScientificProvider[] | undefined;
  sort?: "relevance" | "date" | "citations" | undefined;
  page?: number | undefined;
  page_size?: number | undefined;
}

export interface SearchResponse {
  query: SearchFiltersInput;
  total: number;
  page: number;
  page_size: number;
  items: PublicationSummary[];
  providers: ProviderExecutionStatus[];
  deduplicated_count: number;
}

export interface PaginatedPublications {
  total: number;
  page: number;
  page_size: number;
  items: PublicationSummary[];
  providers: ProviderExecutionStatus[];
}

export interface ReferencesResponse {
  canonical_id: string;
  total: number;
  page: number;
  page_size: number;
  items: ReferenceItem[];
}

export interface AuthorProfile {
  author_id: string;
  name: string;
  inspire_bai?: string | null;
  inspire_recid?: string | null;
  orcid?: string | null;
  openalex_id?: string | null;
  affiliations: InstitutionRef[];
  research_areas: string[];
  works_count?: number | null;
  cited_by_count?: number | null;
  sources: SourceAttribution[];
}

export interface InstitutionProfile {
  institution_id: string;
  name: string;
  legacy_name?: string | null;
  inspire_recid?: string | null;
  ror?: string | null;
  openalex_id?: string | null;
  country?: string | null;
  country_code?: string | null;
  city?: string | null;
  urls: string[];
  works_count?: number | null;
  cited_by_count?: number | null;
  sources: SourceAttribution[];
}

export interface CollaborationProfile {
  name: string;
  inspire_recid?: string | null;
  long_name?: string | null;
  description?: string | null;
  accelerator?: string | null;
  experiment?: string | null;
  urls: string[];
  publication_count: number;
  sources: SourceAttribution[];
}

export interface CollaborationDetailResponse {
  profile: CollaborationProfile;
  publications: PaginatedPublications;
}

export interface ProviderEndpointCheck {
  provider: ScientificProvider;
  name: string;
  base_url: string;
  status: "healthy" | "degraded" | "error";
  latency_ms?: number | null;
  rate_limit_rule: string;
  cache_entries: number;
  checked_at: string;
  sample_count?: number | null;
  error?: string | null;
}

export interface SavedPublicationEntry {
  canonical_id: string;
  title?: string | null;
  notes: string;
  tags: string[];
  saved_at: string;
  publication?: PublicationSummary | null;
}

export interface SearchHistoryEntry {
  id: number;
  query: string;
  search_mode: string;
  filters: Record<string, unknown>;
  result_count: number;
  created_at: string;
}

export type RetrievalMethod = "bm25" | "dense" | "hybrid" | "reranked";

export interface RetrievalScoreBreakdown {
  bm25_score?: number | null;
  bm25_rank?: number | null;
  dense_score?: number | null;
  dense_rank?: number | null;
  rrf_score?: number | null;
  rrf_rank?: number | null;
  rerank_score?: number | null;
  rerank_rank?: number | null;
  matched_terms: string[];
  matched_fields: string[];
  explanation: string;
  abstract_present: boolean;
  embedding_model?: string | null;
  reranker_model?: string | null;
}

export interface RankedPublication {
  publication: PublicationSummary;
  rank: number;
  score: number;
  method: RetrievalMethod;
  breakdown: RetrievalScoreBreakdown;
}

export interface RetrievalSearchRequest {
  q: string;
  year_from?: number | undefined;
  year_to?: number | undefined;
  author?: string | undefined;
  collaboration?: string | undefined;
  document_type?: string | undefined;
  min_citations?: number | undefined;
  topic?: string | undefined;
  page?: number | undefined;
  page_size?: number | undefined;
  top_n?: number | undefined;
  rrf_k?: number | undefined;
  hydrate_live?: boolean | undefined;
  sources?: ScientificProvider[] | undefined;
}

export interface RetrievalStatusDetail {
  method: RetrievalMethod;
  status: "ok" | "degraded" | "unavailable" | "error";
  latency_ms: number;
  bm25_latency_ms?: number | null;
  dense_latency_ms?: number | null;
  fusion_latency_ms?: number | null;
  rerank_latency_ms?: number | null;
  corpus_size: number;
  filtered_corpus_size: number;
  embedded_count: number;
  newly_embedded_count: number;
  rrf_k: number;
  reranker_applied: boolean;
  reranker_status: "applied" | "unavailable" | "error" | "skipped";
  reranker_model?: string | null;
  reranker_error?: string | null;
  embedding_model?: string | null;
  embedding_error?: string | null;
  vector_backend: string;
  warnings: string[];
  providers: ProviderExecutionStatus[];
}

export interface RetrievalSearchResponse {
  query: string;
  method: RetrievalMethod;
  total: number;
  page: number;
  page_size: number;
  items: RankedPublication[];
  telemetry: RetrievalStatusDetail;
}

export interface RetrievalCompareResponse {
  query: string;
  corpus_size: number;
  results: Record<RetrievalMethod, RetrievalSearchResponse>;
}

export interface IndexSyncResponse {
  corpus_size: number;
  embedded_total: number;
  newly_embedded: number;
  skipped_unchanged: number;
  missing_abstracts: number;
  model_name: string;
  model_version: string;
  dimensions: number;
  vector_backend: string;
  latency_ms: number;
  embedding_error?: string | null;
}

export interface StoredEmbeddingModelInfo {
  model_name: string;
  model_version: string;
  dimensions: number;
  count: number;
}

export interface RetrievalCapabilitiesResponse {
  corpus_size: number;
  publications_with_abstract: number;
  embedded_count: number;
  sqlite_vec_available: boolean;
  sqlite_vec_version?: string | null;
  vector_backend: string;
  embedding_model: string;
  embedding_model_loaded: boolean;
  embedding_dimensions?: number | null;
  embedding_batch_size: number;
  reranker_model: string;
  reranker_model_loaded: boolean;
  reranker_top_n: number;
  rrf_k: number;
  last_indexed_at?: string | null;
  models_stored: StoredEmbeddingModelInfo[];
  methods: RetrievalMethod[];
}

export interface EvaluationMethodSummary {
  query_count: number;
  recall_at_5: number;
  recall_at_10: number;
  precision_at_5: number;
  mrr: number;
  ndcg_at_10: number;
  retrieval_latency_mean_ms: number;
  retrieval_latency_p50_ms: number;
  retrieval_latency_p95_ms: number;
  reranking_latency_mean_ms: number;
  reranking_latency_p95_ms: number;
  reranker_applied_queries: number;
  warnings: string[];
}

export interface EvaluationQueryResult {
  query_id: string;
  query: string;
  status: string;
  reranker_applied: boolean;
  reranker_status: string;
  retrieval_latency_ms: number;
  reranking_latency_ms: number;
  top_k_ids: string[];
  metrics: {
    recall_at_5: number;
    recall_at_10: number;
    precision_at_5: number;
    mrr: number;
    ndcg_at_10: number;
  };
}

export interface RetrievalEvaluationReport {
  status: "EXECUTED" | "NOT_EXECUTED";
  executed_at: string | null;
  message?: string;
  dataset: {
    name?: string;
    version?: string;
    dataset_version?: string;
    primary_source?: string;
    corpus_size?: number;
    document_count?: number;
    query_count?: number;
  } | null;
  configuration: {
    embedding_model: string;
    embedding_model_version: string;
    embedding_dimensions: number;
    embedding_batch_size: number;
    embedding_sync_latency_ms: number;
    vector_backend: string;
    sqlite_vec_available: boolean;
    sqlite_vec_version?: string | null;
    rrf_k: number;
    reranker_model: string;
    reranker_top_n: number;
  } | null;
  summary: Record<RetrievalMethod, EvaluationMethodSummary> | null;
  per_query: Record<RetrievalMethod, EvaluationQueryResult[]> | null;
}

export class ApiRequestError extends Error {
  status: number;
  constructor(message: string, status = 500) {
    super(message);
    this.status = status;
  }
}

export function getApiBaseUrl(): string {
  const envUrl = import.meta.env["VITE_API_BASE_URL"] as string | undefined;
  return (envUrl && envUrl.trim()) || "http://127.0.0.1:8000";
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${getApiBaseUrl().replace(/\/$/, "")}${path}`;
  let res: Response;
  try {
    res = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.headers ?? {}),
      },
    });
  } catch (err) {
    throw new ApiRequestError(
      `Cannot reach INFRASCAPE API (${url}): ${err instanceof Error ? err.message : String(err)}`,
      0,
    );
  }
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const payload = (await res.json()) as { detail?: { message?: string } | string };
      if (typeof payload.detail === "string") detail = payload.detail;
      else if (payload.detail?.message) detail = payload.detail.message;
    } catch {
      // ignore non-JSON body
    }
    throw new ApiRequestError(detail, res.status);
  }
  return (await res.json()) as T;
}

export async function searchPapers(filters: SearchFiltersInput): Promise<SearchResponse> {
  const params = new URLSearchParams();
  for (const [key, val] of Object.entries(filters)) {
    if (val === undefined || val === null || val === "") continue;
    if (Array.isArray(val)) {
      for (const item of val) params.append(key, String(item));
    } else {
      params.set(key, String(val));
    }
  }
  return fetchJson<SearchResponse>(`/api/search?${params.toString()}`);
}

export async function getPaperDetail(id: string): Promise<Publication> {
  return fetchJson<Publication>(`/api/publications/lookup?id=${encodeURIComponent(id)}`);
}

export async function getPaperReferences(
  id: string,
  page = 1,
  pageSize = 25,
): Promise<ReferencesResponse> {
  return fetchJson<ReferencesResponse>(
    `/api/publications/references?id=${encodeURIComponent(id)}&page=${page}&page_size=${pageSize}`,
  );
}

export async function getPaperCitations(
  id: string,
  page = 1,
  pageSize = 20,
): Promise<PaginatedPublications> {
  return fetchJson<PaginatedPublications>(
    `/api/publications/citations?id=${encodeURIComponent(id)}&page=${page}&page_size=${pageSize}`,
  );
}

export async function getRelatedPapers(id: string, limit = 8): Promise<PaginatedPublications> {
  return fetchJson<PaginatedPublications>(
    `/api/publications/related?id=${encodeURIComponent(id)}&limit=${limit}`,
  );
}

export async function getAuthorProfile(authorId: string): Promise<AuthorProfile> {
  return fetchJson<AuthorProfile>(`/api/authors/${encodeURIComponent(authorId)}`);
}

export async function getAuthorPublications(
  authorId: string,
  page = 1,
): Promise<PaginatedPublications> {
  return fetchJson<PaginatedPublications>(
    `/api/authors/${encodeURIComponent(authorId)}/publications?page=${page}`,
  );
}

export async function getInstitutionProfile(instId: string): Promise<InstitutionProfile> {
  return fetchJson<InstitutionProfile>(`/api/institutions/${encodeURIComponent(instId)}`);
}

export async function getInstitutionPublications(
  instId: string,
  page = 1,
): Promise<PaginatedPublications> {
  return fetchJson<PaginatedPublications>(
    `/api/institutions/${encodeURIComponent(instId)}/publications?page=${page}`,
  );
}

export async function getCollaborationDetail(
  name: string,
  page = 1,
): Promise<CollaborationDetailResponse> {
  return fetchJson<CollaborationDetailResponse>(
    `/api/collaborations/${encodeURIComponent(name)}?page=${page}`,
  );
}

export async function getProvidersStatus(): Promise<ProviderEndpointCheck[]> {
  return fetchJson<ProviderEndpointCheck[]>("/api/providers/status");
}

export async function listSavedPapers(): Promise<SavedPublicationEntry[]> {
  return fetchJson<SavedPublicationEntry[]>("/api/saved");
}

export async function savePaper(canonicalId: string, notes = ""): Promise<void> {
  await fetchJson("/api/saved", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ canonical_id: canonicalId, notes }),
  });
}

export async function removeSavedPaper(canonicalId: string): Promise<void> {
  await fetchJson(`/api/saved/${encodeURIComponent(canonicalId)}`, {
    method: "DELETE",
  });
}

export async function listSearchHistory(limit = 20): Promise<SearchHistoryEntry[]> {
  return fetchJson<SearchHistoryEntry[]>(`/api/history?limit=${limit}`);
}

const RETRIEVAL_PATH_MAP: Record<RetrievalMethod, string> = {
  bm25: "/api/search/lexical",
  dense: "/api/search/semantic",
  hybrid: "/api/search/hybrid",
  reranked: "/api/search/reranked",
};

export async function getSearchCapabilities(): Promise<RetrievalCapabilitiesResponse> {
  return fetchJson<RetrievalCapabilitiesResponse>("/api/search/capabilities");
}

export async function syncRetrievalIndex(payload?: {
  q?: string;
  page_size?: number;
  force_reembed?: boolean;
}): Promise<IndexSyncResponse> {
  return fetchJson<IndexSyncResponse>("/api/search/index", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload ?? {}),
  });
}

export async function runIntelligentSearch(
  method: RetrievalMethod,
  request: RetrievalSearchRequest,
): Promise<RetrievalSearchResponse> {
  return fetchJson<RetrievalSearchResponse>(RETRIEVAL_PATH_MAP[method], {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
}

export async function compareRetrievalMethods(
  request: RetrievalSearchRequest,
): Promise<RetrievalCompareResponse> {
  return fetchJson<RetrievalCompareResponse>("/api/search/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
}

export async function getRetrievalEvaluationReport(): Promise<RetrievalEvaluationReport> {
  return fetchJson<RetrievalEvaluationReport>("/api/evaluation/retrieval");
}
