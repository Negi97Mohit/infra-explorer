import { createFileRoute, Link } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Bookmark,
  BookOpen,
  Building2,
  ExternalLink,
  FileText,
  GitFork,
  Layers,
  Quote,
} from "lucide-react";
import {
  paperCitationsQueryOptions,
  paperDetailQueryOptions,
  paperReferencesQueryOptions,
  relatedPapersQueryOptions,
  savedPapersQueryOptions,
} from "@/lib/api/queries";
import { removeSavedPaper, savePaper } from "@/lib/api/infrascape";
import { PaperCard, ScientificProviderBadge } from "@/components/paper-card";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/papers/$id")({
  head: ({ params }) => ({
    meta: [{ title: `Publication ${params.id} — INFRASCAPE` }],
  }),
  component: PaperDetailPage,
});

function PaperDetailPage() {
  const { id } = Route.useParams();
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<"references" | "citations" | "related" | "provenance">(
    "references",
  );

  const {
    data: paper,
    isLoading,
    error,
  } = useQuery({
    ...paperDetailQueryOptions(id),
    retry: false,
  });

  const { data: refs } = useQuery({
    ...paperReferencesQueryOptions(paper?.canonical_id ?? id),
    enabled: Boolean(paper) && tab === "references",
    retry: false,
  });

  const { data: citations, isLoading: citesLoading } = useQuery({
    ...paperCitationsQueryOptions(paper?.canonical_id ?? id),
    enabled: Boolean(paper) && tab === "citations",
    retry: false,
  });

  const { data: related, isLoading: relatedLoading } = useQuery({
    ...relatedPapersQueryOptions(paper?.canonical_id ?? id),
    enabled: Boolean(paper) && tab === "related",
    retry: false,
  });

  const { data: savedList } = useQuery({
    ...savedPapersQueryOptions,
    retry: false,
  });

  const isSaved = Boolean(paper && savedList?.some((s) => s.canonical_id === paper.canonical_id));

  const toggleSaveMutation = useMutation({
    mutationFn: async () => {
      if (!paper) return;
      if (isSaved) await removeSavedPaper(paper.canonical_id);
      else await savePaper(paper.canonical_id);
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["infrascape", "saved"] });
    },
  });

  if (isLoading) {
    return (
      <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
        Loading publication metadata and cross-source provenance for{" "}
        <code className="font-mono">{id}</code>...
      </div>
    );
  }

  if (error || !paper) {
    return (
      <div className="space-y-4">
        <Link
          to="/search"
          className="inline-flex items-center gap-1 font-mono text-xs uppercase text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to search
        </Link>
        <div className="border border-destructive/40 bg-destructive/5 p-5 text-sm text-destructive">
          Failed to load publication <code className="font-mono">{id}</code>:{" "}
          {error?.message ?? "Not found"}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/search"
          className="inline-flex items-center gap-1 font-mono text-[11px] uppercase tracking-[0.14em] text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Search Results
        </Link>

        <button
          type="button"
          onClick={() => toggleSaveMutation.mutate()}
          disabled={toggleSaveMutation.isPending}
          className={cn(
            "inline-flex items-center gap-1.5 border px-3 py-1.5 text-xs font-semibold",
            isSaved
              ? "border-accent bg-accent text-accent-foreground"
              : "border-rule bg-paper text-foreground hover:border-accent",
          )}
        >
          <Bookmark className="h-3.5 w-3.5" />
          {isSaved ? "Saved" : "Save Publication"}
        </button>
      </div>

      <header className="space-y-4 border-b border-rule pb-6">
        <div className="flex flex-wrap items-center gap-2">
          {paper.sources.map((s) => (
            <ScientificProviderBadge key={`${s.provider}-${s.source_id}`} provider={s.provider} />
          ))}
          {paper.collaborations.map((col) => (
            <Link
              key={col}
              to="/collaborations/$name"
              params={{ name: col }}
              className="border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10px] font-semibold text-accent hover:bg-accent hover:text-accent-foreground"
            >
              {col} Collaboration
            </Link>
          ))}
          {paper.document_type ? (
            <span className="border border-rule px-2 py-0.5 font-mono text-[10px] uppercase text-muted-foreground">
              {paper.document_type}
            </span>
          ) : null}
        </div>

        <h1 className="font-display text-3xl font-black leading-tight sm:text-4xl">
          {paper.title}
        </h1>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs text-ink-soft">
          {paper.authors.slice(0, 24).map((a, idx) => (
            <span key={`${a.name}-${idx}`}>
              {a.author_id ? (
                <Link
                  to="/authors/$id"
                  params={{ id: a.author_id }}
                  className="font-medium hover:text-accent hover:underline"
                >
                  {a.name}
                </Link>
              ) : (
                a.name
              )}
              {idx < Math.min(paper.authors.length, 24) - 1 ? "," : ""}
            </span>
          ))}
          {paper.authors.length > 24 ? (
            <span className="text-muted-foreground">+{paper.authors.length - 24} more authors</span>
          ) : null}
        </div>

        <div className="grid gap-3 pt-2 sm:grid-cols-2 lg:grid-cols-4 text-xs">
          <div className="border border-rule bg-paper p-3">
            <div className="label-micro">Canonical ID</div>
            <div className="mt-1 font-mono font-semibold text-foreground">{paper.canonical_id}</div>
          </div>
          <div className="border border-rule bg-paper p-3">
            <div className="label-micro">Identifiers</div>
            <div className="mt-1 space-y-0.5 font-mono text-[11px]">
              {paper.inspire_recid ? <div>INSPIRE: {paper.inspire_recid}</div> : null}
              {paper.arxiv_id ? (
                <div>
                  arXiv: {paper.arxiv_id}
                  {paper.arxiv_version ?? ""}
                </div>
              ) : null}
              {paper.doi ? <div className="break-all">DOI: {paper.doi}</div> : null}
            </div>
          </div>
          <div className="border border-rule bg-paper p-3">
            <div className="label-micro">Publication</div>
            <div className="mt-1 text-foreground">
              {paper.journal ? (
                <span className="inline-flex items-center gap-1 font-medium">
                  <BookOpen className="h-3.5 w-3.5" /> {paper.journal}
                </span>
              ) : (
                "Preprint / Unpublished"
              )}
              {paper.volume ? ` ${paper.volume}` : ""}
              {paper.pages ? `, pp. ${paper.pages}` : ""}
              {paper.publication_date ? ` (${paper.publication_date})` : ""}
            </div>
          </div>
          <div className="border border-rule bg-paper p-3">
            <div className="label-micro">Impact &amp; Links</div>
            <div className="mt-1 flex flex-wrap items-center gap-3 font-mono">
              <span className="inline-flex items-center gap-1 font-semibold text-foreground">
                <Quote className="h-3.5 w-3.5 text-accent" />
                {paper.citation_count.toLocaleString()} citations
              </span>
              {paper.pdf_url ? (
                <a
                  href={paper.pdf_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-accent hover:underline"
                >
                  <FileText className="h-3.5 w-3.5" /> PDF
                </a>
              ) : null}
            </div>
          </div>
        </div>
      </header>

      <section className="grid gap-8 lg:grid-cols-[1.6fr_1fr]">
        <div className="space-y-4">
          <h2 className="font-display text-xl font-bold">Abstract</h2>
          <p className="border border-rule bg-paper p-5 text-sm leading-relaxed text-ink-soft">
            {paper.abstract ?? "No abstract provided by upstream catalogues."}
          </p>
        </div>

        <div className="space-y-4">
          <h2 className="font-display text-xl font-bold">Topics &amp; Institutions</h2>
          <div className="border border-rule bg-paper p-4 space-y-4 text-xs">
            {paper.topics.length > 0 ? (
              <div className="flex flex-wrap gap-1.5">
                {paper.topics.map((t) => (
                  <Link
                    key={t}
                    to="/search"
                    search={{ topic: t }}
                    className="border border-rule bg-secondary/40 px-2 py-0.5 text-[11px] hover:border-accent"
                  >
                    {t}
                  </Link>
                ))}
              </div>
            ) : (
              <p className="text-muted-foreground">No topic tags recorded.</p>
            )}

            {paper.institutions.length > 0 ? (
              <div className="space-y-1.5 border-t border-border pt-3">
                <div className="label-micro flex items-center gap-1">
                  <Building2 className="h-3 w-3" /> Institutions
                </div>
                <div className="flex flex-wrap gap-2">
                  {paper.institutions.slice(0, 8).map((inst, idx) =>
                    inst.canonical_id ? (
                      <Link
                        key={`${inst.name}-${idx}`}
                        to="/institutions/$id"
                        params={{ id: inst.canonical_id }}
                        className="text-accent hover:underline"
                      >
                        {inst.name}
                      </Link>
                    ) : (
                      <span key={`${inst.name}-${idx}`} className="text-muted-foreground">
                        {inst.name}
                      </span>
                    ),
                  )}
                </div>
              </div>
            ) : null}

            <div className="space-y-1 border-t border-border pt-3">
              <div className="label-micro">Source Links</div>
              <div className="flex flex-col gap-1">
                {paper.sources.map((s) => (
                  <a
                    key={`${s.provider}-${s.source_id}`}
                    href={s.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 font-mono text-[11px] text-accent hover:underline break-all"
                  >
                    {s.provider.toUpperCase()}: {s.source_id}{" "}
                    <ExternalLink className="h-3 w-3 shrink-0" />
                  </a>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap gap-2 border-b border-rule text-xs font-semibold">
          {(
            [
              ["references", `References (${paper.reference_count})`],
              ["citations", `Citations (${paper.citation_count})`],
              ["related", "Related Papers"],
              ["provenance", `Field Provenance (${paper.field_provenance.length})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setTab(key)}
              className={cn(
                "border-b-2 px-4 py-2 transition-colors",
                tab === key
                  ? "border-accent text-accent"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {label}
            </button>
          ))}
        </div>

        {tab === "references" ? (
          <div className="divide-y divide-border border border-rule bg-paper">
            {(refs?.items ?? paper.references).length === 0 ? (
              <p className="p-4 text-xs text-muted-foreground">
                No references reported by upstream sources for this publication.
              </p>
            ) : (
              (refs?.items ?? paper.references).map((ref, idx) => (
                <div key={idx} className="flex items-start justify-between gap-4 p-3.5 text-xs">
                  <div className="space-y-0.5">
                    <div className="font-medium text-foreground">
                      {ref.title ?? ref.raw_label ?? ref.canonical_id ?? "Untitled reference"}
                    </div>
                    <div className="text-muted-foreground">
                      {ref.authors.slice(0, 3).join(", ")}
                      {ref.year ? ` (${ref.year})` : ""}
                      {ref.doi ? ` · DOI:${ref.doi}` : ""}
                      {ref.arxiv_id ? ` · arXiv:${ref.arxiv_id}` : ""}
                    </div>
                  </div>
                  {ref.canonical_id ? (
                    <Link
                      to="/papers/$id"
                      params={{ id: ref.canonical_id }}
                      className="inline-flex shrink-0 items-center gap-1 font-mono text-[10px] font-semibold uppercase text-accent hover:underline"
                    >
                      Open <ArrowUpRight className="h-3 w-3" />
                    </Link>
                  ) : null}
                </div>
              ))
            )}
          </div>
        ) : null}

        {tab === "citations" ? (
          <div className="space-y-3">
            {citesLoading ? (
              <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
                Loading citing publications from INSPIRE-HEP and OpenAlex...
              </p>
            ) : citations && citations.items.length > 0 ? (
              citations.items.map((c) => <PaperCard key={c.canonical_id} paper={c} />)
            ) : (
              <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
                No citing publications returned by upstream providers.
              </p>
            )}
          </div>
        ) : null}

        {tab === "related" ? (
          <div className="space-y-3">
            {relatedLoading ? (
              <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
                Finding related papers via OpenAlex &amp; INSPIRE-HEP metadata...
              </p>
            ) : related && related.items.length > 0 ? (
              related.items.map((r) => <PaperCard key={r.canonical_id} paper={r} />)
            ) : (
              <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
                No related publications found.
              </p>
            )}
          </div>
        ) : null}

        {tab === "provenance" ? (
          <div className="space-y-4">
            {paper.deduplication_notes.length > 0 ? (
              <div className="border border-rule bg-paper p-3 text-xs text-ink-soft">
                <GitFork className="mr-1.5 inline h-3.5 w-3.5 text-accent" />
                {paper.deduplication_notes.join(" · ")}
              </div>
            ) : null}

            {paper.conflicts.length > 0 ? (
              <div className="space-y-2">
                <h3 className="label-micro">Provider Disagreements (Preserved)</h3>
                {paper.conflicts.map((c) => (
                  <div
                    key={c.field}
                    className="border border-amber-500/40 bg-amber-500/10 p-3 text-xs"
                  >
                    <div className="font-mono font-bold uppercase">{c.field}</div>
                    <div className="mt-1 space-y-0.5 font-mono text-[11px]">
                      {c.values.map((v) => (
                        <div key={`${v.provider}-${v.source_id}`}>
                          <strong>{v.provider.toUpperCase()}</strong>: {v.value}
                        </div>
                      ))}
                    </div>
                    <p className="mt-1 text-muted-foreground">{c.resolution}</p>
                  </div>
                ))}
              </div>
            ) : null}

            <div className="grid gap-3 md:grid-cols-2">
              {paper.field_provenance.map((fp) => (
                <div key={fp.field} className="border border-rule bg-paper p-3.5 text-xs space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold uppercase">{fp.field}</span>
                    <ScientificProviderBadge provider={fp.selected_from} />
                  </div>
                  <div className="space-y-1">
                    {fp.candidates.map((cand) => (
                      <div
                        key={`${cand.provider}-${cand.source_id}`}
                        className="border-l-2 border-border pl-2 text-[11px]"
                      >
                        <span className="font-mono font-semibold uppercase">{cand.provider}</span>:{" "}
                        <span className="text-muted-foreground">{cand.value}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}
