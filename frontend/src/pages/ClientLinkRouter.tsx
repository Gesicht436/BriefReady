import { AlertTriangle, Loader2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { ApiError, api } from '../api/client';
import { ClientAnswerPage } from './ClientAnswerPage';
import { ClientApprovalPage } from './ClientApprovalPage';

export function ClientLinkRouter() {
  // Capture #token synchronously so React StrictMode double-mount never loses it
  const [token] = useState<string | null>(() => {
    const hash = window.location.hash;
    return hash.startsWith('#') && hash.length > 1 ? hash.slice(1).trim() : null;
  });
  const [purpose, setPurpose] = useState<'ANSWER' | 'APPROVE_SCOPE' | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(token));
  const [error, setError] = useState<string | null>(
    token ? null : 'No link token found. Open the full link sent by your freelancer.',
  );

  useEffect(() => {
    if (window.location.hash) {
      window.history.replaceState(null, '', '/c');
    }
  }, []);

  useEffect(() => {
    if (!token) return;
    void (async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await api.clientGetLinkPurpose(token);
        setPurpose(res.purpose);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : 'Could not open this link. Check your connection and retry.',
        );
      } finally {
        setLoading(false);
      }
    })();
  }, [token]);

  if (!loading && token && purpose === 'ANSWER') {
    return <ClientAnswerPage preloadedToken={token} />;
  }
  if (!loading && token && purpose === 'APPROVE_SCOPE') {
    return <ClientApprovalPage token={token} />;
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-line bg-card/85">
        <div className="mx-auto flex max-w-[580px] items-center justify-between px-5 py-4">
          <span className="font-display text-xl font-bold text-navy">BriefReady</span>
          <span className="font-mono text-[10px] uppercase tracking-[0.06em] text-ink-muted">
            Client link
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-[580px] px-5 py-16">
        {loading ? (
          <div className="flex items-center justify-center text-sm text-ink-secondary">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
            Opening link…
          </div>
        ) : (
          <div
            role="alert"
            className="rounded-2xl border border-[#eabdbd] bg-terracotta-soft p-6 text-sm text-[#7f1d1d]"
          >
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span>Link unavailable</span>
            </div>
            <p className="mt-2 mb-0 leading-relaxed">{error}</p>
          </div>
        )}
      </main>
    </div>
  );
}
