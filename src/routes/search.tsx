import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Database,
  Layers,
  RefreshCw,
  Search,
  SlidersHorizontal,
  Sparkles,
} from "lucide-react";
import {
  intelligentSearchQueryOptions,
  retrievalCompareQueryOptions,
  searchCapabilitiesQueryOptions,
  searchPapersQueryOptions,
} from "@/lib/api/queries";
import {
  syncRetrievalIndex,
  type RetrievalMethod,
  type RetrievalSearchRequest,
  type ScientificProvider,
  type SearchFiltersInput,
} from "@/lib/api/infrascape";
import { PaperCard, RankedPaperCard, ScientificProviderBadge } from "@/components/paper-card";
import { cn } from "@/lib/utils";

type SearchMode = "live" | "bm25" | "dense" | "hybrid" | "reranked" | "compare";

interface SearchRouteParams {
  q?: string;
  mode?: SearchMode;
  hydrate?: boolean;
  title?: string;
  author?: string;
  doi?: string;
  arxiv_id?: string;
  inspire_id?: string;
  institution?: string;
  collaboration?: string;
  year_from?: number;
  year_to?: number;
  document_type?: string;
  min_citations?: number;
  topic?: string;
  sort?: "relevance" | "date" | "citations";
  page?: number;
}

const VALID_MODES: ReadonlySet<string> = new Set([
  "live",
  "bm25",
  "dense",
  "hybrid",
  "reranked",
  "compare",
]);

export const Route = createFileRoute("/search")({
  validateSearch: (search: Record<string, unknown>): SearchRouteParams => ({
    ...(typeof search["q"] === "string" && search["q"] ? { q: search["q"] } : {}),
    ...(typeof search["mode"] === "string" && VALID_MODES.has(search["mode"])
      ? { mode: search["mode"] as SearchMode }
      : {}),
    ...(typeof search["hydrate"] === "boolean"
      ? { hydrate: search["hydrate"] }
      : search["hydrate"] === "false"
        ? { hydrate: false }
        : search["hydrate"] === "true"
          ? { hydrate: true }
          : {}),
    ...(typeof search["title"] === "string" && search["title"] ? { title: search["title"] } : {}),
    ...(typeof search["author"] === "string" && search["author"]
      ? { author: search["author"] }
      : {}),
    ...(typeof search["doi"] === "string" && search["doi"] ? { doi: search["doi"] } : {}),
    ...(typeof search["arxiv_id"] === "string" && search["arxiv_id"]
      ? { arxiv_id: search["arxiv_id"] }
      : {}),
    ...(typeof search["inspire_id"] === "string" && search["inspire_id"]
      ? { inspire_id: search["inspire_id"] }
      : {}),
    ...(typeof search["institution"] === "string" && search["institution"]
      ? { institution: search["institution"] }
      : {}),
    ...(typeof search["collaboration"] === "string" && search["collaboration"]
      ? { collaboration: search["collaboration"] }
      : {}),
    ...(search["year_from"] !== undefined && !Number.isNaN(Number(search["year_from"]))
      ? { year_from: Number(search["year_from"]) }
      : {}),
    ...(search["year_to"] !== undefined && !Number.isNaN(Number(search["year_to"]))
      ? { year_to: Number(search["year_to"]) }
      : {}),
    ...(typeof search["document_type"] === "string" && search["document_type"]
      ? { document_type: search["document_type"] }
      : {}),
    ...(search["min_citations"] !== undefined && !Number.isNaN(Number(search["min_citations"]))
      ? { min_citations: Number(search["min_citations"]) }
      : {}),
    ...(typeof search["topic"] === "string" && search["topic"] ? { topic: search["topic"] } : {}),
    ...(search["sort"] === "relevance" ||
    search["sort"] === "date" ||
    search["sort"] === "citations"
      ? { sort: search["sort"] }
      : {}),
    ...(search["page"] !== undefined && !Number.isNaN(Number(search["page"]))
      ? { page: Math.max(1, Number(search["page"])) }
      : {}),
  }),
  head: () => ({
    meta: [{ title: "Literature Search — INFRASCAPE" }],
  }),
  component: SearchPage,
});

