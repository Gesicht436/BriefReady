import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Download,
  HelpCircle,
  Loader2,
  MessageSquarePlus,
  ShieldAlert,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import {
  ApiError,
  api,
  type ClientAnswersView,
  type SubmitClientAnswersResponse,
} from '../api/client';
import { ChoiceCard } from '../components/ChoiceCard';

type AnswerDraft =
  | { kind: 'OPTION'; option_id: string }
  | { kind: 'TEXT'; text: string }
  | { kind: 'NOT_SURE' };

export function ClientAnswerPage({ preloadedToken }: { preloadedToken?: string } = {}) {
  // Capture #token synchronously so React StrictMode double-mount never loses it
  const [token] = useState<string | null>(() => {
    if (preloadedToken) return preloadedToken;
    const hash = window.location.hash;
    return hash.startsWith('#') && hash.length > 1 ? hash.slice(1).trim() : null;
  });
  const [view, setView] = useState<ClientAnswersView | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(token));
  const [error, setError] = useState<string | null>(
    token ? null : 'No link token found. Open the full link sent by your freelancer.',
  );

  const [drafts, setDrafts] = useState<Record<string, AnswerDraft>>({});
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [receipt, setReceipt] = useState<SubmitClientAnswersResponse | null>(null);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);

  const idemKeyRef = useRef<string>(crypto.randomUUID());

  // Immediately strip fragment from address bar after capturing it in state (spec §3A)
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
        const res = await api.clientGetAnswers(token);
        setView(res);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : 'Could not load these questions. Check your connection and retry.',
        );
      } finally {
        setLoading(false);
      }
    })();
  }, [token]);

  const allAnswered =
    view !== null &&
    view.questions.every((q) => {
      const d = drafts[q.id];
      if (!d) return false;
      if (d.kind === 'TEXT') return d.text.trim().length > 0 && d.text.length <= 500;
      return true;
    });

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !view || !allAnswered || submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const payload = view.questions.map((q) => {
        const d = drafts[q.id]!;
        if (d.kind === 'OPTION') {
          return { question_id: q.id, kind: 'OPTION' as const, option_id: d.option_id };
        }
        if (d.kind === 'TEXT') {
          return { question_id: q.id, kind: 'TEXT' as const, text: d.text.trim() };
        }
        return { question_id: q.id, kind: 'NOT_SURE' as const };
      });
      const res = await api.clientSubmitAnswers(token, idemKeyRef.current, payload);
      setReceipt(res);
    } catch (err) {
      setSubmitError(
        err instanceof ApiError
          ? err.message
          : 'Could not submit your answers. Please retry.',
      );
    } finally {
      setSubmitting(false);
    }
  }

  async function handleDownloadPdf() {
    if (!receipt || pdfBusy) return;
    setPdfBusy(true);
    setPdfError(null);
    try {
      const [{ pdf }, { AnswerReceiptDocument }] = await Promise.all([
        import('@react-pdf/renderer'),
        import('../pdf/AnswerReceiptPdf'),
      ]);
      const blob = await pdf(<AnswerReceiptDocument receipt={receipt} />).toBlob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `briefready-receipt-${receipt.receipt_id.slice(0, 8)}.pdf`;
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setPdfError(
        'Your answers are already saved safely! PDF rendering failed — try downloading again.',
      );
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      <header className="border-b border-line bg-card/85">
        <div className="mx-auto flex max-w-[580px] items-center justify-between px-5 py-4">
          <span className="font-display text-xl font-bold text-navy">BriefReady</span>
          <span className="font-mono text-[10px] uppercase tracking-[0.06em] text-ink-muted">
            Client answer link
          </span>
        </div>
      </header>

      <main className="mx-auto max-w-[580px] px-5 py-8">
        {loading && (
          <div className="flex items-center justify-center py-20 text-sm text-ink-secondary">
            <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
            Loading questions…
          </div>
        )}

        {!loading && error && (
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

        {!loading && receipt && (
          <div className="space-y-6 rounded-2xl border border-[#b7dcc6] bg-card p-6 shadow-[var(--shadow-paper)]">
            <div className="flex items-center gap-3 text-emerald-text">
              <CheckCircle2 className="h-7 w-7 shrink-0" aria-hidden="true" />
              <div>
                <h1 className="m-0 font-display text-2xl font-bold text-navy">Answers sent</h1>
                <p className="m-0 text-xs text-ink-secondary">{receipt.project_title}</p>
              </div>
            </div>

            <div className="rounded-xl border border-line bg-surface p-3.5 font-mono text-[11px] text-ink-secondary">
              <div>Receipt ID: {receipt.receipt_id}</div>
              <div className="mt-1">
                Submitted: {new Date(receipt.submitted_at).toLocaleString()}
              </div>
            </div>

            <div className="space-y-3">
              {receipt.answers.map((a, idx) => (
                <div key={a.question_id} className="border-b border-line pb-3 last:border-b-0">
                  <p className="m-0 text-xs font-medium text-ink-secondary">
                    {idx + 1}. {a.question}
                  </p>
                  <p className="mt-1 mb-0 text-sm font-semibold text-navy">{a.answer}</p>
                </div>
              ))}
            </div>

            <div className="space-y-2.5">
              {pdfError && (
                <p
                  role="alert"
                  className="m-0 rounded-lg border border-[#eabdbd] bg-terracotta-soft px-3 py-2 text-xs text-[#7f1d1d]"
                >
                  {pdfError}
                </p>
              )}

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
                {pdfBusy ? 'Generating A4 PDF…' : 'Download Answer Receipt PDF'}
              </button>
            </div>
          </div>
        )}

        {!loading && view && !receipt && (
          <form onSubmit={handleSubmit} className="space-y-6">
            <div>
              <p className="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-terracotta-text">
                Project clarifications
              </p>
              <h1 className="font-display mt-1 text-3xl font-bold text-navy">
                {view.project_title}
              </h1>
              <p className="mt-2 text-sm text-ink-secondary">
                Pick one option for each question below, type your own answer, or choose{' '}
                <strong>Not sure</strong>. Nothing is preselected.
              </p>
            </div>

            <div className="flex items-start gap-2.5 rounded-xl border border-line bg-surface p-3.5 text-xs text-ink-secondary">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-ochre-text" aria-hidden="true" />
              <p className="m-0 leading-relaxed">{view.notice}</p>
            </div>

            <div className="space-y-6">
              {view.questions.map((q, idx) => {
                const draft = drafts[q.id];
                const isStyle = q.slot === 'design_direction' || q.options.some((o) => o.visual_key?.startsWith('style_'));

                return (
                  <fieldset
                    key={q.id}
                    className="space-y-3 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-paper)]"
                  >
                    <legend className="flex items-baseline gap-2 px-1 font-display text-lg font-semibold leading-snug text-navy">
                      <span className="font-mono text-xs font-medium text-indigo">
                        0{idx + 1}
                      </span>
                      <span>{q.text}</span>
                    </legend>

                    <div
                      role="radiogroup"
                      aria-label={q.text}
                      className={`grid gap-2.5 ${isStyle ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1'}`}
                    >
                      {q.options.map((o) => (
                        <ChoiceCard
                          key={o.id}
                          option={o}
                          slot={q.slot}
                          selected={draft?.kind === 'OPTION' && draft.option_id === o.id}
                          onSelect={() =>
                            setDrafts((prev) => ({
                              ...prev,
                              [q.id]: { kind: 'OPTION', option_id: o.id },
                            }))
                          }
                        />
                      ))}

                      <button
                        type="button"
                        role="radio"
                        aria-checked={draft?.kind === 'TEXT'}
                        onClick={() =>
                          setDrafts((prev) => ({
                            ...prev,
                            [q.id]: {
                              kind: 'TEXT',
                              text: draft?.kind === 'TEXT' ? draft.text : '',
                            },
                          }))
                        }
                        className={`flex min-h-[48px] w-full cursor-pointer items-center justify-between gap-2.5 rounded-xl border px-3.5 py-2.5 text-left text-sm font-medium transition sm:col-span-full ${
                          draft?.kind === 'TEXT'
                            ? 'border-indigo bg-indigo-soft/65 text-navy shadow-[0_0_0_2px_rgba(55,48,163,0.18)]'
                            : 'border-line-strong bg-surface/60 text-ink hover:border-indigo/60'
                        }`}
                      >
                        <span className="inline-flex items-center gap-2.5">
                          <MessageSquarePlus className="h-4 w-4 shrink-0 text-indigo" aria-hidden="true" />
                          Something else (type it)
                        </span>
                        <span
                          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                            draft?.kind === 'TEXT'
                              ? 'border-indigo bg-indigo text-canvas'
                              : 'border-line-strong bg-canvas'
                          }`}
                          aria-hidden="true"
                        >
                          {draft?.kind === 'TEXT' && <Check className="h-3 w-3" />}
                        </span>
                      </button>

                      {draft?.kind === 'TEXT' && (
                        <div className="space-y-1 sm:col-span-full">
                          <textarea
                            id={`other-text-${q.id}`}
                            name={`other-text-${q.id}`}
                            aria-label={`Custom answer for: ${q.text}`}
                            rows={3}
                            maxLength={500}
                            value={draft.text}
                            onChange={(e) =>
                              setDrafts((prev) => ({
                                ...prev,
                                [q.id]: { kind: 'TEXT', text: e.target.value },
                              }))
                            }
                            placeholder="Write your answer (up to 500 characters)..."
                            className="w-full rounded-lg border border-line-strong bg-canvas p-3 text-sm text-ink focus:border-indigo"
                          />
                          <p className="m-0 text-right font-mono text-[10px] text-ink-muted">
                            {draft.text.length} / 500
                          </p>
                        </div>
                      )}

                      <button
                        type="button"
                        role="radio"
                        aria-checked={draft?.kind === 'NOT_SURE'}
                        onClick={() =>
                          setDrafts((prev) => ({ ...prev, [q.id]: { kind: 'NOT_SURE' } }))
                        }
                        className={`flex min-h-[48px] w-full cursor-pointer items-center justify-between gap-2.5 rounded-xl border px-3.5 py-2.5 text-left text-sm font-medium transition sm:col-span-full ${
                          draft?.kind === 'NOT_SURE'
                            ? 'border-ochre bg-ochre-soft/75 text-ochre-text shadow-[0_0_0_2px_rgba(154,80,6,0.18)]'
                            : 'border-line-strong bg-surface/60 text-ink-secondary hover:border-ochre/60'
                        }`}
                      >
                        <span className="inline-flex items-center gap-2.5">
                          <HelpCircle className="h-4 w-4 shrink-0" aria-hidden="true" />
                          Not sure yet (leave To be confirmed)
                        </span>
                        <span
                          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border ${
                            draft?.kind === 'NOT_SURE'
                              ? 'border-ochre bg-ochre text-canvas'
                              : 'border-line-strong bg-canvas'
                          }`}
                          aria-hidden="true"
                        >
                          {draft?.kind === 'NOT_SURE' && <Check className="h-3 w-3" />}
                        </span>
                      </button>
                    </div>
                  </fieldset>
                );
              })}
            </div>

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
              disabled={!allAnswered || submitting}
              className="inline-flex min-h-[48px] w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-navy px-5 py-3 text-sm font-semibold text-canvas shadow-[var(--shadow-card)] transition hover:bg-indigo disabled:cursor-not-allowed disabled:opacity-45"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                  Sending answers…
                </>
              ) : (
                'Submit answers'
              )}
            </button>
          </form>
        )}
      </main>
    </div>
  );
}
