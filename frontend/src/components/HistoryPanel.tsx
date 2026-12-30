import {
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  Download,
  GitCompare,
  Loader2,
  Mail,
  Plus,
  Repeat,
  XCircle,
} from 'lucide-react';
import { useState } from 'react';
import type { ChangeReceipt, ProjectDetail } from '../api/client';
import { SLOT_LABELS } from '../data/samples';

type ConcreteOutcome = 'REPEAT' | 'CHANGED' | 'REMOVES' | 'NEW';

interface HistoryPanelProps {
  project: ProjectDetail;
  readOnly?: boolean;
  onPasteFollowup?: (kind: 'REPLY' | 'FOLLOWUP', text: string) => Promise<void>;
  onDecideChange?: (
    changeId: string,
    body: {
      decision: 'ACCEPTED' | 'REJECTED';
      outcome?: ConcreteOutcome;
      locked_item_id?: string | null;
      revision: number;
    },
  ) => Promise<void>;
}

const OUTCOME_META: Record<
  ChangeReceipt['outcome'],
  { label: string; cls: string; icon: React.ReactNode }
> = {
  REPEAT: {
    label: 'Repeat',
    cls: 'border-line-strong bg-surface text-ink-secondary',
    icon: <Repeat className="h-3 w-3 shrink-0" aria-hidden="true" />,
  },
  CHANGED: {
    label: 'Changed',
    cls: 'border-[#edd096] bg-ochre-soft text-ochre-text',
    icon: <GitCompare className="h-3 w-3 shrink-0" aria-hidden="true" />,
  },
  REMOVES: {
    label: 'Removes',
    cls: 'border-[#eabdbd] bg-terracotta-soft text-[#7f1d1d]',
    icon: <XCircle className="h-3 w-3 shrink-0" aria-hidden="true" />,
  },
  NEW: {
    label: 'New',
    cls: 'border-[#b7dcc6] bg-emerald-soft text-emerald-text',
    icon: <Plus className="h-3 w-3 shrink-0" aria-hidden="true" />,
  },
  REVIEW: {
    label: 'Needs review',
    cls: 'border-[#c5c2eb] bg-indigo-soft text-indigo',
    icon: <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />,
  },
};

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

