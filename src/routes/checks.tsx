import { createFileRoute } from "@tanstack/react-router";
import { useQueryClient, useSuspenseQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import {
  ShieldCheck,
  AlertTriangle,
  CheckCircle2,
  XCircle,
  RefreshCw,
  Play,
  Clock,
} from "lucide-react";
import { snapshotQueryOptions, validationQueryOptions } from "@/lib/queries";
import { refreshSnapshot } from "@/lib/pipeline.functions";
import { cn } from "@/lib/utils";
import type { ValidationCheck } from "@/lib/pipeline/validation";

const TITLE = "Quality & Pipeline Audit — CERN CRIC Technical POC";
const DESC =
  "Operational integrity, data quality sanitization log, adapter health and pipeline validation for WLCG multi-source federation.";

export const Route = createFileRoute("/checks")({
  loader: async ({ context }) => {
    await Promise.all([
      context.queryClient.ensureQueryData(snapshotQueryOptions),
      context.queryClient.ensureQueryData(validationQueryOptions),
    ]);
  },
  head: () => ({
    meta: [
      { title: TITLE },
      { name: "description", content: DESC },
      { property: "og:title", content: TITLE },
      { property: "og:description", content: DESC },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: ChecksPage,
});

function ChecksPage() {
  const queryClient = useQueryClient();
  const { data: snapshot } = useSuspenseQuery(snapshotQueryOptions);
  const { data: report } = useSuspenseQuery(validationQueryOptions);
  const [isRunning, setIsRunning] = useState(false);
  const [runError, setRunError] = useState<string | null>(null);

  const qualityFindings = useMemo(
    () =>
      snapshot.records
        .flatMap((r) =>
          r.quality.map((q, idx) => ({
            id: `${r.source_id}-${q.field}-${idx}`,
            source: r.provider.toUpperCase(),
            recordId: `${r.name} (${r.source_id})`,
            issueType: q.field,
            description: q.message,
            level: q.level,
          })),
        )
        .slice(0, 50),
    [snapshot.records],
  );

  async function triggerPipelineRun() {
    setIsRunning(true);
    setRunError(null);
    try {
      await refreshSnapshot();
      await queryClient.invalidateQueries({ queryKey: ["wlcg"] });
    } catch (err) {
      setRunError(err instanceof Error ? err.message : String(err));
    } finally {
      setIsRunning(false);
    }
  }

  return (
    <div className="space-y-8">
      {/* Header */}
      <header className="space-y-2 border-b border-rule pb-6">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded text-[10px] font-mono font-bold bg-accent/15 text-accent border border-accent/30 uppercase tracking-wider">
          Data Integrity & Ingestion Operations
        </div>
        <h1 className="font-display text-4xl font-black sm:text-5xl text-foreground">
          Quality & Pipeline <em className="font-normal italic text-accent">Audit</em>
        </h1>
        <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">
          Real distributed infrastructure data is never perfectly clean. This audit view
          demonstrates proactive sanitization (such as GOCDB Record #42 whitespace handling),
          adapter collector health, and formal invariant validation across the catalogue.
        </p>
      </header>

      {/* ========================================================================= */}
      {/* 1. INTERACTIVE PIPELINE RUN CONTROL & ADAPTER STATUS                      */}
      {/* ========================================================================= */}
      <section className="p-5 border border-rule bg-card rounded space-y-4 shadow-sm">
        <div className="flex flex-wrap justify-between items-center gap-4">
          <div>
            <h2 className="font-display text-xl font-bold text-foreground flex items-center gap-2">
              <RefreshCw className={cn("h-4 w-4 text-accent", isRunning && "animate-spin")} />
              Multi-Source Pipeline Orchestrator
            </h2>
            <p className="text-xs text-muted-foreground mt-0.5">
              Triggers live server-side ingestion from GOCDB &amp; OSG (plus BDII snapshot/bridge),
              validation, and reconciliation.
            </p>
          </div>
          <div className="flex items-center gap-3">
            {isRunning ? (
              <div className="flex items-center gap-2 text-xs font-semibold text-accent bg-accent/10 px-3 py-1.5 rounded border border-accent/20 animate-pulse">
                <span className="h-2 w-2 rounded-full bg-accent animate-ping" />
                Refreshing live feeds on server...
              </div>
            ) : (
              <div
                className="text-xs text-muted-foreground flex items-center gap-1"
                suppressHydrationWarning
              >
                <Clock className="h-3 w-3" />
                Last built:{" "}
                <span className="font-mono font-semibold text-foreground">{snapshot.built_at}</span>
              </div>
            )}
            <button
              onClick={triggerPipelineRun}
              disabled={isRunning}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-foreground text-background hover:bg-foreground/90 disabled:opacity-50 text-xs font-semibold uppercase tracking-wider rounded transition-colors cursor-pointer"
            >
              <Play className="h-3.5 w-3.5" />
              {isRunning ? "Executing..." : "Refresh Live Pipeline"}
            </button>
          </div>
        </div>

        {runError ? (
          <div className="p-3 border border-destructive/40 bg-destructive/10 text-xs text-destructive rounded">
            Refresh failed: {runError}
          </div>
        ) : null}

        {/* Adapters Health Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2">
          {snapshot.providers.map((adapter) => (
            <div
              key={adapter.provider}
              className="p-3.5 border border-rule bg-background rounded space-y-2"
            >
              <div className="flex justify-between items-center">
                <span className="font-mono text-xs font-bold text-foreground uppercase tracking-wider">
                  {adapter.label}
                </span>
                <span
                  className={cn(
                    "px-2 py-0.5 rounded text-[10px] font-bold",
                    adapter.status === "healthy"
                      ? "bg-emerald-100 text-emerald-800"
                      : adapter.status === "degraded"
                        ? "bg-amber-100 text-amber-800"
                        : "bg-rose-100 text-rose-800",
                  )}
                >
                  {adapter.status.toUpperCase()} · {adapter.mode.toUpperCase()}
                </span>
              </div>
              <div className="font-mono text-[11px] text-muted-foreground truncate">
                {adapter.endpoint}
              </div>
              <div className="flex justify-between items-center text-xs pt-1 border-t border-rule/60">
                <span className="text-muted-foreground">Ingested:</span>
                <span className="font-mono font-bold text-foreground">
                  {adapter.record_count} records
                  {adapter.latency_ms !== null ? ` (${adapter.latency_ms}ms)` : ""}
                </span>
              </div>
              {adapter.note ? (
                <div className="text-[11px] text-muted-foreground bg-card p-2 rounded border border-rule/40">
                  {adapter.note}
                </div>
              ) : null}
            </div>
          ))}
        </div>
      </section>

      {/* ========================================================================= */}
      {/* 2. INGESTION DATA QUALITY & SANITIZATION AUDIT LOG                         */}
      {/* ========================================================================= */}
      <section className="border border-rule bg-card rounded overflow-hidden">
        <div className="p-4 border-b border-rule bg-secondary/30">
          <h2 className="font-display text-lg font-bold text-foreground">
            Ingestion Data Quality &amp; Sanitization Log
          </h2>
          <p className="text-xs text-muted-foreground">
            Real production anomalies caught and sanitized during collector execution without
            dropping sites.
          </p>
        </div>

        <table className="w-full text-left text-xs border-collapse">
          <thead className="bg-secondary/50 text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
            <tr>
              <th className="p-3 border-b border-rule">Catalogue</th>
              <th className="p-3 border-b border-rule">Target Record</th>
              <th className="p-3 border-b border-rule">Field</th>
              <th className="p-3 border-b border-rule">Observed Finding</th>
              <th className="p-3 border-b border-rule text-right">Severity</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {qualityFindings.length === 0 ? (
              <tr>
                <td colSpan={5} className="p-4 text-center text-muted-foreground">
                  No ingestion quality findings recorded in the current snapshot.
                </td>
              </tr>
            ) : (
              qualityFindings.map((log) => (
                <tr key={log.id} className="hover:bg-accent/5 transition-colors">
                  <td className="p-3 font-mono font-bold text-foreground">{log.source}</td>
                  <td className="p-3 font-mono text-accent">{log.recordId}</td>
                  <td className="p-3 font-mono font-semibold text-foreground">{log.issueType}</td>
                  <td className="p-3 text-muted-foreground">{log.description}</td>
                  <td className="p-3 text-right">
                    <span
                      className={cn(
                        "px-2 py-0.5 rounded text-[10px] font-bold uppercase",
                        log.level === "error"
                          ? "bg-rose-100 text-rose-800"
                          : log.level === "warning"
                            ? "bg-amber-100 text-amber-800"
                            : "bg-emerald-100 text-emerald-800",
                      )}
                    >
                      {log.level}
                    </span>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </section>

      {/* ========================================================================= */}
      {/* 3. POST-UNIFICATION INTEGRITY CHECKS (FULL AUDIT DETAILS)                 */}
      {/* ========================================================================= */}
      <section className="space-y-4">
        <div className="flex justify-between items-end border-b border-rule pb-2">
          <div>
            <h2 className="font-display text-xl font-bold text-foreground">
              Formal Invariant Checks
            </h2>
            <p className="text-xs text-muted-foreground">
              Server-side verification answering whether records were dropped, duplicated, or merged
              without evidence.
            </p>
          </div>
          <div className="flex gap-2">
            <span className="px-2.5 py-1 bg-emerald-100 text-emerald-800 rounded font-mono text-xs font-bold">
              {report.passed} PASSED
            </span>
            <span className="px-2.5 py-1 bg-amber-100 text-amber-800 rounded font-mono text-xs font-bold">
              {report.warned} WARNINGS
            </span>
            {report.failed > 0 && (
              <span className="px-2.5 py-1 bg-rose-100 text-rose-800 rounded font-mono text-xs font-bold">
                {report.failed} FAILED
              </span>
            )}
          </div>
        </div>

        <div className="grid gap-4">
          {report.checks.map((check) => (
            <CheckCard key={check.id} check={check} />
          ))}
        </div>
      </section>
    </div>
  );
}

function CheckCard({ check }: { check: ValidationCheck }) {
  const Icon = {
    pass: CheckCircle2,
    warn: AlertTriangle,
    fail: XCircle,
  }[check.status];

  const iconColor = {
    pass: "text-emerald-700",
    warn: "text-amber-700",
    fail: "text-rose-700",
  }[check.status];

  const borderColor = {
    pass: "border-rule",
    warn: "border-amber-400/60 bg-amber-50/15",
    fail: "border-rose-400/60 bg-rose-50/15",
  }[check.status];

  return (
    <div className={cn("border bg-card p-5 rounded space-y-3 shadow-xs", borderColor)}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <Icon className={cn("mt-0.5 h-5 w-5 shrink-0", iconColor)} />
          <div>
            <div className="flex items-center gap-2">
              <h3 className="font-display text-base font-bold text-foreground">{check.title}</h3>
              <span className="font-mono text-[10px] text-muted-foreground">({check.id})</span>
            </div>
            <p className="text-xs text-muted-foreground mt-0.5">{check.question}</p>
          </div>
        </div>
        <span
          className={cn(
            "border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-[0.14em] rounded",
            check.status === "pass"
              ? "border-emerald-700/30 bg-emerald-700/10 text-emerald-700"
              : check.status === "warn"
                ? "border-amber-700/30 bg-amber-700/10 text-amber-700"
                : "border-rose-700/30 bg-rose-700/10 text-rose-700",
          )}
        >
          {check.status.toUpperCase()}
        </span>
      </div>

      <div className="text-xs leading-relaxed text-foreground font-medium bg-background/60 p-2.5 rounded border border-rule/50">
        {check.summary}
      </div>

      {check.samples && check.samples.length > 0 && (
        <div className="border-t border-rule pt-3 space-y-2">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
            {check.count > check.samples.length
              ? `Flagged Records (Showing first ${check.samples.length} of ${check.count}):`
              : `Flagged Records (${check.count}):`}
          </p>
          <div className="space-y-1.5 font-mono text-xs">
            {check.samples.map((s, i) => (
              <div
                key={i}
                className="p-2 bg-background rounded border border-rule/50 flex flex-col sm:flex-row sm:justify-between sm:items-center gap-1"
              >
                <span className="font-bold text-accent">{s.label}</span>
                <span className="text-muted-foreground text-[11px]">{s.detail}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
