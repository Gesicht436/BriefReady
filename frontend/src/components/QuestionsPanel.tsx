import * as Checkbox from '@radix-ui/react-checkbox';
import * as Dialog from '@radix-ui/react-dialog';
import {
  AlertTriangle,
  CalendarClock,
  Check,
  Copy,
  Link2,
  Loader2,
  Mail,
  Plus,
  Sparkles,
  Trash2,
  XCircle,
} from 'lucide-react';
import { useState } from 'react';
import type { LinkSummary, Question } from '../api/client';
import { SLOT_LABELS } from '../data/samples';
import { ChoiceCard } from './ChoiceCard';

interface QuestionsPanelProps {
  projectTitle: string;
  questions: Question[];
  links: LinkSummary[];
  readOnly?: boolean;
  onDraft?: () => Promise<void>;
  onCreateQuestion?: (
    slot: string,
    text: string,
    options: Array<{ label: string }>,
  ) => Promise<void>;
  onUpdateQuestion?: (
    q: Question,
    patch: {
      text?: string;
      options?: Array<{ id?: string; label: string; visual_key?: string | null }>;
      approved?: boolean;
    },
  ) => Promise<void>;
  onDeleteQuestion?: (q: Question) => Promise<void>;
  onCreateLink?: () => Promise<{ id: string; url: string; expires_at: string; question_count: number }>;
  onExtendLink?: (linkId: string, expiresAtIso: string) => Promise<void>;
  onRevokeLink?: (linkId: string) => Promise<void>;
  onPasteReply?: (replyText: string) => Promise<void>;
}

const SLOT_KEYS = Object.keys(SLOT_LABELS);

