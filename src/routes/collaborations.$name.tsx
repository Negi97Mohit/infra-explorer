import { createFileRoute, Link } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, Users } from "lucide-react";
import { collaborationQueryOptions } from "@/lib/api/queries";
import { PaperCard } from "@/components/paper-card";

export const Route = createFileRoute("/collaborations/$name")({
  head: ({ params }) => ({
    meta: [{ title: `${params.name} Collaboration — INFRASCAPE` }],
  }),
  component: CollaborationPage,
});

function CollaborationPage() {
  const { name } = Route.useParams();
  const { data, isLoading, error } = useQuery({
    ...collaborationQueryOptions(name),
    retry: false,
  });

  if (isLoading) {
    return (
      <div className="border border-rule bg-paper p-6 text-sm text-muted-foreground">
        Loading collaboration profile for {name}...
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="space-y-4">
        <Link
          to="/search"
          className="inline-flex items-center gap-1 font-mono text-xs uppercase text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3.5 w-3.5" /> Back to search
        </Link>
        <div className="border border-destructive/40 bg-destructive/5 p-5 text-sm text-destructive">
          Failed to load collaboration {name}: {error?.message ?? "Not found"}
        </div>
      </div>
    );
  }

  const { profile, publications } = data;

  return (
    <div className="space-y-8">
      <header className="space-y-3 border-b border-rule pb-6">
        <p className="label-micro">Experimental Collaboration</p>
        <h1 className="flex items-center gap-2 font-display text-3xl font-black sm:text-4xl">
          <Users className="h-7 w-7 text-accent" /> {profile.name}
        </h1>
        {profile.long_name ? (
          <p className="text-sm font-medium text-ink-soft">{profile.long_name}</p>
        ) : null}
        {profile.description ? (
          <p className="max-w-3xl text-xs leading-relaxed text-muted-foreground">
            {profile.description}
          </p>
        ) : null}
        <div className="flex flex-wrap gap-3 font-mono text-xs text-muted-foreground">
          {profile.accelerator ? <span>Accelerator: {profile.accelerator}</span> : null}
          <span>Publications: {profile.publication_count.toLocaleString()}</span>
          {profile.urls.map((u) => (
            <a
              key={u}
              href={u}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1 text-accent hover:underline"
            >
              Official site <ExternalLink className="h-3 w-3" />
            </a>
          ))}
        </div>
      </header>

      <section className="space-y-4">
        <h2 className="font-display text-2xl font-bold">Recent Publications</h2>
        <div className="space-y-3">
          {publications.items.map((p) => (
            <PaperCard key={p.canonical_id} paper={p} />
          ))}
        </div>
      </section>
    </div>
  );
}
