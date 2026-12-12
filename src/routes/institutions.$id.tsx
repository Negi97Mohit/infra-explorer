import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Building2, ExternalLink } from "lucide-react";
import {
  institutionProfileQueryOptions,
  institutionPublicationsQueryOptions,
} from "@/lib/api/queries";
import { PaperCard } from "@/components/paper-card";

export const Route = createFileRoute("/institutions/$id")({
  head: ({ params }) => ({
    meta: [{ title: `Institution ${params.id} — INFRASCAPE` }],
  }),
  component: InstitutionProfilePage,
});

function InstitutionProfilePage() {
  const { id } = Route.useParams();
  const {
    data: inst,
    isLoading,
    error,
  } = useQuery({
    ...institutionProfileQueryOptions(id),
    retry: false,
  });
  const { data: pubs, isLoading: pubsLoading } = useQuery({
    ...institutionPublicationsQueryOptions(id),
    enabled: Boolean(inst),
    retry: false,
  });

  if (isLoading) {
    return (
      <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
        Loading institution profile...
      </div>
    );
  }

  if (error || !inst) {
    return (
      <div className="space-y-4">
        <Link
          to="/search"
          className="inline-flex items-center gap-1 font-mono text-xs uppercase text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to search
        </Link>
        <div className="border border-destructive/40 bg-destructive/5 p-5 text-sm text-destructive">
          Failed to load institution <code className="font-mono">{id}</code>:{" "}
          {error?.message ?? "Not found"}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <header className="space-y-3 border-b border-rule pb-6">
        <p className="label-micro">Research Institution</p>
        <h1 className="flex items-center gap-2 font-display text-3xl font-black sm:text-4xl">
          <Building2 className="h-7 w-7 text-accent" /> {inst.name}
        </h1>
        <div className="flex flex-wrap gap-3 font-mono text-xs text-muted-foreground">
          {inst.legacy_name ? <span>ICN: {inst.legacy_name}</span> : null}
          {inst.city || inst.country ? (
            <span>{[inst.city, inst.country].filter(Boolean).join(", ")}</span>
          ) : null}
          {inst.ror ? <span>ROR: {inst.ror}</span> : null}
          {inst.inspire_recid ? <span>INSPIRE: {inst.inspire_recid}</span> : null}
        </div>
        <div className="flex flex-wrap gap-3 text-xs">
          {inst.sources.map((s) => (
            <a
              key={`${s.provider}-${s.source_id}`}
              href={s.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 font-mono text-accent hover:underline"
            >
              {s.provider.toUpperCase()} record <ExternalLink className="h-3 w-3" />
            </a>
          ))}
        </div>
      </header>

      <section className="space-y-4">
        <h2 className="font-display text-2xl font-bold">
          Recent Affiliated Publications {pubs ? `(${pubs.total.toLocaleString()})` : ""}
        </h2>
        {pubsLoading ? (
          <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
            Loading publications...
          </p>
        ) : pubs && pubs.items.length > 0 ? (
          <div className="space-y-3">
            {pubs.items.map((p) => (
              <PaperCard key={p.canonical_id} paper={p} />
            ))}
          </div>
        ) : (
          <p className="border border-rule bg-paper p-4 text-xs text-muted-foreground">
            No publications found for this institution.
          </p>
        )}
      </section>
    </div>
  );
}