const ALL_SOURCES: ScientificProvider[] = ["inspire", "arxiv", "openalex", "crossref"];

const MODE_TABS: Array<{ id: SearchMode; label: string; hint: string }> = [
  {
    id: "live",
    label: "Live Catalogues",
    hint: "Direct API query (INSPIRE / arXiv / OpenAlex / Crossref)",
  },
  { id: "bm25", label: "BM25 Lexical", hint: "Scientific tokenization + BM25Okapi" },
  { id: "dense", label: "Semantic Dense", hint: "Vector cosine similarity over abstracts" },
  { id: "hybrid", label: "Hybrid (RRF)", hint: "Reciprocal Rank Fusion (BM25 + Dense)" },
  {
    id: "reranked",
    label: "Hybrid + Reranked",
    hint: "Cross-encoder reranking of top hybrid candidates",
  },
  { id: "compare", label: "Compare All 4", hint: "Side-by-side BM25 vs Dense vs RRF vs Reranked" },
];

const METHOD_COLUMNS: Array<{ key: RetrievalMethod; label: string }> = [
  { key: "bm25", label: "1. BM25 Lexical" },
  { key: "dense", label: "2. Dense Semantic" },
  { key: "hybrid", label: "3. Hybrid RRF" },
  { key: "reranked", label: "4. Cross-Encoder Reranked" },
];

