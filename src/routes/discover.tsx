import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { ArrowRight, Bookmark, Clock, Database, Search, Sparkles } from "lucide-react";
import {
  savedPapersQueryOptions,
  scientificProvidersQueryOptions,
  searchHistoryQueryOptions,
} from "@/lib/api/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/discover")({
  head: () => ({
    meta: [
      { title: "INFRASCAPE — Scientific Intelligence & Discovery" },
      {
        name: "description",
        content:
          "Multi-source scientific literature discovery across INSPIRE-HEP, arXiv, OpenAlex, and Crossref with field-level provenance.",
      },
    ],
  }),
  component: DiscoverPage,
});

const EXAMPLE_QUERIES = [
  { label: "Higgs boson ATLAS observation", q: "Observation of a new particle Higgs ATLAS" },
  { label: "Quantum chromodynamics lattice", q: "lattice quantum chromodynamics" },
  { label: "Machine learning particle physics", q: "machine learning particle physics detector" },
  { label: "CMS Run 2 searches", q: "CMS", collaboration: "CMS" },
];

function DiscoverPage() {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const {
    data: providers,
    isLoading: providersLoading,
    error: providersError,
  } = useQuery({
    ...scientificProvidersQueryOptions,
    retry: false,
    staleTime: 60_000,
  });
  const { data: history } = useQuery({
    ...searchHistoryQueryOptions,
    retry: false,
  });
  const { data: saved } = useQuery({
    ...savedPapersQueryOptions,
    retry: false,
  });

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!query.trim()) return;
    void navigate({ to: "/search", search: { q: query.trim() } });
  }

  return (
    <div className="space-y-10">
      <section className="border-b border-rule pb-8">
        <div className="max-w-3xl space-y-4">
          <p className="label-micro">Scientific Intelligence &amp; Discovery</p>
          <h1 className="font-display text-4xl font-black leading-[1.04] sm:text-5xl">
            INFRASCAPE <em className="font-normal italic text-accent">Literature Discovery</em>
          </h1>
          <p className="text-sm leading-relaxed text-ink-soft">
            Query real scientific records across INSPIRE-HEP, arXiv, OpenAlex, and Crossref. Every
            publication preserves original identifiers, cross-catalogue deduplication notes, and
            field-level provenance.
          </p>

          <form onSubmit={onSubmit} className="flex flex-col gap-2 pt-2 sm:flex-row">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
              <input
                type="text"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search titles, authors, DOIs (10.1016/...), arXiv IDs (1207.7214), or topics..."
                className="w-full border border-rule bg-paper py-2.5 pl-10 pr-3 text-sm outline-none focus-visible:border-accent"
              />
            </div>
            <button
              type="submit"
              className="inline-flex items-center justify-center gap-1.5 bg-foreground px-5 py-2.5 text-xs font-semibold uppercase tracking-[0.14em] text-background hover:opacity-85"
            >
              Search <ArrowRight className="h-3.5 w-3.5" />
            </button>
          </form>

          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs">
            <span className="font-mono text-[10px] uppercase tracking-[0.14em] text-muted-foreground">
              Try:
            </span>
            {EXAMPLE_QUERIES.map((ex) => (
              <Link
                key={ex.label}
                to="/search"
                search={{
                  q: ex.q,
                  ...(ex.collaboration ? { collaboration: ex.collaboration } : {}),
                }}
                className="border border-rule bg-paper px-2.5 py-1 text-[11px] text-ink-soft hover:border-accent hover:text-accent"
              >
                {ex.label}
              </Link>
            ))}
          </div>
        </div>
      </section>

      <section className="grid gap-8 lg:grid-cols-[1.3fr_1fr]">
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 font-display text-2xl font-bold">
              <Database className="h-5 w-5" /> Integrated Catalogues
            </h2>
            <Link
              to="/sources"
              className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
            >
              Full Diagnostics
            </Link>
          </div>

          {providersLoading ? (
            <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
              Probing INSPIRE-HEP, arXiv, OpenAlex, and Crossref...
            </p>
          ) : providersError ? (
            <div className="border border-destructive/40 bg-destructive/5 p-4 text-xs text-destructive">
              Backend API unavailable: {providersError.message}. Start the FastAPI server with{" "}
              <code className="font-mono">uvicorn infrascape.main:app --app-dir backend</code>.
            </div>
          ) : (
            <div className="divide-y divide-border border border-rule bg-paper">
              {(providers ?? []).map((p) => (
                <div
                  key={p.provider}
                  className="flex items-center justify-between gap-4 p-3.5 text-xs"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span
                        className={cn(
                          "h-2 w-2 rounded-full",
                          p.status === "healthy" ? "bg-emerald-600" : "bg-destructive",
                        )}
                      />
                      <span className="font-semibold text-foreground">{p.name}</span>
                      <span className="font-mono text-[10px] text-muted-foreground">
                        {p.rate_limit_rule}
                      </span>
                    </div>
                    {p.error ? (
                      <p className="mt-1 text-[11px] text-destructive">{p.error}</p>
                    ) : null}
                  </div>
                  <div className="text-right font-mono text-[11px] text-muted-foreground">
                    <div>{p.status.toUpperCase()}</div>
                    <div>
                      {p.latency_ms !== null && p.latency_ms !== undefined
                        ? `${p.latency_ms} ms · `
                        : ""}
                      {p.cache_entries} cached
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-6">
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 font-display text-xl font-bold">
                <Clock className="h-4 w-4" /> Recent Searches
              </h2>
              <Link
                to="/saved"
                className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
              >
                View All
              </Link>
            </div>
            <div className="border border-rule bg-paper divide-y divide-border">
              {history && history.length > 0 ? (
                history.slice(0, 5).map((h) => (
                  <Link
                    key={h.id}
                    to="/search"
                    search={{ q: h.query }}
                    className="flex items-center justify-between p-3 text-xs hover:bg-secondary/40"
                  >
                    <span className="truncate font-medium text-foreground">{h.query}</span>
                    <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
                      {h.result_count} hits
                    </span>
                  </Link>
                ))
              ) : (
                <p className="p-3 text-xs text-muted-foreground">No searches recorded yet.</p>
              )}
            </div>
          </div>

          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="flex items-center gap-2 font-display text-xl font-bold">
                <Bookmark className="h-4 w-4" /> Saved Publications
              </h2>
              <Link
                to="/saved"
                className="font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
              >
                Manage ({saved?.length ?? 0})
              </Link>
            </div>
            <div className="border border-rule bg-paper divide-y divide-border">
              {saved && saved.length > 0 ? (
                saved.slice(0, 4).map((s) => (
                  <Link
                    key={s.canonical_id}
                    to="/papers/$id"
                    params={{ id: s.canonical_id }}
                    className="block p-3 text-xs hover:bg-secondary/40"
                  >
                    <div className="font-medium text-foreground line-clamp-1">
                      {s.title ?? s.canonical_id}
                    </div>
                    <div className="font-mono text-[10px] text-muted-foreground">
                      {s.canonical_id}
                    </div>
                  </Link>
                ))
              ) : (
                <p className="p-3 text-xs text-muted-foreground">
                  Bookmark papers from search or detail views to build a reading list.
                </p>
              )}
            </div>
          </div>

          <div className="border border-rule bg-paper p-4 text-xs text-ink-soft">
            <div className="flex items-center gap-1.5 font-semibold text-foreground">
              <Sparkles className="h-3.5 w-3.5 text-accent" /> Also in this platform
            </div>
            <p className="mt-1">
              The WLCG CRIC Multi-Source Infrastructure Explorer remains active at{" "}
              <Link to="/" className="text-accent hover:underline">
                Operations Hub
              </Link>{" "}
              and{" "}
              <Link to="/sites" className="text-accent hover:underline">
                Global Catalogue
              </Link>
              .
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
