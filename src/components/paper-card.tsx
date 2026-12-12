import { Link } from "@tanstack/react-router";
import { ArrowUpRight, BookOpen, FileText, Quote } from "lucide-react";
import type {
  PublicationSummary,
  RankedPublication,
  RetrievalMethod,
  ScientificProvider,
} from "@/lib/api/infrascape";
import { cn } from "@/lib/utils";

const PROVIDER_META: Record<ScientificProvider, { label: string; className: string }> = {
  inspire: {
    label: "INSPIRE",
    className: "border-foreground/20 bg-foreground text-background",
  },
  arxiv: {
    label: "arXiv",
    className: "border-accent/40 bg-accent/10 text-accent",
  },
  openalex: {
    label: "OpenAlex",
    className: "border-border bg-secondary text-foreground",
  },
  crossref: {
    label: "Crossref",
    className: "border-border bg-muted text-muted-foreground",
  },
};

export function ScientificProviderBadge({ provider }: { provider: ScientificProvider }) {
  const cfg = PROVIDER_META[provider];
  return (
    <span
      className={cn(
        "inline-flex items-center border px-1.5 py-0.5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.12em]",
        cfg.className,
      )}
    >
      {cfg.label}
    </span>
  );
}

export function PaperCard({ paper }: { paper: PublicationSummary }) {
  return (
    <article className="border border-rule bg-paper p-5 transition-colors hover:border-foreground/40">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-1.5">
          {paper.sources.map((s) => (
            <ScientificProviderBadge key={`${s.provider}-${s.source_id}`} provider={s.provider} />
          ))}
          {paper.collaborations.map((col) => (
            <Link
              key={col}
              to="/collaborations/$name"
              params={{ name: col }}
              className="border border-accent/30 bg-accent/5 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-accent hover:bg-accent hover:text-accent-foreground"
            >
              {col}
            </Link>
          ))}
          {paper.open_access ? (
            <span className="border border-emerald-700/30 bg-emerald-700/10 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold uppercase text-emerald-700">
              OA
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-3 font-mono text-[11px] text-muted-foreground">
          {paper.publication_year ? <span>{paper.publication_year}</span> : null}
          <span className="inline-flex items-center gap-1">
            <Quote className="h-3 w-3" />
            {paper.citation_count.toLocaleString()} citations
          </span>
        </div>
      </div>

      <h3 className="mt-2.5 font-display text-xl font-bold leading-snug text-foreground">
        <Link to="/papers/$id" params={{ id: paper.canonical_id }} className="hover:text-accent">
          {paper.title}
        </Link>
      </h3>

      {paper.authors.length > 0 ? (
        <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-ink-soft">
          {paper.authors.slice(0, 6).map((a, idx) => (
            <span key={`${a.name}-${idx}`}>
              {a.author_id ? (
                <Link
                  to="/authors/$id"
                  params={{ id: a.author_id }}
                  className="hover:text-accent hover:underline"
                >
                  {a.name}
                </Link>
              ) : (
                a.name
              )}
              {idx < Math.min(paper.authors.length, 6) - 1 ? "," : ""}
            </span>
          ))}
          {paper.authors.length > 6 ? (
            <span className="text-muted-foreground">+{paper.authors.length - 6} more</span>
          ) : null}
        </div>
      ) : null}

      {paper.abstract ? (
        <p className="mt-2.5 line-clamp-3 text-xs leading-relaxed text-muted-foreground">
          {paper.abstract}
        </p>
      ) : null}

      <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-3 text-[11px]">
        <div className="flex flex-wrap items-center gap-3 font-mono text-muted-foreground">
          {paper.journal ? (
            <span className="inline-flex items-center gap-1 text-foreground">
              <BookOpen className="h-3 w-3" /> {paper.journal}
            </span>
          ) : null}
          {paper.inspire_recid ? <span>INSPIRE:{paper.inspire_recid}</span> : null}
          {paper.arxiv_id ? <span>arXiv:{paper.arxiv_id}</span> : null}
          {paper.doi ? <span>DOI:{paper.doi}</span> : null}
        </div>

        <div className="flex items-center gap-3">
          {paper.pdf_url ? (
            <a
              href={paper.pdf_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-[0.12em] text-muted-foreground hover:text-foreground"
            >
              <FileText className="h-3 w-3" /> PDF
            </a>
          ) : null}
          <Link
            to="/papers/$id"
            params={{ id: paper.canonical_id }}
            className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
          >
            Inspect <ArrowUpRight className="h-3 w-3" />
          </Link>
        </div>
      </div>
    </article>
  );
}

const METHOD_LABEL: Record<RetrievalMethod, string> = {
  bm25: "BM25 Lexical",
  dense: "Semantic Dense",
  hybrid: "Hybrid RRF",
  reranked: "Hybrid + Reranked",
};

export function RankedPaperCard({
  ranked,
  compact = false,
}: {
  ranked: RankedPublication;
  compact?: boolean;
}) {
  const { publication: paper, breakdown, rank, score, method } = ranked;
  return (
    <article className="border border-rule bg-paper p-4 transition-colors hover:border-foreground/40">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-2.5">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="border border-foreground bg-foreground px-1.5 py-0.5 font-mono text-[10px] font-bold text-background">
            #{rank}
          </span>
          <span className="border border-accent/40 bg-accent/10 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-accent">
            {METHOD_LABEL[method]} · {score.toFixed(4)}
          </span>
          {paper.sources.map((s) => (
            <ScientificProviderBadge key={`${s.provider}-${s.source_id}`} provider={s.provider} />
          ))}
          {paper.collaborations.map((col) => (
            <Link
              key={col}
              to="/collaborations/$name"
              params={{ name: col }}
              className="border border-accent/30 bg-accent/5 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold text-accent hover:bg-accent hover:text-accent-foreground"
            >
              {col}
            </Link>
          ))}
          {!breakdown.abstract_present ? (
            <span className="border border-amber-600/30 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[9.5px] text-amber-700 dark:text-amber-400">
              Title-only (no abstract)
            </span>
          ) : null}
        </div>
        <div className="flex items-center gap-3 font-mono text-[11px] text-muted-foreground">
          {paper.publication_year ? <span>{paper.publication_year}</span> : null}
          <span className="inline-flex items-center gap-1">
            <Quote className="h-3 w-3" />
            {paper.citation_count.toLocaleString()}
          </span>
        </div>
      </div>

      <h3
        className={cn(
          "mt-2.5 font-display font-bold leading-snug text-foreground",
          compact ? "text-base" : "text-lg",
        )}
      >
        <Link to="/papers/$id" params={{ id: paper.canonical_id }} className="hover:text-accent">
          {paper.title}
        </Link>
      </h3>

      {paper.authors.length > 0 ? (
        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-ink-soft">
          {paper.authors.slice(0, compact ? 3 : 6).map((a, idx) => (
            <span key={`${a.name}-${idx}`}>
              {a.author_id ? (
                <Link
                  to="/authors/$id"
                  params={{ id: a.author_id }}
                  className="hover:text-accent hover:underline"
                >
                  {a.name}
                </Link>
              ) : (
                a.name
              )}
              {idx < Math.min(paper.authors.length, compact ? 3 : 6) - 1 ? "," : ""}
            </span>
          ))}
          {paper.authors.length > (compact ? 3 : 6) ? (
            <span className="text-muted-foreground">
              +{paper.authors.length - (compact ? 3 : 6)} more
            </span>
          ) : null}
        </div>
      ) : null}

      {paper.abstract ? (
        <p
          className={cn(
            "mt-2 text-xs leading-relaxed text-muted-foreground",
            compact ? "line-clamp-2" : "line-clamp-3",
          )}
        >
          {paper.abstract}
        </p>
      ) : null}

      <div className="mt-2.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-muted-foreground">
        {breakdown.bm25_score !== null && breakdown.bm25_score !== undefined ? (
          <span className="border border-border bg-secondary/60 px-1.5 py-0.5">
            BM25 #{breakdown.bm25_rank}: {breakdown.bm25_score.toFixed(3)}
          </span>
        ) : null}
        {breakdown.dense_score !== null && breakdown.dense_score !== undefined ? (
          <span className="border border-border bg-secondary/60 px-1.5 py-0.5">
            Dense #{breakdown.dense_rank}: cos {breakdown.dense_score.toFixed(3)}
          </span>
        ) : null}
        {breakdown.rrf_score !== null && breakdown.rrf_score !== undefined ? (
          <span className="border border-border bg-secondary/60 px-1.5 py-0.5">
            RRF #{breakdown.rrf_rank}: {breakdown.rrf_score.toFixed(4)}
          </span>
        ) : null}
        {breakdown.rerank_score !== null && breakdown.rerank_score !== undefined ? (
          <span className="border border-accent/30 bg-accent/10 px-1.5 py-0.5 text-accent">
            Cross-Enc #{breakdown.rerank_rank}: {breakdown.rerank_score.toFixed(3)}
          </span>
        ) : null}
      </div>

      <p className="mt-2 border-l-2 border-accent/40 pl-2 text-[11px] leading-relaxed text-ink-soft">
        {breakdown.explanation}
      </p>

      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-2 text-[10.5px]">
        <div className="flex flex-wrap items-center gap-2.5 font-mono text-muted-foreground">
          {paper.inspire_recid ? <span>INSPIRE:{paper.inspire_recid}</span> : null}
          {paper.arxiv_id ? <span>arXiv:{paper.arxiv_id}</span> : null}
          {paper.doi ? <span>DOI:{paper.doi}</span> : null}
        </div>
        <Link
          to="/papers/$id"
          params={{ id: paper.canonical_id }}
          className="inline-flex items-center gap-1 font-mono text-[10px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
        >
          Inspect <ArrowUpRight className="h-3 w-3" />
        </Link>
      </div>
    </article>
  );
}
