import * as Dialog from '@radix-ui/react-dialog';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  Link2,
  Loader2,
  Lock,
  Mail,
} from 'lucide-react';
import { useState } from 'react';
import type { ProjectDetail, ScopeVersion } from '../api/client';

interface ScopePanelProps {
  project: ProjectDetail;
  readOnly?: boolean;
  onLockScope?: () => Promise<void>;
  onCreateApprovalLink?: (
    versionId: string,
  ) => Promise<{ id: string; url: string; expires_at: string }>;
  onRecordPastedApproval?: (
    versionId: string,
    replyText: string,
    decision: 'APPROVED' | 'CHANGES_REQUESTED',
  ) => Promise<void>;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
  });
}

export function ScopePanel({
  project,
  readOnly = false,
  onLockScope,
  onCreateApprovalLink,
  onRecordPastedApproval,
}: ScopePanelProps) {
  const [locking, setLocking] = useState(false);
  const [pdfBusyId, setPdfBusyId] = useState<string | null>(null);
  const [pdfErr, setPdfErr] = useState<string | null>(null);
  const [linkModal, setLinkModal] = useState<{ url: string; expires_at: string; seq: number } | null>(
    null,
  );
  const [copiedLink, setCopiedLink] = useState(false);
  const [creatingLinkFor, setCreatingLinkFor] = useState<string | null>(null);

  const [pasteTargetId, setPasteTargetId] = useState<string | null>(null);
  const [pasteText, setPasteText] = useState('');
  const [pasteDecision, setPasteDecision] = useState<'APPROVED' | 'CHANGES_REQUESTED' | ''>('');
  const [savingPaste, setSavingPaste] = useState(false);

  const activeItems = project.analysis.items.filter((i) => !i.rejected && !i.clause_excluded);
  const unclearCount = activeItems.filter((i) => i.status === 'UNCLEAR').length;
  const missingCount = project.analysis.missing.length;
  const openCount = unclearCount + missingCount;

  async function handleDownloadPdf(sv: ScopeVersion) {
    setPdfBusyId(sv.id);
    setPdfErr(null);
    try {
      const [{ pdf }, { ScopeDocument, scopePdfFilename }] = await Promise.all([
        import('@react-pdf/renderer'),
        import('../pdf/ScopePdf'),
      ]);
      const blob = await pdf(
        <ScopeDocument content={sv.content} approvals={sv.approvals} />,
      ).toBlob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = scopePdfFilename(sv.content.project_title, sv.sequence);
      a.click();
      URL.revokeObjectURL(url);
    } catch {
      setPdfErr('PDF rendering failed — please retry downloading.');
    } finally {
      setPdfBusyId(null);
    }
  }

  async function handleCreateLink(sv: ScopeVersion) {
    if (!onCreateApprovalLink) return;
    setCreatingLinkFor(sv.id);
    try {
      const res = await onCreateApprovalLink(sv.id);
      setLinkModal({ url: res.url, expires_at: res.expires_at, seq: sv.sequence });
    } finally {
      setCreatingLinkFor(null);
    }
  }

  return (
    <div className="space-y-5">
      {/* Lock new scope version bar */}
      {!readOnly && onLockScope && (
        <div className="space-y-3 rounded-xl border border-line bg-surface p-4">
          {openCount > 0 && (
            <div className="flex items-start gap-2 rounded-lg border border-[#edd096] bg-ochre-soft/80 px-3 py-2 text-xs text-ochre-text">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <p className="m-0">
                <strong>{openCount} open items remain</strong> ({unclearCount} unclear,{' '}
                {missingCount} To be confirmed). You can still lock now — the Final Scope PDF lists
                open items prominently so nothing looks agreed prematurely.
              </p>
            </div>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="m-0 text-xs text-ink-secondary">
              Locking creates an <strong>immutable</strong> snapshot and revokes older unused
              approval links.
            </p>
            <button
              type="button"
              disabled={locking}
              onClick={async () => {
                setLocking(true);
                try {
                  await onLockScope();
                } finally {
                  setLocking(false);
                }
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-navy px-4 py-2 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
            >
              {locking ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Lock className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              Lock scope version v{project.scope_versions.length + 1}
            </button>
          </div>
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

      {project.scope_versions.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong bg-card p-6 text-center text-sm text-ink-secondary">
          No scope versions locked yet. Lock v1 once your brief is ready to download the A4 Final
          Scope PDF and collect client sign-off.
        </div>
      ) : (
        <div className="space-y-4">
          {project.scope_versions.map((sv, idx) => {
            const isLatest = idx === 0;
            const latestAp = sv.approvals[0];
            return (
              <div
                key={sv.id}
                className="space-y-3 rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-card)]"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-navy px-2 py-0.5 font-mono text-xs font-medium text-canvas">
                      v{sv.sequence}
                    </span>
                    <span className="font-mono text-[11px] text-ink-muted">
                      Locked {formatDate(sv.created_at)}
                    </span>
                    {latestAp ? (
                      <span
                        className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-medium ${
                          latestAp.decision === 'APPROVED'
                            ? 'bg-emerald-soft text-emerald-text'
                            : 'bg-ochre-soft text-ochre-text'
                        }`}
                      >
                        <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
                        {latestAp.decision === 'APPROVED' ? 'Approved' : 'Changes requested'}
                      </span>
                    ) : (
                      <span className="rounded-full bg-surface px-2.5 py-0.5 font-mono text-[10px] text-ink-muted">
                        Awaiting decision
                      </span>
                    )}
                  </div>
                  <span className="font-mono text-[10px] text-ink-muted">
                    {sv.id.slice(0, 8)}
                  </span>
                </div>

                <div className="flex flex-wrap gap-3 font-mono text-[11px] text-ink-secondary">
                  <span>{sv.content.confirmed_inclusions.length} confirmed</span>
                  <span>{sv.content.confirmed_exclusions.length} excluded</span>
                  <span>{sv.content.unclear_items.length} unclear</span>
                  <span>{sv.content.to_be_confirmed.length} to confirm</span>
                  {sv.content.proposed_by_freelancer.length > 0 && (
                    <span>{sv.content.proposed_by_freelancer.length} proposed</span>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
                  <button
                    type="button"
                    disabled={pdfBusyId === sv.id}
                    onClick={() => void handleDownloadPdf(sv)}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle disabled:opacity-50"
                  >
                    {pdfBusyId === sv.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
                    ) : (
                      <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    )}
                    Download Scope PDF
                  </button>

                  {!readOnly && isLatest && onCreateApprovalLink && (
                    <button
                      type="button"
                      disabled={creatingLinkFor === sv.id}
                      onClick={() => void handleCreateLink(sv)}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald px-3 py-1.5 text-xs font-medium text-canvas hover:bg-emerald-text disabled:opacity-50"
                    >
                      <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
                      {sv.open_approval_link ? 'Replace approval link' : 'Create approval link'}
                    </button>
                  )}

                  {!readOnly && isLatest && onRecordPastedApproval && (
                    <button
                      type="button"
                      onClick={() =>
                        setPasteTargetId((prev) => (prev === sv.id ? null : sv.id))
                      }
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-surface px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
                    >
                      <Mail className="h-3.5 w-3.5 text-indigo" aria-hidden="true" />
                      Record pasted reply
                    </button>
                  )}
                </div>

                {sv.open_approval_link && (
                  <p className="m-0 font-mono text-[11px] text-indigo">
                    Open approval link active · expires {formatDate(sv.open_approval_link.expires_at)}
                  </p>
                )}

                {pasteTargetId === sv.id && onRecordPastedApproval && (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      if (!pasteText.trim() || !pasteDecision) return;
                      setSavingPaste(true);
                      try {
                        await onRecordPastedApproval(sv.id, pasteText.trim(), pasteDecision);
                        setPasteText('');
                        setPasteDecision('');
                        setPasteTargetId(null);
                      } finally {
                        setSavingPaste(false);
                      }
                    }}
                    className="space-y-2.5 rounded-xl border border-indigo/35 bg-indigo-soft/35 p-3.5"
                  >
                    <textarea
                      id={`approval-reply-${sv.id}`}
                      name={`approval-reply-${sv.id}`}
                      rows={4}
                      value={pasteText}
                      onChange={(e) => setPasteText(e.target.value)}
                      placeholder="Paste the client's approval or change-request email reply..."
                      className="w-full rounded-lg border border-line-strong bg-card p-2.5 text-xs text-ink"
                    />
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex gap-2">
                        <button
                          type="button"
                          onClick={() => setPasteDecision('APPROVED')}
                          className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium ${
                            pasteDecision === 'APPROVED'
                              ? 'border-emerald bg-emerald text-canvas'
                              : 'border-line-strong bg-card text-ink'
                          }`}
                        >
                          Approved
                        </button>
                        <button
                          type="button"
                          onClick={() => setPasteDecision('CHANGES_REQUESTED')}
                          className={`cursor-pointer rounded-md border px-2.5 py-1 text-xs font-medium ${
                            pasteDecision === 'CHANGES_REQUESTED'
                              ? 'border-ochre bg-ochre text-canvas'
                              : 'border-line-strong bg-card text-ink'
                          }`}
                        >
                          Changes requested
                        </button>
                      </div>
                      <button
                        type="submit"
                        disabled={!pasteText.trim() || !pasteDecision || savingPaste}
                        className="cursor-pointer rounded-md bg-navy px-3 py-1 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-45"
                      >
                        {savingPaste ? 'Saving…' : 'Save decision'}
                      </button>
                    </div>
                  </form>
                )}

                {sv.approvals.length > 0 && (
                  <div className="space-y-2 border-t border-line pt-3">
                    {sv.approvals.map((ap) => (
                      <div
                        key={ap.id}
                        className="rounded-lg bg-surface p-3 text-xs text-ink-secondary"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] text-ink-muted">
                          <span>
                            {ap.method === 'LINK'
                              ? 'Client approval link'
                              : 'Recorded by freelancer (pasted reply)'}
                          </span>
                          <span>{formatDate(ap.created_at)}</span>
                        </div>
                        {ap.comment && <p className="mt-1.5 mb-0 text-ink">{ap.comment}</p>}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* One-time approval link modal */}
      <Dialog.Root open={Boolean(linkModal)} onOpenChange={(v) => !v && setLinkModal(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,500px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl">
            <Dialog.Title className="font-display text-2xl font-semibold text-navy">
              Approval link for Scope v{linkModal?.seq}
            </Dialog.Title>
            <Dialog.Description className="mt-1.5 text-sm text-ink-secondary">
              Send this link to your client to approve or request changes. It is shown{' '}
              <strong>only once</strong> and expires{' '}
              {linkModal ? formatDate(linkModal.expires_at) : 'in 30 days'}.
            </Dialog.Description>
            <div className="mt-4 rounded-lg border border-line-strong bg-surface p-3 font-mono text-xs break-all text-navy">
              {linkModal?.url}
            </div>
            <div className="mt-4 flex flex-wrap justify-between gap-2">
              <button
                type="button"
                onClick={async () => {
                  if (!linkModal) return;
                  await navigator.clipboard.writeText(linkModal.url);
                  setCopiedLink(true);
                  setTimeout(() => setCopiedLink(false), 2000);
                }}
                className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas hover:bg-indigo"
              >
                {copiedLink ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                {copiedLink ? 'Copied' : 'Copy link'}
              </button>
              <button
                type="button"
                onClick={() => setLinkModal(null)}
                className="cursor-pointer rounded-lg border border-line-strong bg-card px-4 py-2 text-sm font-medium text-ink hover:bg-subtle"
              >
                Done
              </button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
