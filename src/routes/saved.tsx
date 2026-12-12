import { createFileRoute, Link } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, Clock, Trash2 } from "lucide-react";
import { savedPapersQueryOptions, searchHistoryQueryOptions } from "@/lib/api/queries";
import { removeSavedPaper } from "@/lib/api/infrascape";

export const Route = createFileRoute("/saved")({
  head: () => ({
    meta: [{ title: "Saved Publications & Search History — INFRASCAPE" }],
  }),
  component: SavedAndHistoryPage,
});

function SavedAndHistoryPage() {
  const queryClient = useQueryClient();
  const { data: saved, error: savedError } = useQuery({
    ...savedPapersQueryOptions,
    retry: false,
  });
  const { data: history } = useQuery({
    ...searchHistoryQueryOptions,
    retry: false,
  });

  const deleteMutation = useMutation({
    mutationFn: (canonicalId: string) => removeSavedPaper(canonicalId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["infrascape", "saved"] });
    },
  });

  return (
    <div className="space-y-10">
      <header className="space-y-1 border-b border-rule pb-5">
        <p className="label-micro">Research Workspace</p>
        <h1 className="font-display text-3xl font-black">
          Saved Publications &amp; Search History
        </h1>
      </header>

      {savedError ? (
        <div className="border border-destructive/40 bg-destructive/5 p-4 text-sm text-destructive">
          Could not reach INFRASCAPE backend: {savedError.message}
        </div>
      ) : null}

      <section className="grid gap-8 lg:grid-cols-2">
        <div className="space-y-3">
          <h2 className="flex items-center gap-2 font-display text-2xl font-bold">
            <Bookmark className="h-5 w-5 text-accent" /> Saved Publications ({saved?.length ?? 0})
          </h2>
          <div className="divide-y divide-border border border-rule bg-paper">
            {saved && saved.length > 0 ? (
              saved.map((entry) => (
                <div
                  key={entry.canonical_id}
                  className="flex items-start justify-between gap-3 p-4 text-xs"
                >
                  <div className="space-y-1">
                    <Link
                      to="/papers/$id"
                      params={{ id: entry.canonical_id }}
                      className="font-display text-base font-bold text-foreground hover:text-accent"
                    >
                      {entry.title ?? entry.canonical_id}
                    </Link>
                    <div className="font-mono text-[10px] text-muted-foreground">
                      {entry.canonical_id} · saved {entry.saved_at}
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={() => deleteMutation.mutate(entry.canonical_id)}
                    aria-label={`Remove ${entry.canonical_id}`}
                    className="border border-rule p-1.5 text-muted-foreground hover:text-destructive"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))
            ) : (
              <p className="p-4 text-xs text-muted-foreground">No saved publications yet.</p>
            )}
          </div>
        </div>

        <div className="space-y-3">
          <h2 className="flex items-center gap-2 font-display text-2xl font-bold">
            <Clock className="h-5 w-5 text-accent" /> Search History ({history?.length ?? 0})
          </h2>
          <div className="divide-y divide-border border border-rule bg-paper">
            {history && history.length > 0 ? (
              history.map((h) => (
                <Link
                  key={h.id}
                  to="/search"
                  search={{ q: h.query }}
                  className="flex items-center justify-between gap-3 p-3.5 text-xs hover:bg-secondary/40"
                >
                  <div>
                    <div className="font-medium text-foreground">{h.query}</div>
                    <div className="font-mono text-[10px] text-muted-foreground">
                      {h.search_mode} · {h.created_at}
                    </div>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {h.result_count} hits
                  </span>
                </Link>
              ))
            ) : (
              <p className="p-4 text-xs text-muted-foreground">No search history recorded yet.</p>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}