export function QuestionsPanel({
  projectTitle,
  questions,
  links,
  readOnly = false,
  onDraft,
  onCreateQuestion,
  onUpdateQuestion,
  onDeleteQuestion,
  onCreateLink,
  onExtendLink,
  onRevokeLink,
  onPasteReply,
}: QuestionsPanelProps) {
  const [drafting, setDrafting] = useState(false);
  const [showAll, setShowAll] = useState(false);
  const [copiedList, setCopiedList] = useState(false);
  const [newLinkUrl, setNewLinkUrl] = useState<string | null>(null);
  const [newLinkExp, setNewLinkExp] = useState<string | null>(null);
  const [copiedLink, setCopiedLink] = useState(false);
  const [creatingLink, setCreatingLink] = useState(false);
  const [replaceWarnOpen, setReplaceWarnOpen] = useState(false);

  const [showAddQ, setShowAddQ] = useState(false);
  const [newSlot, setNewSlot] = useState('features');
  const [newQText, setNewQText] = useState('');
  const [newOpt1, setNewOpt1] = useState('');
  const [newOpt2, setNewOpt2] = useState('');

  const [showReply, setShowReply] = useState(false);
  const [replyText, setReplyText] = useState('');
  const [sendingReply, setSendingReply] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editBody, setEditBody] = useState('');
  const [editOpts, setEditOpts] = useState<string[]>([]);

  const visible = showAll ? questions : questions.slice(0, 5);
  const hiddenCount = Math.max(0, questions.length - 5);
  const approvedQuestions = questions.filter((q) => q.approved);
  const openLink = links.find(
    (l) => l.purpose === 'ANSWER' && !l.revoked_at && !l.consumed_at,
  );

  async function handleCopyQuestions() {
    const md = [
      `# ${projectTitle} — Clarifying Questions`,
      '',
      ...questions.map((q, idx) =>
        [
          `${idx + 1}. **${q.text}** _(${SLOT_LABELS[q.slot] ?? q.slot})_`,
          ...q.options.map((o) => `   - ${o.label}`),
          '   - Something else / Not sure',
        ].join('\n'),
      ),
    ].join('\n');
    await navigator.clipboard.writeText(md);
    setCopiedList(true);
    setTimeout(() => setCopiedList(false), 2000);
  }

  async function doCreateLink() {
    if (!onCreateLink) return;
    setCreatingLink(true);
    try {
      const res = await onCreateLink();
      setNewLinkUrl(res.url);
      setNewLinkExp(res.expires_at);
      setReplaceWarnOpen(false);
    } finally {
      setCreatingLink(false);
    }
  }

  async function handleCopyLink() {
    if (!newLinkUrl) return;
    await navigator.clipboard.writeText(newLinkUrl);
    setCopiedLink(true);
    setTimeout(() => setCopiedLink(false), 2000);
  }

  return (
    <div className="space-y-6">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-line bg-surface px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          {!readOnly && onDraft && (
            <button
              type="button"
              disabled={drafting}
              onClick={async () => {
                setDrafting(true);
                try {
                  await onDraft();
                } finally {
                  setDrafting(false);
                }
              }}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-navy px-3 py-1.5 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
            >
              {drafting ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              )}
              {questions.length > 0 ? 'Re-draft unapproved' : 'Draft questions'}
            </button>
          )}
          {!readOnly && onCreateQuestion && (
            <button
              type="button"
              onClick={() => setShowAddQ((v) => !v)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-card px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Add question
            </button>
          )}
          {questions.length > 0 && (
            <button
              type="button"
              onClick={handleCopyQuestions}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-card px-2.5 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
            >
              {copiedList ? (
                <Check className="h-3.5 w-3.5 text-emerald-text" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              {copiedList ? 'Copied' : 'Copy'}
            </button>
          )}
        </div>

        {!readOnly && onCreateLink && (
          <button
            type="button"
            disabled={approvedQuestions.length === 0 || creatingLink}
            onClick={() => {
              if (openLink) setReplaceWarnOpen(true);
              else void doCreateLink();
            }}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-emerald px-3 py-1.5 text-xs font-medium text-canvas hover:bg-emerald-text disabled:cursor-not-allowed disabled:opacity-45"
          >
            <Link2 className="h-3.5 w-3.5" aria-hidden="true" />
            Create client link ({approvedQuestions.length})
          </button>
        )}
      </div>

      {/* Active open link status */}
      {openLink && !readOnly && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#c5c2eb] bg-indigo-soft/60 px-4 py-3 text-xs text-navy">
          <div className="flex items-center gap-2">
            <CalendarClock className="h-4 w-4 text-indigo" aria-hidden="true" />
            <span>
              <strong>Active client link</strong> · expires{' '}
              {new Date(openLink.expires_at).toLocaleDateString('en-IN', {
                day: 'numeric',
                month: 'short',
                year: 'numeric',
              })}
            </span>
          </div>
          <div className="flex items-center gap-2">
            {onExtendLink && (
              <button
                type="button"
                onClick={() => {
                  const ext = new Date(Date.now() + 30 * 86_400_000).toISOString();
                  void onExtendLink(openLink.id, ext);
                }}
                className="cursor-pointer rounded-md border border-indigo/30 bg-card px-2 py-1 font-medium text-indigo hover:bg-indigo-soft"
              >
                Extend 30d
              </button>
            )}
            {onRevokeLink && (
              <button
                type="button"
                onClick={() => void onRevokeLink(openLink.id)}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-[#eabdbd] bg-card px-2 py-1 font-medium text-terracotta-text hover:bg-terracotta-soft"
              >
                <XCircle className="h-3 w-3" aria-hidden="true" />
                Revoke
              </button>
            )}
          </div>
        </div>
      )}

      {/* Add custom question form */}
      {showAddQ && !readOnly && onCreateQuestion && (
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (!newQText.trim() || !newOpt1.trim() || !newOpt2.trim()) return;
            await onCreateQuestion(newSlot, newQText.trim(), [
              { label: newOpt1.trim() },
              { label: newOpt2.trim() },
            ]);
            setNewQText('');
            setNewOpt1('');
            setNewOpt2('');
            setShowAddQ(false);
          }}
          className="space-y-2.5 rounded-xl border border-indigo/40 bg-indigo-soft/35 p-4"
        >
          <div className="flex items-center gap-2">
            <label htmlFor="custom-q-slot" className="text-xs font-medium text-ink">
              Slot:
            </label>
            <select
              id="custom-q-slot"
              value={newSlot}
              onChange={(e) => setNewSlot(e.target.value)}
              className="rounded-md border border-line-strong bg-card px-2 py-1 text-xs"
            >
              {SLOT_KEYS.map((sk) => (
                <option key={sk} value={sk}>
                  {SLOT_LABELS[sk]}
                </option>
              ))}
            </select>
          </div>
          <input
            type="text"
            value={newQText}
            onChange={(e) => setNewQText(e.target.value)}
            placeholder="Write your question..."
            className="w-full rounded-md border border-line-strong bg-card px-3 py-1.5 text-sm"
          />
          <div className="grid gap-2 sm:grid-cols-2">
            <input
              type="text"
              value={newOpt1}
              onChange={(e) => setNewOpt1(e.target.value)}
              placeholder="Option 1"
              className="rounded-md border border-line-strong bg-card px-3 py-1.5 text-sm"
            />
            <input
              type="text"
              value={newOpt2}
              onChange={(e) => setNewOpt2(e.target.value)}
              placeholder="Option 2"
              className="rounded-md border border-line-strong bg-card px-3 py-1.5 text-sm"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setShowAddQ(false)}
              className="cursor-pointer rounded px-2.5 py-1 text-xs text-ink-secondary hover:bg-subtle"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={!newQText.trim() || !newOpt1.trim() || !newOpt2.trim()}
              className="cursor-pointer rounded bg-navy px-3 py-1 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
            >
              Save question
            </button>
          </div>
        </form>
      )}

      {/* Question cards */}
      {questions.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-line-strong bg-card p-6 text-center text-sm text-ink-secondary">
          No questions drafted yet. Click <strong>Draft questions</strong> to generate prioritised
          choice cards for every Unclear and Missing slot.
        </div>
      ) : (
        <div className="space-y-4">
          {visible.map((q, idx) => (
            <div
              key={q.id}
              className={`rounded-xl border p-4 transition ${
                q.approved ? 'border-[#b7dcc6] bg-card' : 'border-line bg-card'
              }`}
            >
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-indigo-soft font-mono text-[10px] font-medium text-indigo">
                    {idx + 1}
                  </span>
                  <span className="font-mono text-[11px] text-ink-muted">
                    {SLOT_LABELS[q.slot] ?? q.slot}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {!readOnly && onUpdateQuestion && (
                    <>
                      <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-ink">
                        <Checkbox.Root
                          checked={q.approved}
                          aria-label={`Approve question ${idx + 1}`}
                          onCheckedChange={(v) =>
                            void onUpdateQuestion(q, { approved: v === true })
                          }
                          className="flex h-5 w-5 items-center justify-center rounded border border-line-strong bg-canvas data-[state=checked]:border-emerald data-[state=checked]:bg-emerald"
                        >
                          <Checkbox.Indicator>
                            <Check className="h-3 w-3 text-canvas" />
                          </Checkbox.Indicator>
                        </Checkbox.Root>
                        <span className={q.approved ? 'text-emerald-text' : 'text-ink-secondary'}>
                          {q.approved ? 'Approved' : 'Approve'}
                        </span>
                      </label>
                      <button
                        type="button"
                        onClick={() => {
                          setEditingId(q.id);
                          setEditBody(q.text);
                          setEditOpts(q.options.map((o) => o.label));
                        }}
                        className="cursor-pointer rounded px-2 py-0.5 text-[11px] font-medium text-indigo hover:bg-indigo-soft"
                      >
                        Edit
                      </button>
                    </>
                  )}
                  {!readOnly && onDeleteQuestion && (
                    <button
                      type="button"
                      aria-label={`Remove question ${idx + 1}`}
                      onClick={() => void onDeleteQuestion(q)}
                      className="inline-flex h-7 w-7 cursor-pointer items-center justify-center rounded text-terracotta-text hover:bg-terracotta-soft"
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                    </button>
                  )}
                </div>
              </div>

              {editingId === q.id ? (
                <div className="space-y-2 rounded-lg bg-surface p-3">
                  <input
                    id={`edit-q-body-${q.id}`}
                    name={`edit-q-body-${q.id}`}
                    aria-label={`Question ${idx + 1} prompt`}
                    type="text"
                    value={editBody}
                    onChange={(e) => setEditBody(e.target.value)}
                    className="w-full rounded-md border border-line-strong bg-card px-2.5 py-1.5 text-sm"
                  />
                  {editOpts.map((lbl, oi) => (
                    <div key={oi} className="flex gap-1.5">
                      <input
                        id={`edit-q-${q.id}-opt-${oi + 1}`}
                        name={`edit-q-${q.id}-opt-${oi + 1}`}
                        aria-label={`Question ${idx + 1} option ${oi + 1}`}
                        type="text"
                        value={lbl}
                        onChange={(e) =>
                          setEditOpts((prev) =>
                            prev.map((x, j) => (j === oi ? e.target.value : x)),
                          )
                        }
                        className="flex-1 rounded-md border border-line-strong bg-card px-2.5 py-1 text-xs"
                      />
                    </div>
                  ))}
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="cursor-pointer rounded px-2 py-1 text-xs text-ink-secondary hover:bg-subtle"
                    >
                      Cancel
                    </button>
                    <button
                      type="button"
                      onClick={async () => {
                        if (!onUpdateQuestion) return;
                        await onUpdateQuestion(q, {
                          text: editBody.trim(),
                          options: editOpts
                            .map((l, i) => ({
                              id: q.options[i]?.id,
                              label: l.trim(),
                              visual_key: q.options[i]?.visual_key ?? null,
                            }))
                            .filter((o) => o.label.length > 0),
                        });
                        setEditingId(null);
                      }}
                      className="cursor-pointer rounded bg-navy px-2.5 py-1 text-xs font-medium text-canvas"
                    >
                      Save
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  <p className="m-0 text-[15px] font-medium text-navy">{q.text}</p>
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {q.options.map((o) => (
                      <span
                        key={o.id}
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] ${
                          o.concrete
                            ? 'border-[#b7dcc6] bg-emerald-soft/70 text-emerald-text'
                            : 'border-[#edd096] bg-ochre-soft/70 text-ochre-text'
                        }`}
                        title={o.concrete ? 'Concrete — confirms scope' : 'Open — stays Unclear'}
                      >
                        {o.label}
                      </span>
                    ))}
                    <span className="rounded-full border border-line bg-surface px-2.5 py-0.5 text-[11px] text-ink-muted">
                      + Something else / Not sure
                    </span>
                  </div>
                </>
              )}
            </div>
          ))}

          {hiddenCount > 0 && (
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              className="w-full cursor-pointer rounded-xl border border-line-strong bg-surface py-2 text-xs font-medium text-indigo hover:bg-indigo-soft/50"
            >
              {showAll ? 'Show top 5 only' : `Show remaining ${hiddenCount} questions`}
            </button>
          )}
        </div>
      )}

      {/* Auto-shown single-page preview of client choice cards */}
      {approvedQuestions.length > 0 && (
        <section className="space-y-4 rounded-2xl border border-line bg-surface/65 p-5">
          <div className="flex items-center justify-between border-b border-line pb-2.5">
            <div>
              <p className="font-mono text-[10px] font-medium uppercase tracking-[0.06em] text-indigo">
                Client card preview
              </p>
              <p className="mt-0.5 text-xs text-ink-secondary">
                Exactly how your client sees the approved choice cards on mobile.
              </p>
            </div>
          </div>
          <div className="mx-auto max-w-[460px] space-y-4">
            {approvedQuestions.map((q, idx) => (
              <div key={q.id} className="space-y-2">
                <p className="m-0 text-sm font-semibold text-navy">
                  {idx + 1}. {q.text}
                </p>
                <div
                  className={`grid gap-2 ${
                    q.slot === 'design_direction' || q.options.some((o) => o.visual_key?.startsWith('style_'))
                      ? 'grid-cols-2'
                      : 'grid-cols-1'
                  }`}
                >
                  {q.options.map((o) => (
                    <ChoiceCard
                      key={o.id}
                      option={o}
                      slot={q.slot}
                      selected={false}
                      disabled={true}
                      onSelect={() => {}}
                    />
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Paste client email reply */}
      {!readOnly && onPasteReply && (
        <section className="rounded-xl border border-line bg-card p-4">
          <button
            type="button"
            onClick={() => setShowReply((v) => !v)}
            className="flex w-full cursor-pointer items-center justify-between text-sm font-medium text-ink"
          >
            <span className="inline-flex items-center gap-2">
              <Mail className="h-4 w-4 text-indigo" aria-hidden="true" />
              Paste client email reply instead
            </span>
            <span className="font-mono text-xs text-indigo">{showReply ? 'Hide' : 'Open'}</span>
          </button>
          {showReply && (
            <form
              onSubmit={async (e) => {
                e.preventDefault();
                if (!replyText.trim()) return;
                setSendingReply(true);
                try {
                  await onPasteReply(replyText);
                  setReplyText('');
                  setShowReply(false);
                } finally {
                  setSendingReply(false);
                }
              }}
              className="mt-3 space-y-2.5"
            >
              <textarea
                rows={5}
                value={replyText}
                onChange={(e) => setReplyText(e.target.value)}
                placeholder="Paste the client's reply email. It will pass through the evidence gate labelled as pasted by you."
                className="w-full rounded-lg border border-line-strong bg-canvas p-3 text-sm"
              />
              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={!replyText.trim() || sendingReply}
                  className="cursor-pointer rounded-lg bg-navy px-3.5 py-1.5 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
                >
                  {sendingReply ? 'Analysing reply…' : 'Analyse & add reply'}
                </button>
              </div>
            </form>
          )}
        </section>
      )}

      {/* Warning when replacing an active open link */}
      <Dialog.Root open={replaceWarnOpen} onOpenChange={setReplaceWarnOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,440px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl">
            <div className="flex items-center gap-2 text-ochre-text">
              <AlertTriangle className="h-5 w-5" aria-hidden="true" />
              <Dialog.Title className="font-display text-xl font-semibold text-ink">
                Replace active client link?
              </Dialog.Title>
            </div>
            <Dialog.Description className="mt-2 text-sm text-ink-secondary">
              Only one open answer link is allowed per project. Creating a new link immediately
              revokes the existing link you shared earlier.
            </Dialog.Description>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setReplaceWarnOpen(false)}
                className="cursor-pointer rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={creatingLink}
                onClick={() => void doCreateLink()}
                className="cursor-pointer rounded-lg bg-navy px-3.5 py-2 text-sm font-medium text-canvas hover:bg-indigo"
              >
                Replace &amp; create new link
              </button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* One-time generated client link modal */}
      <Dialog.Root open={Boolean(newLinkUrl)} onOpenChange={(v) => !v && setNewLinkUrl(null)}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,500px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl">
            <Dialog.Title className="font-display text-2xl font-semibold text-navy">
              Client answer link ready
            </Dialog.Title>
            <Dialog.Description className="mt-1.5 text-sm text-ink-secondary">
              Copy and email this link to your client. It is shown <strong>only once</strong>,
              contains a frozen copy of your approved questions, and expires on{' '}
              {newLinkExp
                ? new Date(newLinkExp).toLocaleDateString('en-IN', {
                    day: 'numeric',
                    month: 'short',
                    year: 'numeric',
                  })
                : 'in 30 days'}.
            </Dialog.Description>
            <div className="mt-4 rounded-lg border border-line-strong bg-surface p-3 font-mono text-xs break-all text-navy">
              {newLinkUrl}
            </div>
            <div className="mt-4 flex flex-wrap justify-between gap-2">
              <button
                type="button"
                onClick={handleCopyLink}
                className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas hover:bg-indigo"
              >
                {copiedLink ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
                {copiedLink ? 'Copied' : 'Copy link'}
              </button>
              <button
                type="button"
                onClick={() => setNewLinkUrl(null)}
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
