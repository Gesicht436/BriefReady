import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Download,
  Loader2,
  MessageSquareWarning,
  ShieldAlert,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  api,
  type ClientApprovalView,
  type SubmitClientApprovalResponse,
} from '../api/client';
import { SLOT_LABELS } from '../data/samples';

export function ClientApprovalPage({ token }: { token: string }) {
  const [view, setView] = useState<ClientApprovalView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [decision, setDecision] = useState<'APPROVED' | 'CHANGES_REQUESTED' | null>(null);
  const [comment, setComment] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [result, setResult] = useState<SubmitClientApprovalResponse | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfErr, setPdfErr] = useState<string | null>(null);

  const idemKeyRef = useRef<string>(crypto.randomUUID());

  useEffect(() => {
    void (async () => {
      setLoading(true);
      setError(null);
      try {
        setView(await api.clientGetApproval(token));
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : 'Could not load this scope version. Please retry.',
        );
      } finally {
        setLoading(false);
      }
    })();
  }, [token]);

  async function handleDownloadPdf() {
    if (!view || pdfBusy) return;
    setPdfBusy(true);
    setPdfErr(null);
    try {
      const [{ pdf }, { ScopeDocument, scopePdfFilename }] = await Promise.all([
        import('@react-pdf/renderer'),
        import('../pdf/ScopePdf'),
      ]);
      const blob = await pdf(<ScopeDocument content={view.content} />).toBlob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = scopePdfFilename(view.project_title, view.sequence);
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setPdfErr('PDF rendering failed — please retry downloading.');
    } finally {
      setPdfBusy(false);
    }
  }

  const canSubmit =
    decision === 'APPROVED' ||
    (decision === 'CHANGES_REQUESTED' && comment.trim().length > 0 && comment.length <= 2000);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!decision || !canSubmit || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const res = await api.clientSubmitApproval(
        token,
        idemKeyRef.current,
        decision,
        comment.trim() || undefined,
      );
      setResult(res);
    } catch (err) {
      setSubmitError(
        err instanceof ApiError ? err.message : 'Could not submit your decision. Please retry.',
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-line bg-card/85">
        <div className="mx-auto flex max-w-[620px] items-center justify-between px-5 py-4">
          <span className="font-display text-xl font-bold text-navy">BriefReady</span>
          <span className="font-mono text-[10px] uppercase tracking-[0.06em] text-ink-muted">
            Scope approval link
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-[620px] px-5 py-8">
        {loading && (
          <div className="flex items-center justify-center py-20 text-sm text-ink-secondary">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
            Loading locked scope…
          </div>
        )}

        {!loading && error && (
          <div
            role="alert"
            className="rounded-2xl border border-[#eabdbd] bg-terracotta-soft p-6 text-sm text-[#7f1d1d]"
          >
            <div className="flex items-center gap-2 font-semibold">
              <AlertTriangle className="h-5 w-5 shrink-0" aria-hidden="true" />
              <span>Approval link unavailable</span>
            </div>
            <p className="mt-2 mb-0 leading-relaxed">{error}</p>
          </div>
        )}

        {!loading && result && view && (
          <div className="space-y-5 rounded-2xl border border-[#b7dcc6] bg-card p-6 shadow-[var(--shadow-paper)]">
            <div className="flex items-center gap-3 text-emerald-text">
              <CheckCircle2 className="h-7 w-7 shrink-0" aria-hidden="true" />
              <div>
                <h1 className="m-0 font-display text-2xl font-bold text-navy">
                  {result.decision === 'APPROVED' ? 'Scope approved' : 'Changes requested'}
                </h1>
                <p className="m-0 text-xs text-ink-secondary">
                  {view.project_title} · v{view.sequence}
                </p>
              </div>
            </div>
            {result.comment && (
              <div className="rounded-xl border border-line bg-surface p-3.5 text-sm text-ink">
                <p className="m-0 font-mono text-[10px] uppercase text-ink-muted">Your note</p>
                <p className="mt-1 mb-0">{result.comment}</p>
              </div>
            )}
            <p className="m-0 font-mono text-[11px] text-ink-muted">
              Recorded {new Date(result.decided_at).toLocaleString()}
            </p>
            <button
              type="button"
              disabled={pdfBusy}
              onClick={() => void handleDownloadPdf()}
              className="inline-flex min-h-[46px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-navy px-4 py-2.5 text-sm font-medium text-canvas hover:bg-indigo disabled:opacity-50"
            >
              {pdfBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Download className="h-4 w-4" aria-hidden="true" />
              )}
              Download Final Scope PDF
            </button>
          </div>
        )}

        {!loading && view && !result && (
          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <p className="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-terracotta-text">
                Locked scope version v{view.sequence}
              </p>
              <h1 className="font-display mt-1 text-3xl font-bold text-navy">
                {view.project_title}
              </h1>
              <p className="mt-1 text-xs font-mono text-ink-muted">
                Locked {new Date(view.content.locked_at).toUTCString()}
              </p>
            </div>

            <div className="flex items-start gap-2.5 rounded-xl border border-line bg-surface p-3.5 text-xs text-ink-secondary">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text" aria-hidden="true" />
              <p className="m-0 leading-relaxed">{view.notice}</p>
            </div>

            {/* Download PDF anytime */}
            <div className="space-y-2">
              {pdfErr && (
                <p role="alert" className="m-0 text-xs text-terracotta-text">
                  {pdfErr}
                </p>
              )}
              <button
                type="button"
                disabled={pdfBusy}
                onClick={() => void handleDownloadPdf()}
                className="inline-flex min-h-[44px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl border border-line-strong bg-card px-4 py-2 text-sm font-medium text-ink hover:bg-subtle disabled:opacity-50"
              >
                {pdfBusy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <Download className="h-4 w-4" aria-hidden="true" />
                )}
                Download Final Scope PDF (A4)
              </button>
            </div>

            {/* Prominent open / To be confirmed box */}
            {(view.content.to_be_confirmed.length > 0 ||
              view.content.unclear_items.length > 0) && (
              <div className="rounded-xl border border-[#b45309] bg-ochre-soft/80 p-4 text-xs text-ochre-text">
                <p className="m-0 font-semibold">
                  Open items — NOT yet confirmed (
                  {view.content.to_be_confirmed.length + view.content.unclear_items.length})
                </p>
                {view.content.to_be_confirmed.length > 0 && (
                  <p className="mt-1 mb-0">
                    To be confirmed:{' '}
                    {view.content.to_be_confirmed.map((s) => SLOT_LABELS[s] ?? s).join(' · ')}
                  </p>
                )}
              </div>
            )}

            {/* Scope summary card */}
            <div className="space-y-5 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-paper)]">
              <section>
                <h2 className="m-0 border-b border-line pb-1.5 font-display text-lg font-semibold text-navy">
                  Confirmed inclusions ({view.content.confirmed_inclusions.length})
                </h2>
                <ul className="mt-2.5 space-y-2 text-sm text-ink">
                  {view.content.confirmed_inclusions.map((it) => (
                    <li key={it.id} className="border-l-2 border-[#15803d] pl-3">
                      <span className="font-medium">
                        {it.reworded_text ? it.reworded_text : `“${it.quote}”`}
                      </span>
                      <span className="ml-2 font-mono text-[10px] text-ink-muted">
                        {SLOT_LABELS[it.slot] ?? it.slot}
                      </span>
                    </li>
                  ))}
                </ul>
              </section>

              {view.content.confirmed_exclusions.length > 0 && (
                <section>
                  <h2 className="m-0 border-b border-line pb-1.5 font-display text-lg font-semibold text-navy">
                    Confirmed exclusions ({view.content.confirmed_exclusions.length})
                  </h2>
                  <ul className="mt-2.5 space-y-1.5 text-sm text-ink">
                    {view.content.confirmed_exclusions.map((it) => (
                      <li key={it.id} className="border-l-2 border-terracotta pl-3">
                        Exclude: “{it.quote}”
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {view.content.unclear_items.length > 0 && (
                <section>
                  <h2 className="m-0 border-b border-line pb-1.5 font-display text-lg font-semibold text-navy">
                    Unclear — needs confirmation ({view.content.unclear_items.length})
                  </h2>
                  <ul className="mt-2.5 space-y-1.5 text-sm text-ink">
                    {view.content.unclear_items.map((it) => (
                      <li key={it.id} className="border-l-2 border-[#b45309] pl-3">
                        “{it.quote}” — <span className="text-xs text-ochre-text">{it.reason}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}

              {view.content.proposed_by_freelancer.length > 0 && (
                <section>
                  <h2 className="m-0 border-b border-line pb-1.5 font-display text-lg font-semibold text-navy">
                    Proposed by the freelancer
                  </h2>
                  <ul className="mt-2.5 space-y-1.5 text-sm text-ink">
                    {view.content.proposed_by_freelancer.map((p) => (
                      <li key={p.id} className="border-l-2 border-indigo pl-3">
                        {p.text}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>

            {/* 2-button decision selector (nothing preselected) */}
            <fieldset className="space-y-3 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-paper)]">
              <legend className="px-1 font-display text-lg font-semibold text-navy">
                Your decision
              </legend>
              <div className="grid gap-2.5 sm:grid-cols-2" role="radiogroup">
                <button
                  type="button"
                  role="radio"
                  aria-checked={decision === 'APPROVED'}
                  onClick={() => setDecision('APPROVED')}
                  className={`flex min-h-[52px] cursor-pointer items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm font-semibold transition ${
                    decision === 'APPROVED'
                      ? 'border-emerald bg-emerald-soft text-emerald-text shadow-[0_0_0_2px_rgba(20,99,70,0.18)]'
                      : 'border-line-strong bg-canvas text-ink hover:border-emerald/60'
                  }`}
                >
                  <span className="inline-flex items-center gap-2">
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                    Approve scope
                  </span>
                  <span
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                      decision === 'APPROVED'
                        ? 'border-emerald bg-emerald text-canvas'
                        : 'border-line-strong bg-card'
                    }`}
                    aria-hidden="true"
                  >
                    {decision === 'APPROVED' && <Check className="h-3 w-3" />}
                  </span>
                </button>

                <button
                  type="button"
                  role="radio"
                  aria-checked={decision === 'CHANGES_REQUESTED'}
                  onClick={() => setDecision('CHANGES_REQUESTED')}
                  className={`flex min-h-[52px] cursor-pointer items-center justify-between gap-2 rounded-xl border px-4 py-3 text-left text-sm font-semibold transition ${
                    decision === 'CHANGES_REQUESTED'
                      ? 'border-ochre bg-ochre-soft text-ochre-text shadow-[0_0_0_2px_rgba(154,80,6,0.18)]'
                      : 'border-line-strong bg-canvas text-ink hover:border-ochre/60'
                  }`}
                >
                  <span className="inline-flex items-center gap-2">
                    <MessageSquareWarning className="h-4 w-4 shrink-0" aria-hidden="true" />
                    Request changes
                  </span>
                  <span
                    className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                      decision === 'CHANGES_REQUESTED'
                        ? 'border-ochre bg-ochre text-canvas'
                        : 'border-line-strong bg-card'
                    }`}
                    aria-hidden="true"
                  >
                    {decision === 'CHANGES_REQUESTED' && <Check className="h-3 w-3" />}
                  </span>
                </button>
              </div>

              <div className="space-y-1">
                <label htmlFor="approval-comment" className="text-xs font-medium text-ink">
                  Comment{' '}
                  {decision === 'CHANGES_REQUESTED'
                    ? '(required — explain what needs changing)'
                    : '(optional)'}
                </label>
                <textarea
                  id="approval-comment"
                  name="approval-comment"
                  rows={4}
                  maxLength={2000}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder="Share any clarifications or requested edits..."
                  className="w-full rounded-lg border border-line-strong bg-canvas p-3 text-sm text-ink focus:border-indigo"
                />
                <p className="m-0 text-right font-mono text-[10px] text-ink-muted">
                  {comment.length} / 2,000
                </p>
              </div>
            </fieldset>

            {submitError && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-[#eabdbd] bg-terracotta-soft p-3.5 text-xs text-[#7f1d1d]"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                <span>{submitError}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={!canSubmit || submitting}
              className="inline-flex min-h-[48px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-navy px-5 py-3 text-sm font-semibold text-canvas shadow-[var(--shadow-card)] transition hover:bg-indigo disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Submitting decision…
                </>
              ) : (
                'Submit decision'
              )}
            </button>
          </form>
        )}
      </main>
    </div>
  );
}
