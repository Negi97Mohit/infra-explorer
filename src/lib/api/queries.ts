import { queryOptions } from "@tanstack/react-query";
import {
  compareRetrievalMethods,
  getAuthorProfile,
  getAuthorPublications,
  getCollaborationDetail,
  getInstitutionProfile,
  getInstitutionPublications,
  getPaperCitations,
  getPaperDetail,
  getPaperReferences,
  getProvidersStatus,
  getRelatedPapers,
  getRetrievalEvaluationReport,
  getSearchCapabilities,
  listSavedPapers,
  listSearchHistory,
  runIntelligentSearch,
  searchPapers,
  type RetrievalMethod,
  type RetrievalSearchRequest,
  type SearchFiltersInput,
} from "./infrascape";

export const searchPapersQueryOptions = (filters: SearchFiltersInput) =>
  queryOptions({
    queryKey: ["infrascape", "search", filters],
    queryFn: () => searchPapers(filters),
  });

export const paperDetailQueryOptions = (id: string) =>
  queryOptions({
    queryKey: ["infrascape", "paper", id],
    queryFn: () => getPaperDetail(id),
  });

export const paperReferencesQueryOptions = (id: string, page = 1) =>
  queryOptions({
    queryKey: ["infrascape", "paper-refs", id, page],
    queryFn: () => getPaperReferences(id, page),
  });

export const paperCitationsQueryOptions = (id: string, page = 1) =>
  queryOptions({
    queryKey: ["infrascape", "paper-cites", id, page],
    queryFn: () => getPaperCitations(id, page),
  });

export const relatedPapersQueryOptions = (id: string) =>
  queryOptions({
    queryKey: ["infrascape", "paper-related", id],
    queryFn: () => getRelatedPapers(id),
  });

export const authorProfileQueryOptions = (authorId: string) =>
  queryOptions({
    queryKey: ["infrascape", "author", authorId],
    queryFn: () => getAuthorProfile(authorId),
  });

export const authorPublicationsQueryOptions = (authorId: string, page = 1) =>
  queryOptions({
    queryKey: ["infrascape", "author-pubs", authorId, page],
    queryFn: () => getAuthorPublications(authorId, page),
  });

export const institutionProfileQueryOptions = (instId: string) =>
  queryOptions({
    queryKey: ["infrascape", "institution", instId],
    queryFn: () => getInstitutionProfile(instId),
  });

export const institutionPublicationsQueryOptions = (instId: string, page = 1) =>
  queryOptions({
    queryKey: ["infrascape", "institution-pubs", instId, page],
    queryFn: () => getInstitutionPublications(instId, page),
  });

export const collaborationQueryOptions = (name: string, page = 1) =>
  queryOptions({
    queryKey: ["infrascape", "collaboration", name, page],
    queryFn: () => getCollaborationDetail(name, page),
  });

export const scientificProvidersQueryOptions = queryOptions({
  queryKey: ["infrascape", "providers-status"],
  queryFn: () => getProvidersStatus(),
});

export const savedPapersQueryOptions = queryOptions({
  queryKey: ["infrascape", "saved"],
  queryFn: () => listSavedPapers(),
});

export const searchHistoryQueryOptions = queryOptions({
  queryKey: ["infrascape", "history"],
  queryFn: () => listSearchHistory(),
});

export const searchCapabilitiesQueryOptions = queryOptions({
  queryKey: ["infrascape", "search-capabilities"],
  queryFn: () => getSearchCapabilities(),
});

export const intelligentSearchQueryOptions = (
  method: RetrievalMethod,
  request: RetrievalSearchRequest,
) =>
  queryOptions({
    queryKey: ["infrascape", "retrieval", method, request],
    queryFn: () => runIntelligentSearch(method, request),
  });

export const retrievalCompareQueryOptions = (request: RetrievalSearchRequest) =>
  queryOptions({
    queryKey: ["infrascape", "retrieval-compare", request],
    queryFn: () => compareRetrievalMethods(request),
  });

export const retrievalEvaluationQueryOptions = queryOptions({
  queryKey: ["infrascape", "retrieval-evaluation"],
  queryFn: () => getRetrievalEvaluationReport(),
});
