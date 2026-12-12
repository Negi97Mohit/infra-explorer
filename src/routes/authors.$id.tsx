import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, User } from "lucide-react";
import { authorProfileQueryOptions, authorPublicationsQueryOptions } from "@/lib/api/queries";
import { PaperCard } from "@/components/paper-card";

export const Route = createFileRoute("/authors/$id")({
  head: ({ params }) => ({
    meta: [{ title: `Author ${params.id} — INFRASCAPE` }],
  }),
  component: AuthorProfilePage,
});

function AuthorProfilePage() {
  const { id } = Route.useParams();
  const {
    data: author,
    isLoading,
    error,
  } = useQuery({
    ...authorProfileQueryOptions(id),
    retry: false,
  });
  const { data: pubs, isLoading: pubsLoading } = useQuery({
    ...authorPublicationsQueryOptions(id),
    enabled: Boolean(author),
    retry: false,
  });

  if (isLoading) {
    return (
      <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
        Loading author profile...
      </div>
    );
  }

  if (error || !author) {
    return (
      <div className="space-y-4">
        <Link
          to="/search"
          className="inline-flex items-center gap-1 font-mono text-xs uppercase text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to search
        </Link>
        <div className="border border-destructive/40 bg-destructive/5 p-5 text-sm text-destructive">
          Failed to load author <code className="font-mono">{id}</code>:{" "}
          {error?.message ?? "Not found"}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <header className="space-y-3 border-b border-rule pb-6">
        <p className="label-micro">Researcher Profile</p>
        <h1 className="flex items-center gap-2 font-display text-3xl font-black sm:text-4xl">
          <User className="h-7 w-7 text-accent" /> {author.name}
        </h1>
        <div className="flex flex-wrap gap-3 font-mono text-xs text-muted-foreground">
          {author.inspire_bai ? <span>BAI: {author.inspire_bai}</span> : null}
          {author.inspire_recid ? <span>INSPIRE: {author.inspire_recid}</span> : null}
          {author.orcid ? <span>ORCID: {author.orcid}</span> : null}
          {author.openalex_id ? <span>OpenAlex: {author.openalex_id}</span> : null}
        </div>
        {author.affiliations.length > 0 ? (
          <div className="flex flex-wrap gap-2 pt-1 text-xs">
            {author.affiliations.map((aff, idx) =>
              aff.canonical_id ? (
                <Link
                  key={`${aff.name}-${idx}`}
                  to="/institutions/$id"
                  params={{ id: aff.canonical_id }}
                  className="border border-rule bg-paper px-2.5 py-1 text-accent hover:border-accent"
                >
                  {aff.name}
                </Link>
              ) : (
                <span
                  key={`${aff.name}-${idx}`}
                  className="border border-rule bg-paper px-2.5 py-1"
                >
                  {aff.name}
                </span>
              ),
            )}
          </div>
        ) : null}
        <div className="flex flex-wrap gap-3 text-xs">
          {author.sources.map((s) => (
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
          Publications {pubs ? `(${pubs.total.toLocaleString()})` : ""}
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
            No publications returned for this author.
          </p>
        )}
      </section>
    </div>
  );
}
