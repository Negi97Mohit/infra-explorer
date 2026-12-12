import { createFileRoute } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { Activity, RefreshCw } from "lucide-react";
import { scientificProvidersQueryOptions } from "@/lib/api/queries";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/sources")({
  head: () => ({
    meta: [{ title: "Scientific Data Sources — INFRASCAPE" }],
  }),
  component: SourcesPage,
});

function SourcesPage() {
  const { data, isFetching, error, refetch } = useQuery({
    ...scientificProvidersQueryOptions,
    retry: false,
  });

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-5">
        <div className="space-y-1">
          <p className="label-micro">Live Connector Health</p>
          <h1 className="flex items-center gap-2 font-display text-3xl font-black">
            <Activity className="h-7 w-7 text-accent" /> Scientific Data Sources
          </h1>
          <p className="text-xs text-muted-foreground">
            Real-time health, latency, rate-limit policy, and SQLite HTTP cache status across all 4
            providers.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void refetch()}
          disabled={isFetching}
          className="inline-flex items-center gap-1.5 bg-foreground px-4 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-background disabled:opacity-50"
        >
          <RefreshCw className={cn("h-3.5 w-3.5", isFetching && "animate-spin")} />
          Probe Providers
        </button>
      </header>

      {error ? (
        <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
          Could not reach INFRASCAPE backend: {error.message}
        </div>
      ) : null}

      <div className="grid gap-4 md:grid-cols-2">
        {(data ?? []).map((p) => (
          <div key={p.provider} className="border border-rule bg-paper p-5 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="font-display text-xl font-bold">{p.name}</h2>
              <span
                className={cn(
                  "px-2 py-0.5 font-mono text-[10px] font-bold uppercase",
                  p.status === "healthy"
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-rose-100 text-rose-800",
                )}
              >
                {p.status}
              </span>
            </div>
            <div className="font-mono text-[11px] text-muted-foreground break-all">
              {p.base_url}
            </div>
            <dl className="grid grid-cols-2 gap-2 border-t border-border pt-3">
              <div>
                <dt className="label-micro">Rate Limit</dt>
                <dd className="font-mono text-foreground">{p.rate_limit_rule}</dd>
              </div>
              <div>
                <dt className="label-micro">Probe Latency</dt>
                <dd className="font-mono text-foreground">
                  {p.latency_ms !== null && p.latency_ms !== undefined ? `${p.latency_ms} ms` : "—"}
                </dd>
              </div>
              <div>
                <dt className="label-micro">Cached Responses</dt>
                <dd className="font-mono text-foreground">{p.cache_entries}</dd>
              </div>
              <div>
                <dt className="label-micro">Indexed Sample Total</dt>
                <dd className="font-mono text-foreground">
                  {p.sample_count !== null && p.sample_count !== undefined
                    ? p.sample_count.toLocaleString()
                    : "—"}
                </dd>
              </div>
            </dl>
            {p.error ? (
              <div className="border border-destructive/30 bg-destructive/5 p-2.5 text-destructive">
                {p.error}
              </div>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}
