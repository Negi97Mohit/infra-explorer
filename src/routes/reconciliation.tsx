import { createFileRoute, Link } from "@tanstack/react-router";
import { useSuspenseQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { ArrowRight, CheckCircle2, ShieldCheck, FileCode, Split } from "lucide-react";
import { snapshotQueryOptions } from "@/lib/queries";
import { ConfidenceBadge } from "@/components/confidence-badge";
import { ProviderBadges } from "@/components/provider-badge";
import { ScoringGuide } from "@/components/scoring-guide";
import { cn } from "@/lib/utils";
import type { ConfidenceBand, ReconciledSite } from "@/lib/pipeline/models";

export const Route = createFileRoute("/reconciliation")({
  loader: ({ context }) => context.queryClient.ensureQueryData(snapshotQueryOptions),
  head: () => ({
    meta: [
      { title: "Reconciliation Inspector — CERN CRIC Technical POC" },
      {
        name: "description",
        content:
          "Explainable multi-source entity reconciliation: live GOCDB ↔ BDII evidence scoring, conflict handling, and canonical identity formation.",
      },
      { property: "og:title", content: "Reconciliation Inspector — CERN CRIC Technical POC" },
      {
        property: "og:description",
        content:
          "Explainable multi-source entity reconciliation: live GOCDB ↔ BDII evidence scoring, conflict handling, and canonical identity formation.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: ReconciliationPage,
});

function ReconciliationPage() {
  const { data: snapshot } = useSuspenseQuery(snapshotQueryOptions);
  const [filter, setFilter] = useState<ConfidenceBand | "all">("all");
  const [inspectorTab, setInspectorTab] = useState<"evidence" | "conflicts" | "canonical">(
    "evidence",
  );

  const sites = snapshot.sites;

  const matched = useMemo(() => sites.filter((s) => s.providers.length >= 2), [sites]);

  const featuredSite = useMemo(
    () => matched.find((s) => s.canonical_id === "site:iisas-bratislava") ?? matched[0] ?? null,
    [matched],
  );

  const gocdbRec = featuredSite?.records.find((r) => r.provider === "gocdb");
  const bdiiRec = featuredSite?.records.find((r) => r.provider === "bdii");

  const shown = useMemo(
    () => (filter === "all" ? matched : matched.filter((s) => s.confidence === filter)),
    [matched, filter],
  );

  return (
    <div className="space-y-8">
      {/* Header */}
      <header className="space-y-2 border-b border-rule pb-6">
        <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded text-[10px] font-mono font-bold bg-accent/15 text-accent border border-accent/30 uppercase tracking-wider">
          Evidence-Based Entity Resolution Engine
        </div>
        <h1 className="font-display text-4xl font-black text-foreground">
          Reconciliation <em className="font-normal italic text-accent">Inspector</em>
        </h1>
        <p className="max-w-3xl text-sm text-muted-foreground">
          CRIC does not replace source catalogues; it aggregates and resolves distributed identities
          using deterministic, auditable evidence. Below is the live verification of{" "}
          <strong>IISAS-Bratislava</strong> across GOCDB and BDII, followed by the global catalogue
          reconciliation inventory.
        </p>
      </header>

      {/* ========================================================================= */}
      {/* CENTERPIECE HERO: FEATURED LIVE RECONCILIATION                            */}
      {/* ========================================================================= */}
      {featuredSite ? (
        <section className="border-2 border-accent/40 bg-card rounded p-6 shadow-sm space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4 border-b border-rule pb-4">
            <div>
              <div className="flex items-center gap-2">
                <span className="px-2 py-0.5 text-[10px] font-mono font-bold bg-emerald-600 text-white rounded">
                  VERIFIED SNAPSHOT MATCH
                </span>
                <span className="font-mono text-xs text-accent font-semibold">
                  {featuredSite.canonical_id}
                </span>
              </div>
              <h2 className="text-2xl font-display font-black text-foreground mt-1">
                {featuredSite.name} Reconciliation
              </h2>
              <p className="text-xs text-muted-foreground">
                Federating {featuredSite.source_ids.join(" + ")} via deterministic evidence scoring.
              </p>
            </div>
            <div className="text-right">
              <div className="text-4xl font-display font-black text-emerald-600 tracking-tight">
                {featuredSite.score}{" "}
                <span className="text-lg font-normal text-muted-foreground">/ 100</span>
              </div>
              <div className="mt-1 flex justify-end">
                <ConfidenceBadge confidence={featuredSite.confidence} score={featuredSite.score} />
              </div>
            </div>
          </div>

          {/* Side-by-Side Raw Sources */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
            {gocdbRec ? (
              <div className="border border-blue-200 bg-blue-50/40 p-4 rounded space-y-2">
                <div className="flex justify-between items-center pb-2 border-b border-blue-200">
                  <span className="font-bold uppercase tracking-wider text-blue-900 flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full bg-blue-600" />
                    Source A: GOCDB (EGI)
                  </span>
                  <span className="font-mono text-[11px] text-blue-800 font-semibold">
                    ID: {gocdbRec.source_id}
                  </span>
                </div>
                <div className="grid grid-cols-[110px_1fr] gap-1 py-1">
                  <span className="text-muted-foreground">Name:</span>
                  <span className="font-mono font-bold text-foreground">{gocdbRec.name}</span>
                  <span className="text-muted-foreground">Country:</span>
                  <span className="text-foreground">
                    {gocdbRec.country ?? "—"}{" "}
                    {gocdbRec.country_code ? `(${gocdbRec.country_code})` : ""}
                  </span>
                  <span className="text-muted-foreground">ROC:</span>
                  <span className="font-mono text-foreground">{gocdbRec.raw["ROC"] || "—"}</span>
                  <span className="text-muted-foreground">GIIS URL:</span>
                  <span className="font-mono text-muted-foreground truncate">
                    {gocdbRec.endpoints[0] ?? "—"}
                  </span>
                </div>
              </div>
            ) : null}

            {bdiiRec ? (
              <div className="border border-purple-200 bg-purple-50/40 p-4 rounded space-y-2">
                <div className="flex justify-between items-center pb-2 border-b border-purple-200">
                  <span className="font-bold uppercase tracking-wider text-purple-900 flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full bg-purple-600" />
                    Source B: BDII (GLUE2)
                  </span>
                  <span className="font-mono text-[11px] text-purple-800 font-semibold">
                    {bdiiRec.source_id}
                  </span>
                </div>
                <div className="grid grid-cols-[120px_1fr] gap-1 py-1">
                  <span className="text-muted-foreground">GLUE2DomainID:</span>
                  <span className="font-mono font-bold text-foreground">{bdiiRec.name}</span>
                  <span className="text-muted-foreground">Description:</span>
                  <span className="text-foreground italic">{bdiiRec.description ?? "—"}</span>
                  <span className="text-muted-foreground">Country:</span>
                  <span className="text-foreground">{bdiiRec.country ?? "—"}</span>
                  <span className="text-muted-foreground">Coordinates:</span>
                  <span className="font-mono text-foreground">
                    {bdiiRec.latitude !== undefined && bdiiRec.longitude !== undefined
                      ? `${bdiiRec.latitude.toFixed(3)}, ${bdiiRec.longitude.toFixed(3)} (${bdiiRec.coordinate_precision})`
                      : "—"}
                  </span>
                </div>
              </div>
            ) : null}
          </div>

          {/* Tab Controls for Detailed Inspection */}
          <div className="space-y-4">
            <div className="flex border-b border-rule gap-2 text-xs font-semibold">
              <button
                onClick={() => setInspectorTab("evidence")}
                className={cn(
                  "px-4 py-2 border-b-2 flex items-center gap-1.5 transition-colors",
                  inspectorTab === "evidence"
                    ? "border-accent text-accent font-bold"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                Evidence Weight Calculation (+{featuredSite.score})
              </button>
              <button
                onClick={() => setInspectorTab("conflicts")}
                className={cn(
                  "px-4 py-2 border-b-2 flex items-center gap-1.5 transition-colors",
                  inspectorTab === "conflicts"
                    ? "border-accent text-accent font-bold"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                <Split className="h-3.5 w-3.5" />
                Conflicts ({featuredSite.conflicts.length})
              </button>
              <button
                onClick={() => setInspectorTab("canonical")}
                className={cn(
                  "px-4 py-2 border-b-2 flex items-center gap-1.5 transition-colors",
                  inspectorTab === "canonical"
                    ? "border-accent text-accent font-bold"
                    : "border-transparent text-muted-foreground hover:text-foreground",
                )}
              >
                <FileCode className="h-3.5 w-3.5" />
                Canonical ReconciledSite JSON
              </button>
            </div>

            {inspectorTab === "evidence" && (
              <div className="space-y-3">
                <table className="w-full text-left text-xs border border-rule">
                  <thead className="bg-card text-muted-foreground uppercase font-semibold text-[10px]">
                    <tr>
                      <th className="p-2.5 border-b border-rule">Signal</th>
                      <th className="p-2.5 border-b border-rule">Verification Detail</th>
                      <th className="p-2.5 border-b border-rule text-center">Score Weight</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {featuredSite.evidence.map((ev) => (
                      <tr key={ev.signal} className="hover:bg-card/50">
                        <td className="p-2.5 font-mono font-bold text-foreground">{ev.signal}</td>
                        <td className="p-2.5 text-foreground">{ev.detail}</td>
                        <td className="p-2.5 font-mono font-bold text-emerald-600 text-center text-sm">
                          {ev.points > 0 ? `+${ev.points}` : ev.points} pts
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {inspectorTab === "conflicts" && (
              <div className="space-y-3 text-xs">
                {featuredSite.conflicts.length === 0 ? (
                  <p className="text-muted-foreground p-3 border border-rule rounded">
                    No field-level conflicts detected across participating sources for{" "}
                    {featuredSite.name}.
                  </p>
                ) : (
                  featuredSite.conflicts.map((c, idx) => (
                    <div
                      key={idx}
                      className="p-4 border border-amber-300 bg-amber-50/60 rounded space-y-2"
                    >
                      <div className="flex justify-between items-center">
                        <span className="font-bold text-amber-900 uppercase font-mono">
                          Disagreement: {c.field}
                        </span>
                        <span className="px-2 py-0.5 bg-amber-100 text-amber-900 rounded font-bold text-[10px] uppercase">
                          {c.status}
                        </span>
                      </div>
                      <div className="space-y-1 font-mono text-[11px]">
                        {c.values.map((v, vi) => (
                          <div key={vi}>
                            <strong>{v.provider.toUpperCase()}</strong> ({v.source_id}): {v.value}
                          </div>
                        ))}
                      </div>
                      {c.resolution ? <div className="text-foreground">{c.resolution}</div> : null}
                    </div>
                  ))
                )}
              </div>
            )}

            {inspectorTab === "canonical" && (
              <div className="bg-slate-950 text-emerald-400 p-4 rounded font-mono text-xs overflow-x-auto max-h-96 border border-rule">
                <pre>{JSON.stringify(featuredSite, null, 2)}</pre>
              </div>
            )}
          </div>
        </section>
      ) : (
        <section className="border border-rule bg-card p-6 rounded text-sm text-muted-foreground">
          No multi-source matches are currently available in the snapshot. Check provider health on
          the Quality Audit page.
        </section>
      )}

      {/* ========================================================================= */}
      {/* GLOBAL RECONCILIATION INVENTORY                                           */}
      {/* ========================================================================= */}
      <div className="space-y-4 pt-4 border-t border-rule">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 className="text-xl font-display font-black text-foreground">
              Catalogue Match Inventory
            </h2>
            <p className="text-xs text-muted-foreground">
              {matched.length} centres verified across multiple catalogues.
            </p>
          </div>

          <div className="flex flex-wrap gap-1">
            {(["all", "HIGH", "MEDIUM", "REVIEW"] as const).map((b) => (
              <button
                key={b}
                onClick={() => setFilter(b)}
                className={cn(
                  "border px-3 py-1.5 text-[10px] font-semibold uppercase tracking-[0.12em] transition-colors rounded-sm",
                  filter === b
                    ? "border-accent bg-accent text-accent-foreground"
                    : "border-border text-muted-foreground hover:text-foreground",
                )}
              >
                {b === "all" ? "All matches" : b}
              </button>
            ))}
          </div>
        </div>

        <div className="grid gap-4">
          {shown.map((site) => (
            <SiteReconciliationCard key={site.canonical_id} site={site} />
          ))}
        </div>
      </div>

      <section className="border border-rule bg-card p-5 rounded">
        <ScoringGuide />
      </section>
    </div>
  );
}

function SiteReconciliationCard({ site }: { site: ReconciledSite }) {
  return (
    <div className="border border-rule bg-card p-5 rounded space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h3 className="font-display text-xl font-bold text-foreground">{site.name}</h3>
          <p className="font-mono text-[11px] text-muted-foreground">{site.canonical_id}</p>
        </div>
        <div className="flex items-center gap-2">
          <ProviderBadges providers={site.providers} />
          <ConfidenceBadge confidence={site.confidence} score={site.score} />
        </div>
      </div>

      <div className="space-y-2">
        {site.evidence.length > 0 ? (
          site.evidence.map((ev, i) => (
            <div
              key={i}
              className="flex items-start gap-3 border border-rule bg-background p-3 rounded"
            >
              <div
                className={cn(
                  "flex h-6 w-8 shrink-0 items-center justify-center font-mono text-[10px] font-bold rounded",
                  ev.points > 0
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-destructive/10 text-destructive",
                )}
              >
                +{ev.points}
              </div>
              <div className="min-w-0 flex-1 text-xs">
                <div className="font-semibold text-foreground">{ev.signal}</div>
                <div className="text-muted-foreground">{ev.detail}</div>
              </div>
            </div>
          ))
        ) : (
          <p className="text-xs text-muted-foreground">
            Single-source centre; no cross-provider evidence.
          </p>
        )}
      </div>

      <Link
        to="/sites/$id"
        params={{ id: site.canonical_id.replace("site:", "") }}
        className="inline-flex items-center gap-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-accent hover:underline"
      >
        Inspect centre provenance <ArrowRight className="h-3 w-3" />
      </Link>
    </div>
  );
}
