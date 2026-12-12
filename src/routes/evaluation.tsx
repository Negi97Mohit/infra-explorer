import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Clock, Cpu, Database, Layers } from "lucide-react";
import { retrievalEvaluationQueryOptions, searchCapabilitiesQueryOptions } from "@/lib/api/queries";
import type { RetrievalMethod } from "@/lib/api/infrascape";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/evaluation")({
  head: () => ({
    meta: [{ title: "Retrieval Evaluation — INFRASCAPE" }],
  }),
  component: EvaluationPage,
});

const METHOD_META: Array<{ key: RetrievalMethod; label: string; desc: string }> = [
  {
    key: "bm25",
    label: "BM25 Lexical",
    desc: "BM25Okapi + scientific identifier/phrase tokenizer",
  },
  { key: "dense", label: "Dense Semantic", desc: "SentenceTransformer cosine similarity" },
  { key: "hybrid", label: "Hybrid RRF", desc: "Reciprocal Rank Fusion (1 / (k + rank))" },
  {
    key: "reranked",
    label: "Hybrid + Cross-Encoder",
    desc: "Cross-encoder reranking of top-N hybrid candidates",
  },
];

function EvaluationPage() {
  const evalQuery = useQuery({
    ...retrievalEvaluationQueryOptions,
    retry: false,
  });
  const capsQuery = useQuery({
    ...searchCapabilitiesQueryOptions,
    retry: false,
  });

  const report = evalQuery.data;
  const caps = capsQuery.data;

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1.5">
          <p className="label-micro">Reproducible IR Benchmark</p>
          <h1 className="font-display text-3xl font-black sm:text-4xl">
            Retrieval Evaluation Dashboard
          </h1>
          <p className="max-w-2xl text-xs leading-relaxed text-muted-foreground">
            Measured comparison across BM25 lexical search, dense vector embeddings, Reciprocal Rank
            Fusion, and cross-encoder reranking over real INSPIRE-HEP publication records.
          </p>
        </div>

        <Link
          to="/search"
          search={{ mode: "compare", q: "Higgs boson ATLAS 125 GeV" }}
          className="inline-flex items-center gap-1.5 border border-foreground bg-foreground px-4 py-2 font-mono text-[11px] font-semibold uppercase tracking-[0.14em] text-background hover:opacity-85"
        >
          <Layers className="h-3.5 w-3.5" /> Interactive Compare
        </Link>
      </header>

      {/* Live Index Capabilities */}
      {caps ? (
        <section className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="border border-rule bg-paper p-4">
            <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              <Database className="h-3.5 w-3.5 text-accent" /> Local Vector Store
            </div>
            <div className="mt-1.5 font-display text-xl font-bold">{caps.vector_backend}</div>
            <div className="mt-1 font-mono text-[11px] text-muted-foreground">
              sqlite-vec:{" "}
              {caps.sqlite_vec_available ? (caps.sqlite_vec_version ?? "enabled") : "fallback"}
            </div>
          </div>
          <div className="border border-rule bg-paper p-4">
            <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              <Cpu className="h-3.5 w-3.5 text-accent" /> Embedding Model
            </div>
            <div
              className="mt-1.5 truncate font-mono text-sm font-bold"
              title={caps.embedding_model}
            >
              {caps.embedding_model}
            </div>
            <div className="mt-1 font-mono text-[11px] text-muted-foreground">
              {caps.embedded_count}/{caps.corpus_size} docs · batch {caps.embedding_batch_size}
            </div>
          </div>
          <div className="border border-rule bg-paper p-4">
            <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              <Layers className="h-3.5 w-3.5 text-accent" /> Cross-Encoder Reranker
            </div>
            <div
              className="mt-1.5 truncate font-mono text-sm font-bold"
              title={caps.reranker_model}
            >
              {caps.reranker_model}
            </div>
            <div className="mt-1 font-mono text-[11px] text-muted-foreground">
              RRF k={caps.rrf_k} · Top-N={caps.reranker_top_n}
            </div>
          </div>
          <div className="border border-rule bg-paper p-4">
            <div className="flex items-center gap-1.5 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground">
              <Clock className="h-3.5 w-3.5 text-accent" /> Benchmark Status
            </div>
            <div className="mt-1.5 font-display text-xl font-bold">
              {report?.status ?? (evalQuery.isLoading ? "Loading..." : "Unknown")}
            </div>
            <div className="mt-1 font-mono text-[11px] text-muted-foreground">
              {report?.executed_at ? new Date(report.executed_at).toLocaleString() : "Not yet run"}
            </div>
          </div>
        </section>
      ) : null}

      {evalQuery.isLoading ? (
        <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
          Loading evaluation report...
        </div>
      ) : null}

      {evalQuery.error ? (
        <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
          Failed to load evaluation report: {evalQuery.error.message}
        </div>
      ) : null}

      {report && report.status === "NOT_EXECUTED" ? (
        <div className="border border-amber-500/40 bg-amber-500/10 p-6 space-y-2">
          <div className="flex items-center gap-2 font-mono text-xs font-bold uppercase text-amber-700 dark:text-amber-400">
            <AlertTriangle className="h-4 w-4" /> Status: NOT_EXECUTED
          </div>
          <p className="text-sm text-foreground">{report.message}</p>
        </div>
      ) : null}

      {report && report.status === "EXECUTED" && report.summary ? (
        <div className="space-y-8">
          <section className="flex flex-wrap items-center justify-between gap-3 border border-rule bg-paper px-4 py-3 text-xs font-mono">
            <div className="flex items-center gap-2 text-emerald-700 dark:text-emerald-400">
              <CheckCircle2 className="h-4 w-4" />
              <span>
                <strong>EXECUTED</strong> · Dataset{" "}
                <strong className="text-foreground">{report.dataset?.name}</strong> v
                {report.dataset?.version} ({report.dataset?.corpus_size} real papers ·{" "}
                {report.dataset?.query_count} queries)
              </span>
            </div>
            {report.configuration ? (
              <div className="text-muted-foreground">
                {report.configuration.embedding_model} ({report.configuration.embedding_dimensions}
                d) + {report.configuration.reranker_model} · {report.configuration.vector_backend}
              </div>
            ) : null}
          </section>

          {/* Metrics Comparison Table */}
          <section className="overflow-x-auto border border-rule bg-paper">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-rule bg-secondary/40 font-mono text-[10.5px] uppercase tracking-[0.1em] text-muted-foreground">
                <tr>
                  <th className="px-4 py-3">Method</th>
                  <th className="px-3 py-3 text-right">Recall@5</th>
                  <th className="px-3 py-3 text-right">Recall@10</th>
                  <th className="px-3 py-3 text-right">Precision@5</th>
                  <th className="px-3 py-3 text-right">MRR@10</th>
                  <th className="px-3 py-3 text-right">nDCG@10</th>
                  <th className="px-3 py-3 text-right">Mean Latency</th>
                  <th className="px-3 py-3 text-right">p95 Latency</th>
                  <th className="px-3 py-3 text-right">Rerank Mean</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border font-mono">
                {METHOD_META.map(({ key, label, desc }) => {
                  const row = report.summary![key];
                  return (
                    <tr key={key} className="hover:bg-secondary/20">
                      <td className="px-4 py-3 font-sans">
                        <div className="font-semibold text-foreground">{label}</div>
                        <div className="text-[11px] text-muted-foreground">{desc}</div>
                      </td>
                      <td className="px-3 py-3 text-right font-semibold">
                        {row.recall_at_5.toFixed(4)}
                      </td>
                      <td className="px-3 py-3 text-right">{row.recall_at_10.toFixed(4)}</td>
                      <td className="px-3 py-3 text-right">{row.precision_at_5.toFixed(4)}</td>
                      <td className="px-3 py-3 text-right">{row.mrr.toFixed(4)}</td>
                      <td className="px-3 py-3 text-right font-bold text-accent">
                        {row.ndcg_at_10.toFixed(4)}
                      </td>
                      <td className="px-3 py-3 text-right">
                        {row.retrieval_latency_mean_ms.toFixed(1)} ms
                      </td>
                      <td className="px-3 py-3 text-right">
                        {row.retrieval_latency_p95_ms.toFixed(1)} ms
                      </td>
                      <td className="px-3 py-3 text-right">
                        {key === "reranked" ? (
                          <span
                            className={cn(
                              row.reranker_applied_queries === row.query_count
                                ? "text-emerald-700 dark:text-emerald-400"
                                : "text-amber-700 dark:text-amber-400",
                            )}
                          >
                            {row.reranking_latency_mean_ms.toFixed(1)} ms (
                            {row.reranker_applied_queries}/{row.query_count})
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </section>

          {/* Per-Query Breakdown */}
          {report.per_query ? (
            <section className="space-y-3">
              <h2 className="font-display text-xl font-bold">Per-Query nDCG@10 Breakdown</h2>
              <div className="overflow-x-auto border border-rule bg-paper">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-rule bg-secondary/40 font-mono text-[10.5px] uppercase text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2.5">ID</th>
                      <th className="px-3 py-2.5">Query</th>
                      <th className="px-3 py-2.5 text-right">BM25</th>
                      <th className="px-3 py-2.5 text-right">Dense</th>
                      <th className="px-3 py-2.5 text-right">Hybrid RRF</th>
                      <th className="px-3 py-2.5 text-right">Reranked</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.per_query.bm25.map((qrow, idx) => (
                      <tr key={qrow.query_id} className="hover:bg-secondary/20">
                        <td className="px-3 py-2 font-mono text-[11px] font-semibold">
                          {qrow.query_id}
                        </td>
                        <td className="px-3 py-2 text-foreground">{qrow.query}</td>
                        <td className="px-3 py-2 text-right font-mono">
                          {report.per_query!.bm25[idx]?.metrics.ndcg_at_10.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {report.per_query!.dense[idx]?.metrics.ndcg_at_10.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono">
                          {report.per_query!.hybrid[idx]?.metrics.ndcg_at_10.toFixed(3)}
                        </td>
                        <td className="px-3 py-2 text-right font-mono font-semibold text-accent">
                          {report.per_query!.reranked[idx]?.metrics.ndcg_at_10.toFixed(3)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
