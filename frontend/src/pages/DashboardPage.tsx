import {
  ArrowRight,
  Clock,
  Eye,
  FilePlus2,
  Loader2,
  MessageSquareText,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api, type ProjectSummary } from '../api/client';

interface DashboardPageProps {
  hasWorkspace: boolean;
  onNavigate: (to: string) => void;
  emptyStateNode: React.ReactNode;
}

const STATE_STYLES: Record<string, { label: string; cls: string }> = {
  draft: { label: 'Draft', cls: 'bg-surface text-ink-secondary border-line-strong' },
  waiting: { label: 'Waiting on client', cls: 'bg-indigo-soft text-indigo border-[#c5c2eb]' },
  new_answers: {
    label: 'New answers',
    cls: 'bg-ochre-soft text-ochre-text border-[#edd096]',
  },
  locked: { label: 'Scope locked', cls: 'bg-emerald-soft text-emerald-text border-[#b7dcc6]' },
  approved: { label: 'Approved', cls: 'bg-emerald text-canvas border-emerald' },
};

function formatDate(iso: string | null): string {
  if (!iso) return '—';
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

export function DashboardPage({ hasWorkspace, onNavigate, emptyStateNode }: DashboardPageProps) {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(hasWorkspace);
  const [loadingMore, setLoadingMore] = useState(false);

  const fetchFirstPage = useCallback(async () => {
    if (!hasWorkspace) {
      setProjects([]);
      setNextCursor(null);
      setLoading(false);
      return;
    }
    try {
      const res = await api.listProjects();
      setProjects(res.projects);
      setNextCursor(res.next_cursor);
    } finally {
      setLoading(false);
    }
  }, [hasWorkspace]);

  useEffect(() => {
    void fetchFirstPage();
  }, [fetchFirstPage]);

  // Refetch on window focus and every 30 s while dashboard is open (spec §3A)
  useEffect(() => {
    if (!hasWorkspace) return;
    const onFocus = () => void fetchFirstPage();
    window.addEventListener('focus', onFocus);
    const id = window.setInterval(() => void fetchFirstPage(), 30_000);
    return () => {
      window.removeEventListener('focus', onFocus);
      window.clearInterval(id);
    };
  }, [hasWorkspace, fetchFirstPage]);

  async function handleLoadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const res = await api.listProjects(nextCursor);
      setProjects((prev) => [...prev, ...res.projects]);
      setNextCursor(res.next_cursor);
    } finally {
      setLoadingMore(false);
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-sm text-ink-secondary">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
        Loading your workspace…
      </div>
    );
  }

  // Empty workspace or no projects yet -> show editorial 3-step onboarding + paste form
  if (!hasWorkspace || projects.length === 0) {
    return <>{emptyStateNode}</>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-line pb-4">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-terracotta-text">
            Private workspace
          </p>
          <h1 className="font-display mt-1 text-3xl font-bold text-navy">Your projects</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            onClick={() => onNavigate('/sample')}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-subtle"
          >
            <Eye className="h-4 w-4 text-indigo" aria-hidden="true" />
            View sample
          </button>
          <button
            type="button"
            onClick={() => onNavigate('/new')}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas shadow-[var(--shadow-card)] hover:bg-indigo"
          >
            <FilePlus2 className="h-4 w-4" aria-hidden="true" />
            New project
          </button>
        </div>
      </div>

      <div className="grid gap-3">
        {projects.map((p) => {
          const st = STATE_STYLES[p.state] ?? STATE_STYLES.draft!;
          return (
            <button
              key={p.id}
              type="button"
              onClick={() => onNavigate(`/p/${p.id}`)}
              className="group flex w-full cursor-pointer flex-wrap items-center justify-between gap-4 rounded-xl border border-line bg-card px-5 py-4 text-left shadow-[var(--shadow-card)] transition hover:border-indigo hover:bg-[#fffefc]"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2.5">
                  <h2 className="m-0 font-display text-xl font-semibold text-navy group-hover:text-indigo">
                    {p.title}
                  </h2>
                  <span
                    className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-medium ${st.cls}`}
                  >
                    {st.label}
                  </span>
                  {p.has_new_answers && p.state !== 'new_answers' && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-ochre-soft px-2 py-0.5 text-[11px] font-medium text-ochre-text">
                      <MessageSquareText className="h-3 w-3" aria-hidden="true" />
                      New answers
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] tabular-nums text-ink-muted">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3" aria-hidden="true" />
                    Updated {formatDate(p.updated_at)}
                  </span>
                  {p.expires_at && <span>Workspace expires {formatDate(p.expires_at)}</span>}
                </div>
              </div>
              <ArrowRight
                className="h-4 w-4 shrink-0 text-ink-muted transition group-hover:translate-x-0.5 group-hover:text-indigo"
                aria-hidden="true"
              />
            </button>
          );
        })}
      </div>

      {nextCursor && (
        <div className="flex justify-center pt-2">
          <button
            type="button"
            disabled={loadingMore}
            onClick={() => void handleLoadMore()}
            className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line-strong bg-card px-4 py-2 text-sm font-medium text-ink hover:bg-subtle disabled:opacity-50"
          >
            {loadingMore && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
            Load more
          </button>
        </div>
      )}
    </div>
  );
}