function SearchPage() {
  const search = Route.useSearch();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const activeMode: SearchMode = search.mode ?? "live";
  const hydrateLive = search.hydrate ?? true;

  const [q, setQ] = useState(search.q ?? "");
  const [title, setTitle] = useState(search.title ?? "");
  const [author, setAuthor] = useState(search.author ?? "");
  const [doi, setDoi] = useState(search.doi ?? "");
  const [arxivId, setArxivId] = useState(search.arxiv_id ?? "");
  const [inspireId, setInspireId] = useState(search.inspire_id ?? "");
  const [institution, setInstitution] = useState(search.institution ?? "");
  const [collaboration, setCollaboration] = useState(search.collaboration ?? "");
  const [yearFrom, setYearFrom] = useState(search.year_from ? String(search.year_from) : "");
  const [yearTo, setYearTo] = useState(search.year_to ? String(search.year_to) : "");
  const [minCitations, setMinCitations] = useState(
    search.min_citations !== undefined ? String(search.min_citations) : "",
  );
  const [documentType, setDocumentType] = useState(search.document_type ?? "");
  const [topic, setTopic] = useState(search.topic ?? "");
  const [sort, setSort] = useState<"relevance" | "date" | "citations">(search.sort ?? "relevance");
  const [sources, setSources] = useState<ScientificProvider[]>(ALL_SOURCES);
  const [hydrateToggle, setHydrateToggle] = useState<boolean>(hydrateLive);
  const [showAdvanced, setShowAdvanced] = useState(
    Boolean(
      search.title ||
      search.author ||
      search.doi ||
      search.arxiv_id ||
      search.inspire_id ||
      search.institution ||
      search.collaboration ||
      search.year_from ||
      search.year_to ||
      search.min_citations,
    ),
  );

  const capabilitiesQuery = useQuery({
    ...searchCapabilitiesQueryOptions,
    retry: false,
    staleTime: 15_000,
  });

  const syncMutation = useMutation({
    mutationFn: () =>
      syncRetrievalIndex(q.trim() ? { q: q.trim(), page_size: 20 } : { page_size: 20 }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["infrascape", "search-capabilities"] });
      void queryClient.invalidateQueries({ queryKey: ["infrascape", "retrieval"] });
      void queryClient.invalidateQueries({ queryKey: ["infrascape", "retrieval-compare"] });
    },
  });

  const hasLiveCriteria = Boolean(
    search.q ||
    search.title ||
    search.author ||
    search.doi ||
    search.arxiv_id ||
    search.inspire_id ||
    search.institution ||
    search.collaboration ||
    search.topic,
  );
  const hasRetrievalQuery = Boolean(search.q && search.q.trim());

  const filters: SearchFiltersInput = {
    ...search,
    sources,
    sort: search.sort ?? "relevance",
    page: search.page ?? 1,
    page_size: 20,
  };

  const retrievalRequest: RetrievalSearchRequest = {
    q: (search.q ?? "").trim() || "Higgs boson",
    ...(search.year_from !== undefined ? { year_from: search.year_from } : {}),
    ...(search.year_to !== undefined ? { year_to: search.year_to } : {}),
    ...(search.author ? { author: search.author } : {}),
    ...(search.collaboration ? { collaboration: search.collaboration } : {}),
    ...(search.document_type ? { document_type: search.document_type } : {}),
    ...(search.min_citations !== undefined ? { min_citations: search.min_citations } : {}),
    ...(search.topic ? { topic: search.topic } : {}),
    page: search.page ?? 1,
    page_size: activeMode === "compare" ? 8 : 15,
    hydrate_live: hydrateLive,
    sources,
  };

  const liveQuery = useQuery({
    ...searchPapersQueryOptions(filters),
    enabled: activeMode === "live" && hasLiveCriteria,
    retry: false,
  });

  const singleMethodQuery = useQuery({
    ...intelligentSearchQueryOptions(
      activeMode === "bm25" ||
        activeMode === "dense" ||
        activeMode === "hybrid" ||
        activeMode === "reranked"
        ? activeMode
        : "hybrid",
      retrievalRequest,
    ),
    enabled:
      (activeMode === "bm25" ||
        activeMode === "dense" ||
        activeMode === "hybrid" ||
        activeMode === "reranked") &&
      hasRetrievalQuery,
    retry: false,
  });

  const compareQuery = useQuery({
    ...retrievalCompareQueryOptions(retrievalRequest),
    enabled: activeMode === "compare" && hasRetrievalQuery,
    retry: false,
  });

  function navigateWithMode(nextMode: SearchMode, targetPage = 1) {
    const queryValue = q.trim() || search.q;
    void navigate({
      to: "/search",
      search: {
        mode: nextMode,
        hydrate: hydrateToggle,
        ...(queryValue ? { q: queryValue } : {}),
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(author.trim() ? { author: author.trim() } : {}),
        ...(doi.trim() ? { doi: doi.trim() } : {}),
        ...(arxivId.trim() ? { arxiv_id: arxivId.trim() } : {}),
        ...(inspireId.trim() ? { inspire_id: inspireId.trim() } : {}),
        ...(institution.trim() ? { institution: institution.trim() } : {}),
        ...(collaboration.trim() ? { collaboration: collaboration.trim() } : {}),
        ...(yearFrom.trim() ? { year_from: Number(yearFrom) } : {}),
        ...(yearTo.trim() ? { year_to: Number(yearTo) } : {}),
        ...(minCitations.trim() ? { min_citations: Number(minCitations) } : {}),
        ...(documentType.trim() ? { document_type: documentType.trim() } : {}),
        ...(topic.trim() ? { topic: topic.trim() } : {}),
        sort,
        page: targetPage,
      },
    });
  }

  function submitSearch(e?: React.FormEvent, targetPage = 1) {
    e?.preventDefault();
    navigateWithMode(activeMode, targetPage);
  }

  function toggleSource(src: ScientificProvider) {
    setSources((prev) =>
      prev.includes(src)
        ? prev.length > 1
          ? prev.filter((s) => s !== src)
          : prev
        : [...prev, src],
    );
  }

  const currentPage = search.page ?? 1;
  const activeModeMeta = MODE_TABS.find((t) => t.id === activeMode);

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <p className="label-micro">Multi-Source &amp; Intelligent Scientific Retrieval</p>
          <h1 className="font-display text-3xl font-black sm:text-4xl">
            Search Scientific Publications
          </h1>
          {activeModeMeta ? (
            <p className="text-xs text-muted-foreground">{activeModeMeta.hint}</p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {capabilitiesQuery.data ? (
            <div className="flex items-center gap-2 border border-rule bg-paper px-3 py-1.5 font-mono text-[11px] text-muted-foreground">
              <Database className="h-3.5 w-3.5 text-accent" />
              <span>
                Index:{" "}
                <strong className="text-foreground">{capabilitiesQuery.data.corpus_size}</strong>{" "}
                papers ·{" "}
                <strong className="text-foreground">{capabilitiesQuery.data.embedded_count}</strong>{" "}
                embedded · {capabilitiesQuery.data.vector_backend}
              </span>
            </div>
          ) : null}
          <button
            type="button"
            onClick={() => syncMutation.mutate()}
            disabled={syncMutation.isPending}
            className="inline-flex items-center gap-1.5 border border-rule bg-paper px-3 py-1.5 font-mono text-[10.5px] uppercase tracking-[0.12em] text-foreground hover:border-foreground disabled:opacity-50"
          >
            <RefreshCw className={cn("h-3 w-3", syncMutation.isPending && "animate-spin")} />
            {syncMutation.isPending ? "Indexing..." : "Sync Embeddings"}
          </button>
          <Link
            to="/evaluation"
            className="inline-flex items-center gap-1.5 border border-accent/40 bg-accent/10 px-3 py-1.5 font-mono text-[10.5px] font-semibold uppercase tracking-[0.12em] text-accent hover:bg-accent hover:text-accent-foreground"
          >
            <Layers className="h-3 w-3" /> Benchmark Eval
          </Link>
        </div>
      </header>

      {syncMutation.data ? (
        <div className="border border-rule bg-paper px-4 py-2 text-xs font-mono text-muted-foreground">
          Index sync completed in {syncMutation.data.latency_ms} ms:{" "}
          <strong className="text-foreground">{syncMutation.data.embedded_total}</strong>/
          {syncMutation.data.corpus_size} embedded ({syncMutation.data.newly_embedded} new,{" "}
          {syncMutation.data.skipped_unchanged} cached, model {syncMutation.data.model_name}, dim{" "}
          {syncMutation.data.dimensions}, backend {syncMutation.data.vector_backend}).
          {syncMutation.data.embedding_error ? (
            <span className="ml-2 text-destructive">{syncMutation.data.embedding_error}</span>
          ) : null}
        </div>
      ) : null}

      {/* Retrieval Mode Selector */}
      <div className="flex flex-wrap gap-1.5 border-b border-border pb-3">
        {MODE_TABS.map((tab) => {
          const isActive = tab.id === activeMode;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => navigateWithMode(tab.id, 1)}
              className={cn(
                "border px-3 py-1.5 font-mono text-[11px] font-medium transition-colors",
                isActive
                  ? "border-foreground bg-foreground text-background font-semibold"
                  : "border-rule bg-paper text-muted-foreground hover:text-foreground",
              )}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      <form
        onSubmit={(e) => submitSearch(e, 1)}
        className="space-y-3 border border-rule bg-paper p-4"
      >
        <div className="flex flex-wrap gap-2">
          <div className="relative min-w-[240px] flex-1">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={
                activeMode === "live"
                  ? "Keywords, abstract phrases, or natural language terms..."
                  : 'Natural language query or "quoted scientific phrase"...'
              }
              className="w-full border border-rule bg-background py-2 pl-9 pr-3 text-sm outline-none focus-visible:border-accent"
            />
          </div>

          {activeMode === "live" ? (
            <select
              value={sort}
              onChange={(e) => setSort(e.target.value as "relevance" | "date" | "citations")}
              className="border border-rule bg-background px-3 py-2 text-xs text-foreground outline-none"
            >
              <option value="relevance">Sort: Relevance</option>
              <option value="date">Sort: Most Recent</option>
              <option value="citations">Sort: Most Cited</option>
            </select>
          ) : (
            <label className="inline-flex cursor-pointer items-center gap-2 border border-rule bg-background px-3 py-2 text-xs text-foreground">
              <input
                type="checkbox"
                checked={hydrateToggle}
                onChange={(e) => setHydrateToggle(e.target.checked)}
                className="accent-accent"
              />
              <span>Hydrate live sources before ranking</span>
            </label>
          )}

          <button
            type="button"
            onClick={() => setShowAdvanced((v) => !v)}
            className={cn(
              "inline-flex items-center gap-1.5 border px-3 py-2 text-xs font-medium",
              showAdvanced
                ? "border-accent bg-accent/10 text-accent"
                : "border-rule text-muted-foreground hover:text-foreground",
            )}
          >
            <SlidersHorizontal className="h-3.5 w-3.5" /> Filters
          </button>

          <button
            type="submit"
            className="bg-foreground px-5 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-background hover:opacity-85"
          >
            {activeMode === "compare" ? "Compare 4 Methods" : "Search"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="font-mono uppercase tracking-[0.12em] text-muted-foreground">
            Sources:
          </span>
          {ALL_SOURCES.map((src) => {
            const active = sources.includes(src);
            return (
              <button
                key={src}
                type="button"
                onClick={() => toggleSource(src)}
                className={cn(
                  "border px-2 py-0.5 font-mono text-[10px] uppercase",
                  active
                    ? "border-accent bg-accent text-accent-foreground"
                    : "border-rule text-muted-foreground",
                )}
              >
                {src}
              </button>
            );
          })}
        </div>

        {showAdvanced ? (
          <div className="grid gap-3 border-t border-border pt-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
            {activeMode === "live" ? (
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Title contains..."
                className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
              />
            ) : null}
            <input
              value={author}
              onChange={(e) => setAuthor(e.target.value)}
              placeholder="Author (e.g. Ellis, John)"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            <input
              value={collaboration}
              onChange={(e) => setCollaboration(e.target.value)}
              placeholder="Collaboration (e.g. ATLAS, CMS)"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            {activeMode === "live" ? (
              <>
                <input
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  placeholder="Institution (e.g. CERN)"
                  className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
                />
                <input
                  value={doi}
                  onChange={(e) => setDoi(e.target.value)}
                  placeholder="DOI (e.g. 10.1016/...)"
                  className="border border-rule bg-background px-2.5 py-1.5 font-mono outline-none focus-visible:border-accent"
                />
                <input
                  value={arxivId}
                  onChange={(e) => setArxivId(e.target.value)}
                  placeholder="arXiv ID (e.g. 1207.7214)"
                  className="border border-rule bg-background px-2.5 py-1.5 font-mono outline-none focus-visible:border-accent"
                />
                <input
                  value={inspireId}
                  onChange={(e) => setInspireId(e.target.value)}
                  placeholder="INSPIRE recid (e.g. 1124337)"
                  className="border border-rule bg-background px-2.5 py-1.5 font-mono outline-none focus-visible:border-accent"
                />
              </>
            ) : null}
            <input
              value={topic}
              onChange={(e) => setTopic(e.target.value)}
              placeholder="Subject / topic (e.g. hep-ph)"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            <input
              type="number"
              value={yearFrom}
              onChange={(e) => setYearFrom(e.target.value)}
              placeholder="Year from"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            <input
              type="number"
              value={yearTo}
              onChange={(e) => setYearTo(e.target.value)}
              placeholder="Year to"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            <input
              type="number"
              value={minCitations}
              onChange={(e) => setMinCitations(e.target.value)}
              placeholder="Min citations"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
            <input
              value={documentType}
              onChange={(e) => setDocumentType(e.target.value)}
              placeholder="Type (article, preprint...)"
              className="border border-rule bg-background px-2.5 py-1.5 outline-none focus-visible:border-accent"
            />
          </div>
        ) : null}
      </form>

      {/* LIVE CATALOGUE SEARCH (MILESTONE 2) */}
      {activeMode === "live" ? (
        <>
          {!hasLiveCriteria ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Enter a keyword query, author, collaboration, DOI, arXiv identifier, or INSPIRE record
              ID to query live scientific catalogues, or switch to <strong>Hybrid (RRF)</strong> /{" "}
              <strong>Compare All 4</strong> to run intelligent retrieval.
            </div>
          ) : null}

          {liveQuery.isFetching ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Querying INSPIRE-HEP, arXiv, OpenAlex, and Crossref...
            </div>
          ) : null}

          {liveQuery.error ? (
            <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
              Search request failed: {liveQuery.error.message}
            </div>
          ) : null}

          {liveQuery.data ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border border-rule bg-paper px-4 py-2.5 text-xs">
                <div className="font-mono text-muted-foreground">
                  Showing <strong className="text-foreground">{liveQuery.data.items.length}</strong>{" "}
                  results (est. {liveQuery.data.total.toLocaleString()} total) ·{" "}
                  <strong className="text-foreground">{liveQuery.data.deduplicated_count}</strong>{" "}
                  cross-catalogue duplicates merged
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {liveQuery.data.providers.map((p) => (
                    <div
                      key={p.provider}
                      className="inline-flex items-center gap-1.5 font-mono text-[10px]"
                    >
                      <ScientificProviderBadge provider={p.provider} />
                      {p.status === "ok" ? (
                        <span className="text-muted-foreground">
                          {p.result_count} ({p.cached ? "cached" : `${p.latency_ms ?? 0}ms`})
                        </span>
                      ) : p.status === "skipped" ? (
                        <span className="text-muted-foreground">skipped</span>
                      ) : (
                        <span className="text-destructive">error</span>
                      )}
                    </div>
                  ))}
                </div>
              </div>

              {liveQuery.data.providers.some((p) => p.status === "error") ? (
                <div className="border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-foreground">
                  <div className="flex items-center gap-1.5 font-semibold text-amber-700 dark:text-amber-400">
                    <AlertTriangle className="h-3.5 w-3.5" /> Partial provider failure
                  </div>
                  <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                    {liveQuery.data.providers
                      .filter((p) => p.status === "error")
                      .map((p) => (
                        <li key={p.provider}>
                          <strong>{p.provider.toUpperCase()}</strong>: {p.error}
                        </li>
                      ))}
                  </ul>
                </div>
              ) : null}

              {liveQuery.data.items.length === 0 ? (
                <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
                  No publications matched your query and filters.
                </div>
              ) : (
                <div className="space-y-3">
                  {liveQuery.data.items.map((paper) => (
                    <PaperCard key={paper.canonical_id} paper={paper} />
                  ))}
                </div>
              )}

              <div className="flex items-center justify-between border-t border-rule pt-4 text-xs">
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() => submitSearch(undefined, currentPage - 1)}
                  className="inline-flex items-center gap-1 border border-rule px-3 py-1.5 font-mono uppercase disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Previous
                </button>
                <span className="font-mono text-muted-foreground">Page {currentPage}</span>
                <button
                  type="button"
                  disabled={liveQuery.data.items.length < liveQuery.data.page_size}
                  onClick={() => submitSearch(undefined, currentPage + 1)}
                  className="inline-flex items-center gap-1 border border-rule px-3 py-1.5 font-mono uppercase disabled:opacity-40"
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ) : null}
        </>
      ) : null}

      {/* INTELLIGENT SINGLE-METHOD RETRIEVAL (BM25 / DENSE / HYBRID / RERANKED) */}
      {activeMode === "bm25" ||
      activeMode === "dense" ||
      activeMode === "hybrid" ||
      activeMode === "reranked" ? (
        <>
          {!hasRetrievalQuery ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Enter a natural-language question or keyword query above to execute{" "}
              <strong>{activeModeMeta?.label}</strong> retrieval over normalized scientific
              publications.
            </div>
          ) : null}

          {singleMethodQuery.isFetching ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Running {activeModeMeta?.label} retrieval...
            </div>
          ) : null}

          {singleMethodQuery.error ? (
            <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
              Retrieval failed: {singleMethodQuery.error.message}
            </div>
          ) : null}

          {singleMethodQuery.data ? (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 border border-rule bg-paper px-4 py-2.5 text-xs font-mono">
                <div className="text-muted-foreground">
                  Method: <strong className="text-foreground">{activeModeMeta?.label}</strong> ·{" "}
                  <strong className="text-foreground">{singleMethodQuery.data.total}</strong>{" "}
                  matched from{" "}
                  <strong className="text-foreground">
                    {singleMethodQuery.data.telemetry.filtered_corpus_size}
                  </strong>
                  /{singleMethodQuery.data.telemetry.corpus_size} publications ·{" "}
                  {singleMethodQuery.data.telemetry.latency_ms} ms
                  {singleMethodQuery.data.telemetry.rerank_latency_ms !== null &&
                  singleMethodQuery.data.telemetry.rerank_latency_ms !== undefined
                    ? ` (rerank ${singleMethodQuery.data.telemetry.rerank_latency_ms} ms)`
                    : ""}
                </div>
                <div className="flex flex-wrap items-center gap-2 text-[10.5px]">
                  <span className="border border-border bg-secondary px-1.5 py-0.5">
                    Backend: {singleMethodQuery.data.telemetry.vector_backend}
                  </span>
                  {activeMode === "reranked" ? (
                    <span
                      className={cn(
                        "border px-1.5 py-0.5 uppercase",
                        singleMethodQuery.data.telemetry.reranker_applied
                          ? "border-emerald-700/40 bg-emerald-700/10 text-emerald-700 dark:text-emerald-400"
                          : "border-amber-600/40 bg-amber-500/10 text-amber-700 dark:text-amber-400",
                      )}
                    >
                      Reranker: {singleMethodQuery.data.telemetry.reranker_status}
                    </span>
                  ) : null}
                </div>
              </div>

              {singleMethodQuery.data.telemetry.warnings.length > 0 ||
              singleMethodQuery.data.telemetry.status !== "ok" ? (
                <div className="border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-foreground">
                  <div className="flex items-center gap-1.5 font-semibold text-amber-700 dark:text-amber-400">
                    <AlertTriangle className="h-3.5 w-3.5" /> Retrieval Telemetry Notice (
                    {singleMethodQuery.data.telemetry.status})
                  </div>
                  <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                    {singleMethodQuery.data.telemetry.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              {singleMethodQuery.data.items.length === 0 ? (
                <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
                  No indexed publications matched your query and filters. Enable{" "}
                  <strong>Hydrate live sources before ranking</strong> or click{" "}
                  <strong>Sync Embeddings</strong> to ingest matching papers first.
                </div>
              ) : (
                <div className="space-y-3">
                  {singleMethodQuery.data.items.map((item) => (
                    <RankedPaperCard key={item.publication.canonical_id} ranked={item} />
                  ))}
                </div>
              )}

              <div className="flex items-center justify-between border-t border-rule pt-4 text-xs">
                <button
                  type="button"
                  disabled={currentPage <= 1}
                  onClick={() => submitSearch(undefined, currentPage - 1)}
                  className="inline-flex items-center gap-1 border border-rule px-3 py-1.5 font-mono uppercase disabled:opacity-40"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> Previous
                </button>
                <span className="font-mono text-muted-foreground">
                  Page {currentPage} of{" "}
                  {Math.max(
                    1,
                    Math.ceil(singleMethodQuery.data.total / singleMethodQuery.data.page_size),
                  )}
                </span>
                <button
                  type="button"
                  disabled={
                    currentPage * singleMethodQuery.data.page_size >= singleMethodQuery.data.total
                  }
                  onClick={() => submitSearch(undefined, currentPage + 1)}
                  className="inline-flex items-center gap-1 border border-rule px-3 py-1.5 font-mono uppercase disabled:opacity-40"
                >
                  Next <ChevronRight className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ) : null}
        </>
      ) : null}

      {/* SIDE-BY-SIDE 4-METHOD COMPARISON */}
      {activeMode === "compare" ? (
        <>
          {!hasRetrievalQuery ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Enter a research query above to compare <strong>BM25</strong>,{" "}
              <strong>Dense Semantic</strong>, <strong>Hybrid RRF</strong>, and{" "}
              <strong>Cross-Encoder Reranked</strong> rankings side-by-side on the exact same
              publication corpus.
            </div>
          ) : null}

          {compareQuery.isFetching ? (
            <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
              Running all four retrieval pipelines on the same corpus snapshot...
            </div>
          ) : null}

          {compareQuery.error ? (
            <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
              Comparison failed: {compareQuery.error.message}
            </div>
          ) : null}

          {compareQuery.data ? (
            <div className="space-y-5">
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {METHOD_COLUMNS.map(({ key, label }) => {
                  const res = compareQuery.data.results[key];
                  return (
                    <div key={key} className="border border-rule bg-paper p-3.5 space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold uppercase text-foreground">
                          {label}
                        </span>
                        <span
                          className={cn(
                            "border px-1.5 py-0.5 font-mono text-[9.5px] uppercase",
                            res.telemetry.status === "ok"
                              ? "border-emerald-700/30 bg-emerald-700/10 text-emerald-700 dark:text-emerald-400"
                              : "border-amber-600/40 bg-amber-500/10 text-amber-700 dark:text-amber-400",
                          )}
                        >
                          {res.telemetry.status}
                        </span>
                      </div>
                      <div className="font-mono text-xs text-muted-foreground">
                        Hits: <strong className="text-foreground">{res.total}</strong> · Latency:{" "}
                        <strong className="text-foreground">{res.telemetry.latency_ms} ms</strong>
                      </div>
                      {key === "reranked" ? (
                        <div className="font-mono text-[10px] text-muted-foreground">
                          Reranker:{" "}
                          <strong className="text-foreground">
                            {res.telemetry.reranker_applied
                              ? `Applied (${res.telemetry.rerank_latency_ms ?? 0} ms)`
                              : `${res.telemetry.reranker_status} — ${res.telemetry.reranker_error ?? "not run"}`}
                          </strong>
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>

              {compareQuery.data.results.reranked.telemetry.warnings.length > 0 ? (
                <div className="border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-foreground">
                  <div className="flex items-center gap-1.5 font-semibold text-amber-700 dark:text-amber-400">
                    <Sparkles className="h-3.5 w-3.5" /> Pipeline Notes &amp; Degradations
                  </div>
                  <ul className="mt-1 list-disc pl-5 text-muted-foreground">
                    {compareQuery.data.results.reranked.telemetry.warnings.map((w, idx) => (
                      <li key={idx}>{w}</li>
                    ))}
                  </ul>
                </div>
              ) : null}

              <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-4">
                {METHOD_COLUMNS.map(({ key, label }) => {
                  const res = compareQuery.data.results[key];
                  return (
                    <section key={key} className="space-y-3 border border-rule bg-card/40 p-3">
                      <header className="flex items-center justify-between border-b border-border pb-2">
                        <h2 className="font-mono text-xs font-bold uppercase tracking-[0.12em]">
                          {label}
                        </h2>
                        <span className="font-mono text-[10px] text-muted-foreground">
                          top {res.items.length} / {res.total}
                        </span>
                      </header>
                      {res.items.length === 0 ? (
                        <p className="text-xs text-muted-foreground">No hits returned.</p>
                      ) : (
                        <div className="space-y-2.5">
                          {res.items.map((item) => (
                            <RankedPaperCard
                              key={`${key}-${item.publication.canonical_id}`}
                              ranked={item}
                              compact
                            />
                          ))}
                        </div>
                      )}
                    </section>
                  );
                })}
              </div>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