function PendingChangeCard({
  change,
  readOnly,
  onDecideChange,
}: {
  change: ChangeReceipt;
  readOnly: boolean;
  onDecideChange?: HistoryPanelProps['onDecideChange'];
}) {
  const [selectedOutcome, setSelectedOutcome] = useState<ConcreteOutcome | ''>(
    change.outcome === 'REVIEW' ? '' : change.outcome,
  );
  const [selectedLockedId, setSelectedLockedId] = useState<string>(
    change.locked_item_id ?? change.locked_candidates[0]?.id ?? '',
  );
  const [busy, setBusy] = useState(false);

  const meta = OUTCOME_META[change.outcome];
  const isReview = change.outcome === 'REVIEW';
  const needsLocked =
    selectedOutcome === 'CHANGED' || selectedOutcome === 'REMOVES' || selectedOutcome === 'REPEAT';
  const canAccept =
    selectedOutcome !== '' && (!needsLocked || Boolean(selectedLockedId));

  async function submitDecision(decision: 'ACCEPTED' | 'REJECTED') {
    if (!onDecideChange || busy) return;
    setBusy(true);
    try {
      await onDecideChange(change.id, {
        decision,
        outcome: isReview && decision === 'ACCEPTED' && selectedOutcome ? selectedOutcome : undefined,
        locked_item_id:
          isReview && decision === 'ACCEPTED' && needsLocked ? selectedLockedId : undefined,
        revision: change.revision,
      });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 rounded-xl border border-line bg-card p-4 shadow-[var(--shadow-card)]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span
            className={`inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${meta.cls}`}
          >
            {meta.icon}
            {meta.label}
          </span>
          <span className="font-mono text-[11px] text-ink-muted">
            {SLOT_LABELS[change.slot] ?? change.slot} · vs v{change.base_version_sequence}
          </span>
        </div>
        {change.status === 'UNCLEAR' && (
          <span className="rounded-full bg-ochre-soft px-2 py-0.5 font-mono text-[10px] font-medium text-ochre-text">
            Unclear — question drafted
          </span>
        )}
      </div>

      {/* Side-by-side old vs new quotes */}
      <div className="grid gap-2.5 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface/70 p-3">
          <p className="m-0 font-mono text-[10px] uppercase tracking-[0.05em] text-ink-muted">
            {isReview && change.old_quote
              ? `Closest match in v${change.base_version_sequence}`
              : `Locked quote (v${change.base_version_sequence})`}
          </p>
          <p className="mt-1 mb-0 text-sm text-ink-secondary">
            {change.old_quote ? `“${change.old_quote}”` : 'None in this slot'}
          </p>
          {isReview && change.old_quote && (
            <p className="mt-1 mb-0 text-[11px] text-ink-muted">
              Confirm or choose a different locked item below.
            </p>
          )}
        </div>
        <div className="rounded-lg border border-indigo/25 bg-indigo-soft/35 p-3">
          <p className="m-0 font-mono text-[10px] uppercase tracking-[0.05em] text-indigo">
            {change.status === 'UNCLEAR'
              ? 'New quote (Unclear — needs confirmation)'
              : `New quote (${change.polarity === 'EXCLUDE' ? 'Exclusion' : 'Inclusion'})`}
          </p>
          <p className="mt-1 mb-0 text-sm font-medium text-navy">“{change.new_quote}”</p>
        </div>
      </div>

      {/* REVIEW confirmation controls */}
      {isReview && !readOnly && (
        <div className="grid gap-2.5 rounded-lg border border-[#c5c2eb] bg-surface p-3 sm:grid-cols-2">
          <div className="space-y-1">
            <label htmlFor={`outcome-${change.id}`} className="text-xs font-medium text-ink">
              Confirm outcome
            </label>
            <select
              id={`outcome-${change.id}`}
              name={`outcome-${change.id}`}
              value={selectedOutcome}
              onChange={(e) => setSelectedOutcome(e.target.value as ConcreteOutcome | '')}
              className="min-h-[44px] w-full rounded-md border border-line-strong bg-card px-2.5 py-1.5 text-xs text-ink sm:min-h-0"
            >
              <option value="">Choose outcome…</option>
              <option value="CHANGED">CHANGED (replaces locked item)</option>
              <option value="REMOVES">REMOVES (excludes locked item)</option>
              <option value="NEW">NEW (adds to scope)</option>
              <option value="REPEAT">REPEAT (matches locked item)</option>
            </select>
          </div>
          <div className="space-y-1">
            <label htmlFor={`locked-${change.id}`} className="text-xs font-medium text-ink">
              Locked item to match
            </label>
            <select
              id={`locked-${change.id}`}
              name={`locked-${change.id}`}
              disabled={selectedOutcome === 'NEW'}
              value={selectedLockedId}
              onChange={(e) => setSelectedLockedId(e.target.value)}
              className="min-h-[44px] w-full rounded-md border border-line-strong bg-card px-2.5 py-1.5 text-xs text-ink disabled:opacity-50 sm:min-h-0"
            >
              {change.locked_candidates.map((cand) => (
                <option key={cand.id} value={cand.id}>
                  [{SLOT_LABELS[cand.slot] ?? cand.slot}] “{cand.quote}”
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      {!readOnly && onDecideChange && (
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-2.5">
          <button
            type="button"
            disabled={busy}
            onClick={() => void submitDecision('REJECTED')}
            className="inline-flex min-h-[44px] cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-terracotta-text hover:bg-terracotta-soft disabled:opacity-45 sm:min-h-0"
          >
            <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
            Reject
          </button>
          <button
            type="button"
            disabled={busy || (isReview && !canAccept)}
            onClick={() => void submitDecision('ACCEPTED')}
            className="inline-flex min-h-[44px] cursor-pointer items-center gap-1 rounded-lg bg-emerald px-3 py-1.5 text-xs font-medium text-canvas hover:bg-emerald-text disabled:cursor-not-allowed disabled:opacity-45 sm:min-h-0"
          >
            {busy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Check className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Accept &amp; create new version
          </button>
        </div>
      )}
    </div>
  );
}

export function HistoryPanel({
  project,
  readOnly = false,
  onPasteFollowup,
  onDecideChange,
}: HistoryPanelProps) {
  const [kind, setKind] = useState<'FOLLOWUP' | 'REPLY'>('FOLLOWUP');
  const [msgText, setMsgText] = useState('');
  const [sending, setSending] = useState(false);
  const [pdfBusy, setPdfBusy] = useState(false);
  const [pdfErr, setPdfErr] = useState<string | null>(null);

  const hasVersion = project.scope_versions.length > 0;
  const pending = project.changes.filter((c) => c.decision === 'PENDING');
  const decided = project.changes.filter((c) => c.decision !== 'PENDING');

  async function handleDownloadPdf() {
    if (project.changes.length === 0 || pdfBusy) return;
    setPdfBusy(true);
    setPdfErr(null);
    try {
      const [{ pdf }, { ChangeReceiptDocument, changeReceiptPdfFilename }] = await Promise.all([
        import('@react-pdf/renderer'),
        import('../pdf/ChangeReceiptPdf'),
      ]);
      const blob = await pdf(
        <ChangeReceiptDocument projectTitle={project.title} changes={project.changes} />,
      ).toBlob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = changeReceiptPdfFilename(project.title);
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setPdfErr('PDF rendering failed — please retry downloading.');
    } finally {
      setPdfBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Follow-up composer */}
      {!readOnly && onPasteFollowup && (
        <section className="space-y-3 rounded-xl border border-line bg-card p-4 shadow-[var(--shadow-card)]">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="m-0 inline-flex items-center gap-2 font-display text-lg font-semibold text-navy">
              <Mail className="h-4 w-4 text-indigo" aria-hidden="true" />
              Paste follow-up or client reply
            </h2>
            <select
              id="followup-kind"
              name="followup-kind"
              aria-label="Message type"
              value={kind}
              onChange={(e) => setKind(e.target.value as 'FOLLOWUP' | 'REPLY')}
              className="min-h-[44px] rounded-md border border-line-strong bg-surface px-2.5 py-1 text-xs font-medium text-ink sm:min-h-0"
            >
              <option value="FOLLOWUP">Follow-up message</option>
              <option value="REPLY">Client reply</option>
            </select>
          </div>
          <p className="m-0 text-xs text-ink-secondary">
            {hasVersion
              ? `Compared automatically against locked Scope v${project.scope_versions[0]?.sequence}. Unclear claims trigger AI-drafted questions (unapproved) in the Questions tab.`
              : 'Lock a scope version in the Scope tab first to generate change receipts when pasting later messages.'}
          </p>
          <form
            onSubmit={async (e) => {
              e.preventDefault();
              if (!msgText.trim() || sending) return;
              setSending(true);
              try {
                await onPasteFollowup(kind, msgText);
                setMsgText('');
              } finally {
                setSending(false);
              }
            }}
            className="space-y-2.5"
          >
            <label htmlFor="followup-message-text" className="sr-only">
              Follow-up or client reply message
            </label>
            <textarea
              id="followup-message-text"
              name="followup-message-text"
              aria-label="Follow-up or client reply message"
              rows={4}
              maxLength={10000}
              value={msgText}
              onChange={(e) => setMsgText(e.target.value)}
              placeholder="Paste a later email or chat message (e.g., 'Actually make it 8 pages and add a booking form. Remove the gallery.')."
              className="w-full rounded-lg border border-line-strong bg-canvas p-3 text-sm text-ink focus:border-indigo"
            />
            <div className="flex justify-end">
              <button
                type="submit"
                disabled={!msgText.trim() || sending}
                className="inline-flex min-h-[44px] cursor-pointer items-center gap-1.5 rounded-lg bg-navy px-4 py-2 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50 sm:min-h-0"
              >
                {sending && <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
                {sending ? 'Analysing & comparing…' : 'Analyse for changes'}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Header + PDF export */}
      {project.changes.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-3">
          <p className="m-0 text-xs text-ink-secondary">
            <strong>{pending.length} pending</strong> · {decided.length} decided change receipt
            {decided.length === 1 ? '' : 's'}
          </p>
          <button
            type="button"
            disabled={pdfBusy}
            onClick={() => void handleDownloadPdf()}
            className="inline-flex min-h-[44px] cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle disabled:opacity-50 sm:min-h-0"
          >
            {pdfBusy ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
            )}
            Download Change Receipt PDF
          </button>
        </div>
      )}

      {pdfErr && (
        <p
          role="alert"
          className="m-0 rounded-lg border border-[#eabdbd] bg-terracotta-soft px-3 py-2 text-xs text-[#7f1d1d]"
        >
          {pdfErr}
        </p>
      )}

      {/* Pending change receipts */}
      <section aria-labelledby="sec-pending-changes" className="space-y-3">
        <h2 id="sec-pending-changes" className="m-0 font-display text-lg font-semibold text-navy">
          Pending changes ({pending.length})
        </h2>
        {pending.length === 0 ? (
          <div className="rounded-xl border border-dashed border-line-strong bg-card/60 p-5 text-sm text-ink-secondary">
            {hasVersion
              ? 'No pending change receipts. Paste a follow-up message above to compare against your latest locked scope version.'
              : 'Lock Scope v1 first so future client messages are tracked as change receipts.'}
          </div>
        ) : (
          <div className="space-y-3">
            {pending.map((ch) => (
              <PendingChangeCard
                key={ch.id}
                change={ch}
                readOnly={readOnly}
                onDecideChange={onDecideChange}
              />
            ))}
          </div>
        )}
      </section>

      {/* Decided receipts */}
      {decided.length > 0 && (
        <section aria-labelledby="sec-decided-changes" className="space-y-3">
          <h2 id="sec-decided-changes" className="m-0 font-display text-lg font-semibold text-navy">
            Decided receipts ({decided.length})
          </h2>
          <div className="space-y-2.5">
            {decided.map((ch) => {
              const meta = OUTCOME_META[ch.outcome];
              return (
                <div
                  key={ch.id}
                  className="rounded-xl border border-line bg-card p-3.5 text-xs text-ink-secondary"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-medium ${meta.cls}`}
                      >
                        {meta.icon}
                        {meta.label}
                      </span>
                      <span className="font-mono text-[10px] text-ink-muted">
                        {SLOT_LABELS[ch.slot] ?? ch.slot} · vs v{ch.base_version_sequence}
                      </span>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 font-mono text-[10px] font-medium ${
                        ch.decision === 'ACCEPTED'
                          ? 'bg-emerald-soft text-emerald-text'
                          : 'bg-terracotta-soft text-[#7f1d1d]'
                      }`}
                    >
                      {ch.decision === 'ACCEPTED' ? (
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                      ) : (
                        <XCircle className="h-3 w-3" aria-hidden="true" />
                      )}
                      {ch.decision}
                    </span>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center gap-1.5 text-sm text-ink">
                    {ch.old_quote && (
                      <>
                        <span
                          className={
                            ch.decision === 'ACCEPTED' &&
                            (ch.outcome === 'CHANGED' || ch.outcome === 'REMOVES')
                              ? 'text-ink-muted line-through'
                              : 'text-ink-secondary'
                          }
                        >
                          “{ch.old_quote}”
                        </span>
                        <ArrowRight className="h-3 w-3 text-ink-muted" aria-hidden="true" />
                      </>
                    )}
                    <span className="font-medium">“{ch.new_quote}”</span>
                  </div>
                  <p className="mt-1.5 mb-0 font-mono text-[10px] text-ink-muted">
                    {formatDate(ch.created_at)}
                  </p>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Messages timeline */}
      {project.messages.length > 0 && (
        <section className="space-y-2.5 border-t border-line pt-4">
          <h2 className="m-0 font-display text-lg font-semibold text-navy">
            Message timeline ({project.messages.length})
          </h2>
          <div className="space-y-2">
            {project.messages.map((m) => (
              <div key={m.id} className="rounded-lg border border-line bg-surface/65 p-3 text-xs">
                <div className="mb-1 flex items-center justify-between font-mono text-[10px] text-ink-muted">
                  <span>{m.kind.replace('_', ' ')}</span>
                  <span>{formatDate(m.created_at)}</span>
                </div>
                <p className="m-0 line-clamp-3 whitespace-pre-wrap text-ink-secondary">{m.body}</p>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
