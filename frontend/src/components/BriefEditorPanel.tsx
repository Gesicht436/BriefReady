import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Info,
  Pencil,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { useState } from 'react';
import type { GatedItem, ProjectDetail } from '../api/client';
import { SLOT_LABELS } from '../data/samples';
import { buildBriefMarkdown } from '../utils/copyMarkdown';
import { StatusBadge } from './StatusBadge';

interface BriefEditorPanelProps {
  project: ProjectDetail;
  selectedItemId: string | null;
  onSelectItem: (item: GatedItem) => void;
  readOnly?: boolean;
  onItemAction?: (
    itemId: string,
    body: { action: 'REWORD' | 'REJECT' | 'RESTORE' | 'MOVE'; text?: string; slot?: string },
  ) => Promise<void>;
  onAddManualItem?: (slot: string, text: string) => Promise<void>;
  prefillManualText?: string | null;
  onClearPrefill?: () => void;
}

const SLOT_KEYS = Object.keys(SLOT_LABELS);

function ItemCard({
  item,
  isSelected,
  onSelect,
  readOnly,
  onItemAction,
}: {
  item: GatedItem;
  isSelected: boolean;
  onSelect: () => void;
  readOnly: boolean;
  onItemAction?: BriefEditorPanelProps['onItemAction'];
}) {
  const [editing, setEditing] = useState(false);
  const [draftText, setDraftText] = useState(item.reworded_text ?? item.quote);
  const [movingSlot, setMovingSlot] = useState(false);
  const [busy, setBusy] = useState(false);

  const badgeKind =
    item.status === 'UNCLEAR'
      ? 'UNCLEAR'
      : item.polarity === 'EXCLUDE'
        ? 'EXCLUDED'
        : 'CONFIRMED';

  async function runAction(body: {
    action: 'REWORD' | 'REJECT' | 'RESTORE' | 'MOVE';
    text?: string;
    slot?: string;
  }) {
    if (!onItemAction) return;
    setBusy(true);
    try {
      await onItemAction(item.id, body);
      setEditing(false);
      setMovingSlot(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className={`rounded-xl border p-3.5 transition ${
        item.rejected || item.clause_excluded
          ? 'border-dashed border-line-strong bg-surface/60 opacity-75'
          : isSelected
            ? 'border-indigo bg-indigo-soft/55 shadow-[0_0_0_2px_rgba(55,48,163,0.16)]'
            : 'border-line bg-card hover:border-line-strong'
      }`}
    >
      <button
        type="button"
        onClick={onSelect}
        className="w-full cursor-pointer border-0 bg-transparent p-0 text-left"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge kind={badgeKind} />
            {item.source === 'CLIENT_LINK' && (
              <span className="rounded-full border border-[#c5c2eb] bg-indigo-soft px-2 py-0.5 font-mono text-[10px] font-medium text-indigo">
                Client link
              </span>
            )}
            {item.source === 'PASTED_REPLY' && (
              <span className="rounded-full border border-line-strong bg-surface px-2 py-0.5 font-mono text-[10px] font-medium text-ink-secondary">
                Pasted reply
              </span>
            )}
            {item.reworded_text && (
              <span className="rounded-full border border-line bg-indigo-soft px-2 py-0.5 font-mono text-[10px] font-medium text-indigo">
                Added by us
              </span>
            )}
            {item.rejected && (
              <span className="rounded-full bg-subtle px-2 py-0.5 font-mono text-[10px] text-ink-muted">
                Rejected
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums text-ink-muted">
            <span>{SLOT_LABELS[item.slot] ?? item.slot}</span>
            <span aria-hidden="true">·</span>
            <span>C{String(item.clause_id).padStart(2, '0')}</span>
          </div>
        </div>

        {/* Always show original client quote directly beneath any Added-by-us rewording */}
        {item.reworded_text ? (
          <div className="mt-2.5 space-y-1.5">
            <p className="m-0 text-[15px] font-medium leading-snug text-ink">
              {item.reworded_text}
            </p>
            <blockquote className="m-0 border-l-2 border-line-strong pl-2.5 text-xs text-ink-secondary">
              Client wrote: “{item.quote}”
            </blockquote>
          </div>
        ) : (
          <blockquote className="mt-2.5 border-l-2 border-line-strong pl-3 text-[15px] font-medium leading-snug text-ink">
            “{item.quote}”
          </blockquote>
        )}

        {item.reason && (
          <p className="mt-2 flex items-start gap-1.5 text-xs text-ochre-text">
            <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
            <span>{item.reason}</span>
          </p>
        )}
      </button>

      {!readOnly && onItemAction && !item.clause_excluded && (
        <div className="mt-2.5 flex flex-wrap items-center gap-1.5 border-t border-line pt-2.5">
          {!item.rejected ? (
            <>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setDraftText(item.reworded_text ?? item.quote);
                  setEditing((v) => !v);
                  setMovingSlot(false);
                }}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary hover:bg-subtle hover:text-ink"
              >
                <Pencil className="h-3 w-3" aria-hidden="true" />
                Reword
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  setMovingSlot((v) => !v);
                  setEditing(false);
                }}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-ink-secondary hover:bg-subtle hover:text-ink"
              >
                Move slot
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => void runAction({ action: 'REJECT' })}
                className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-terracotta-text hover:bg-terracotta-soft"
              >
                <Trash2 className="h-3 w-3" aria-hidden="true" />
                Reject
              </button>
            </>
          ) : (
            <button
              type="button"
              disabled={busy}
              onClick={() => void runAction({ action: 'RESTORE' })}
              className="inline-flex cursor-pointer items-center gap-1 rounded-md border border-line bg-surface px-2 py-1 text-[11px] font-medium text-indigo hover:bg-indigo-soft"
            >
              <RotateCcw className="h-3 w-3" aria-hidden="true" />
              Restore
            </button>
          )}
        </div>
      )}

      {editing && (
        <div className="mt-2.5 space-y-2 rounded-lg bg-surface p-2.5">
          <input
            type="text"
            value={draftText}
            onChange={(e) => setDraftText(e.target.value)}
            maxLength={1000}
            className="w-full rounded-md border border-line-strong bg-card px-2.5 py-1.5 text-sm text-ink focus:border-indigo"
            aria-label="Reworded item text"
          />
          <div className="flex justify-end gap-1.5">
            <button
              type="button"
              onClick={() => setEditing(false)}
              className="cursor-pointer rounded px-2.5 py-1 text-xs text-ink-secondary hover:bg-subtle"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!draftText.trim() || busy}
              onClick={() => void runAction({ action: 'REWORD', text: draftText.trim() })}
              className="cursor-pointer rounded bg-navy px-2.5 py-1 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
            >
              Save wording
            </button>
          </div>
        </div>
      )}

      {movingSlot && (
        <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded-lg bg-surface p-2.5">
          <select
            defaultValue={item.slot}
            onChange={(e) => void runAction({ action: 'MOVE', slot: e.target.value })}
            aria-label="Move item to slot"
            className="rounded-md border border-line-strong bg-card px-2.5 py-1.5 text-xs text-ink focus:border-indigo"
          >
            {SLOT_KEYS.map((sk) => (
              <option key={sk} value={sk}>
                {SLOT_LABELS[sk]}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={() => setMovingSlot(false)}
            className="cursor-pointer rounded px-2 py-1 text-xs text-ink-secondary hover:bg-subtle"
          >
            Cancel
          </button>
        </div>
      )}
    </div>
  );
}

export function BriefEditorPanel({
  project,
  selectedItemId,
  onSelectItem,
  readOnly = false,
  onItemAction,
  onAddManualItem,
  prefillManualText,
  onClearPrefill,
}: BriefEditorPanelProps) {
  const { analysis, checklist_items } = project;
  const [copied, setCopied] = useState(false);
  const [showAddForm, setShowAddForm] = useState(false);
  const [newSlot, setNewSlot] = useState('features');
  const [newText, setNewText] = useState('');
  const [adding, setAdding] = useState(false);

  const effectiveShowAdd = showAddForm || Boolean(prefillManualText);
  const effectiveNewText = prefillManualText && !newText ? prefillManualText : newText;

  const active = analysis.items.filter((i) => !i.rejected && !i.clause_excluded);
  const rejected = analysis.items.filter((i) => i.rejected || i.clause_excluded);
  const confirmedInclusions = active.filter(
    (i) => i.status === 'CONFIRMED' && i.polarity === 'INCLUDE',
  );
  const confirmedExclusions = active.filter(
    (i) => i.status === 'CONFIRMED' && i.polarity === 'EXCLUDE',
  );
  const unclearItems = active.filter((i) => i.status === 'UNCLEAR');
  const activeChecklist = checklist_items.filter((c) => !c.removed);

  async function handleCopyBrief() {
    await navigator.clipboard.writeText(buildBriefMarkdown(project));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  async function handleAddSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!onAddManualItem || !effectiveNewText.trim()) return;
    setAdding(true);
    try {
      await onAddManualItem(newSlot, effectiveNewText.trim());
      setNewText('');
      setShowAddForm(false);
      onClearPrefill?.();
    } finally {
      setAdding(false);
    }
  }

  return (
    <div className="space-y-6">
      {/* Mode bar + Copy Brief */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3">
        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-secondary">
          <Sparkles className="h-4 w-4 text-indigo" aria-hidden="true" />
          <span>
            <strong className="font-medium text-ink">
              {analysis.mode === 'rules' ? 'Rules fallback' : 'Model + Evidence gate'}
            </strong>
          </span>
          <span aria-hidden="true">·</span>
          <span className="font-mono text-[11px] text-ink-muted">{analysis.model_id}</span>
        </div>
        <button
          type="button"
          onClick={handleCopyBrief}
          className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-2.5 py-1 text-xs font-medium text-ink hover:bg-subtle"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-text" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied Markdown' : 'Copy brief'}
        </button>
      </div>

      {analysis.mode === 'rules' && (
        <div className="flex items-start gap-2.5 rounded-xl border border-[#edd096] bg-ochre-soft/75 px-4 py-3 text-xs text-ochre-text">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <p className="m-0">
            AI analysis was unavailable or over the daily prototype limit, so BriefReady ran in{' '}
            <strong>rules-only mode</strong> through the same deterministic evidence gate.
          </p>
        </div>
      )}

      {/* 1. Confirmed inclusions */}
      <section aria-labelledby="sec-confirmed">
        <div className="mb-2.5 flex items-center gap-2">
          <CheckCircle2 className="h-4 w-4 text-emerald-text" aria-hidden="true" />
          <h2 id="sec-confirmed" className="font-display text-lg font-semibold text-ink">
            Confirmed inclusions
          </h2>
          <span className="font-mono text-xs tabular-nums text-ink-muted">
            ({confirmedInclusions.length})
          </span>
        </div>
        {confirmedInclusions.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-card/60 p-4 text-sm text-ink-secondary">
            Nothing passed the evidence gate as a confirmed inclusion yet.
          </p>
        ) : (
          <div className="space-y-2.5">
            {confirmedInclusions.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                isSelected={item.id === selectedItemId}
                onSelect={() => onSelectItem(item)}
                readOnly={readOnly}
                onItemAction={onItemAction}
              />
            ))}
          </div>
        )}
      </section>

      {/* 2. Exclusions */}
      {confirmedExclusions.length > 0 && (
        <section aria-labelledby="sec-excluded">
          <h2 id="sec-excluded" className="mb-2.5 font-display text-lg font-semibold text-ink">
            Confirmed exclusions{' '}
            <span className="font-mono text-xs font-normal tabular-nums text-ink-muted">
              ({confirmedExclusions.length})
            </span>
          </h2>
          <div className="space-y-2.5">
            {confirmedExclusions.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                isSelected={item.id === selectedItemId}
                onSelect={() => onSelectItem(item)}
                readOnly={readOnly}
                onItemAction={onItemAction}
              />
            ))}
          </div>
        </section>
      )}

      {/* 3. Unclear */}
      <section aria-labelledby="sec-unclear">
        <h2 id="sec-unclear" className="mb-2.5 font-display text-lg font-semibold text-ink">
          Unclear — needs client confirmation{' '}
          <span className="font-mono text-xs font-normal tabular-nums text-ink-muted">
            ({unclearItems.length})
          </span>
        </h2>
        {unclearItems.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-card/60 p-4 text-sm text-ink-secondary">
            No vague or conditional statements flagged.
          </p>
        ) : (
          <div className="space-y-2.5">
            {unclearItems.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                isSelected={item.id === selectedItemId}
                onSelect={() => onSelectItem(item)}
                readOnly={readOnly}
                onItemAction={onItemAction}
              />
            ))}
          </div>
        )}
      </section>

      {/* 4. To be confirmed (Missing) */}
      <section aria-labelledby="sec-missing">
        <h2 id="sec-missing" className="mb-2.5 font-display text-lg font-semibold text-ink">
          To be confirmed{' '}
          <span className="font-mono text-xs font-normal tabular-nums text-ink-muted">
            ({analysis.missing.length})
          </span>
        </h2>
        {analysis.missing.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-card/60 p-4 text-sm text-ink-secondary">
            All relevant decision slots are referenced.
          </p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            {analysis.missing.map((slot) => (
              <div
                key={slot}
                className="flex flex-col items-start gap-1.5 rounded-lg border border-line bg-card px-3.5 py-2.5 text-sm text-ink"
              >
                <span className="font-medium leading-tight">{SLOT_LABELS[slot] ?? slot}</span>
                <StatusBadge kind="MISSING" label="To be confirmed" />
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 5. Added by us */}
      <section aria-labelledby="sec-added">
        <div className="mb-2.5 flex items-center justify-between">
          <h2 id="sec-added" className="font-display text-lg font-semibold text-ink">
            Added by us{' '}
            <span className="font-mono text-xs font-normal tabular-nums text-ink-muted">
              ({analysis.added_items.length})
            </span>
          </h2>
          {!readOnly && onAddManualItem && (
            <button
              type="button"
              onClick={() => setShowAddForm((v) => !v)}
              className="inline-flex cursor-pointer items-center gap-1 rounded-lg border border-line-strong bg-card px-2.5 py-1 text-xs font-medium text-indigo hover:bg-indigo-soft/50"
            >
              <Plus className="h-3.5 w-3.5" aria-hidden="true" />
              Add item
            </button>
          )}
        </div>

        {effectiveShowAdd && !readOnly && (
          <form
            onSubmit={handleAddSubmit}
            className="mb-3 space-y-2.5 rounded-xl border border-indigo/40 bg-indigo-soft/35 p-3.5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="add-item-slot" className="text-xs font-medium text-ink">
                Slot:
              </label>
              <select
                id="add-item-slot"
                value={newSlot}
                onChange={(e) => setNewSlot(e.target.value)}
                className="rounded-md border border-line-strong bg-card px-2.5 py-1 text-xs text-ink"
              >
                {SLOT_KEYS.map((sk) => (
                  <option key={sk} value={sk}>
                    {SLOT_LABELS[sk]}
                  </option>
                ))}
              </select>
            </div>
            <input
              id="add-item-text"
              name="add-item-text"
              type="text"
              value={effectiveNewText}
              onChange={(e) => {
                onClearPrefill?.();
                setNewText(e.target.value);
              }}
              maxLength={1000}
              placeholder="Write a note or proposed requirement (never marked client-confirmed)..."
              className="w-full rounded-md border border-line-strong bg-card px-3 py-2 text-sm text-ink focus:border-indigo"
            />
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setShowAddForm(false);
                  setNewText('');
                  onClearPrefill?.();
                }}
                className="cursor-pointer rounded px-2.5 py-1 text-xs text-ink-secondary hover:bg-subtle"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={!effectiveNewText.trim() || adding}
                className="cursor-pointer rounded bg-navy px-3 py-1 text-xs font-medium text-canvas hover:bg-indigo disabled:opacity-50"
              >
                {adding ? 'Adding…' : 'Save entry'}
              </button>
            </div>
          </form>
        )}

        {analysis.added_items.length === 0 ? (
          <p className="rounded-xl border border-dashed border-line-strong bg-card/60 p-3.5 text-xs text-ink-secondary">
            Freelancer additions appear here separately so they are never mistaken for client-confirmed scope.
          </p>
        ) : (
          <div className="space-y-2">
            {analysis.added_items.map((a) => (
              <div
                key={a.id}
                className="rounded-xl border border-line bg-card px-4 py-3 text-sm text-ink"
              >
                <div className="mb-1 flex items-center justify-between gap-2">
                  <span className="rounded-full bg-indigo-soft px-2 py-0.5 font-mono text-[10px] font-medium text-indigo">
                    Added by us
                  </span>
                  <span className="font-mono text-[11px] text-ink-muted">
                    {SLOT_LABELS[a.slot] ?? a.slot}
                  </span>
                </div>
                <p className="m-0">{a.text}</p>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 6. Checklist snapshot */}
      <section aria-labelledby="sec-checklist-snap">
        <h2 id="sec-checklist-snap" className="mb-2 font-display text-lg font-semibold text-ink">
          Checklist{' '}
          <span className="font-mono text-xs font-normal tabular-nums text-ink-muted">
            ({activeChecklist.filter((c) => c.ticked).length}/{activeChecklist.length})
          </span>
        </h2>
        {activeChecklist.length === 0 ? (
          <p className="text-xs text-ink-secondary">No checklist items yet.</p>
        ) : (
          <ul className="space-y-1 rounded-xl border border-line bg-card p-3.5 text-sm text-ink">
            {activeChecklist.map((c) => (
              <li key={c.id} className="flex items-center gap-2">
                <span aria-hidden="true" className={c.ticked ? 'text-emerald-text' : 'text-ink-muted'}>
                  {c.ticked ? '☑' : '☐'}
                </span>
                <span className="sr-only">{c.ticked ? 'Done:' : 'Not done:'}</span>
                <span className={c.ticked ? 'line-through text-ink-muted' : ''}>{c.label}</span>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* 7. Files mentioned */}
      {analysis.files_mentioned.length > 0 && (
        <section aria-labelledby="sec-files">
          <h2 id="sec-files" className="mb-2 font-display text-lg font-semibold text-ink">
            Files mentioned (not reviewed)
          </h2>
          <div className="flex flex-wrap gap-2">
            {analysis.files_mentioned.map((f) => (
              <span
                key={f}
                className="rounded-md border border-line bg-surface px-2.5 py-1 font-mono text-xs text-ink-secondary"
              >
                {f}
              </span>
            ))}
          </div>
        </section>
      )}

      {/* Rejected / excluded archive (reversible) */}
      {rejected.length > 0 && (
        <section className="border-t border-line pt-4">
          <p className="mb-2 font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-ink-muted">
            Rejected or excluded ({rejected.length})
          </p>
          <div className="space-y-2">
            {rejected.map((item) => (
              <ItemCard
                key={item.id}
                item={item}
                isSelected={item.id === selectedItemId}
                onSelect={() => onSelectItem(item)}
                readOnly={readOnly}
                onItemAction={onItemAction}
              />
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
