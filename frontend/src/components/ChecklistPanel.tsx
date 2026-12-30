import * as Checkbox from '@radix-ui/react-checkbox';
import { Check, Copy, Pencil, Plus, RotateCcw, Trash2 } from 'lucide-react';
import { useState } from 'react';
import type { ChecklistItem } from '../api/client';
import { buildChecklistMarkdown } from '../utils/copyMarkdown';

interface ChecklistPanelProps {
  title: string;
  items: ChecklistItem[];
  readOnly?: boolean;
  onAdd?: (label: string) => Promise<void>;
  onUpdate?: (
    item: ChecklistItem,
    patch: { ticked?: boolean; label?: string; removed?: boolean },
  ) => Promise<void>;
}

export function ChecklistPanel({
  title,
  items,
  readOnly = false,
  onAdd,
  onUpdate,
}: ChecklistPanelProps) {
  const [newLabel, setNewLabel] = useState('');
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftLabel, setDraftLabel] = useState('');

  const active = items.filter((c) => !c.removed);
  const removed = items.filter((c) => c.removed);

  async function handleCopy() {
    await navigator.clipboard.writeText(buildChecklistMarkdown(title, items));
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!onAdd || !newLabel.trim()) return;
    setBusy(true);
    try {
      await onAdd(newLabel.trim());
      setNewLabel('');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3">
        <p className="m-0 text-xs text-ink-secondary">
          Seeded strictly from <strong className="text-emerald-text">Confirmed inclusions</strong>{' '}
          (deliverables, pages, features).
        </p>
        <button
          type="button"
          onClick={handleCopy}
          className="inline-flex shrink-0 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-line-strong bg-card px-2.5 py-1 text-xs font-medium text-ink hover:bg-subtle"
        >
          {copied ? <Check className="h-3.5 w-3.5 text-emerald-text" /> : <Copy className="h-3.5 w-3.5" />}
          {copied ? 'Copied Markdown' : 'Copy checklist'}
        </button>
      </div>

      {!readOnly && onAdd && (
        <form onSubmit={handleAdd} className="flex gap-2">
          <label htmlFor="new-checklist-item" className="sr-only">
            Add a checklist item
          </label>
          <input
            id="new-checklist-item"
            name="new-checklist-item"
            aria-label="Add a checklist item"
            type="text"
            value={newLabel}
            onChange={(e) => setNewLabel(e.target.value)}
            maxLength={500}
            placeholder="Add a checklist item..."
            className="flex-1 rounded-lg border border-line-strong bg-card px-3 py-2 text-sm text-ink placeholder:text-ink-muted focus:border-indigo"
          />
          <button
            type="submit"
            disabled={!newLabel.trim() || busy}
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-navy px-3.5 py-2 text-sm font-medium text-canvas hover:bg-indigo disabled:opacity-50"
          >
            <Plus className="h-4 w-4" aria-hidden="true" />
            Add
          </button>
        </form>
      )}

      {active.length === 0 ? (
        <p className="rounded-xl border border-dashed border-line-strong bg-card/60 p-5 text-sm text-ink-secondary">
          No checklist items yet. Add one above or confirm deliverables in your brief.
        </p>
      ) : (
        <ul className="space-y-2">
          {active.map((item) => (
            <li
              key={item.id}
              className="rounded-xl border border-line bg-card px-4 py-3 shadow-[var(--shadow-card)]"
            >
              {editingId === item.id ? (
                <div className="flex flex-wrap gap-2">
                  <input
                    id={`rename-checklist-${item.id}`}
                    name={`rename-checklist-${item.id}`}
                    aria-label="Rename checklist item"
                    type="text"
                    value={draftLabel}
                    onChange={(e) => setDraftLabel(e.target.value)}
                    maxLength={500}
                    className="flex-1 rounded-md border border-line-strong bg-canvas px-2.5 py-1 text-sm text-ink"
                  />
                  <button
                    type="button"
                    onClick={async () => {
                      if (!onUpdate || !draftLabel.trim()) return;
                      await onUpdate(item, { label: draftLabel.trim() });
                      setEditingId(null);
                    }}
                    className="cursor-pointer rounded bg-navy px-3 py-1 text-xs font-medium text-canvas hover:bg-indigo"
                  >
                    Save
                  </button>
                  <button
                    type="button"
                    onClick={() => setEditingId(null)}
                    className="cursor-pointer rounded px-2 py-1 text-xs text-ink-secondary hover:bg-subtle"
                  >
                    Cancel
                  </button>
                </div>
              ) : (
                <div className="flex items-center justify-between gap-3">
                  <label className="flex flex-1 cursor-pointer items-center gap-3 text-sm text-ink">
                    <Checkbox.Root
                      checked={item.ticked}
                      disabled={readOnly || !onUpdate}
                      aria-label={`Mark "${item.label}" ${item.ticked ? 'incomplete' : 'done'}`}
                      onCheckedChange={(v) => void onUpdate?.(item, { ticked: v === true })}
                      className="flex h-6 w-6 shrink-0 items-center justify-center rounded border border-line-strong bg-canvas data-[state=checked]:border-emerald data-[state=checked]:bg-emerald"
                    >
                      <Checkbox.Indicator>
                        <Check className="h-3.5 w-3.5 text-canvas" />
                      </Checkbox.Indicator>
                    </Checkbox.Root>
                    <span className={item.ticked ? 'text-ink-muted line-through' : ''}>
                      {item.label}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 font-mono text-[10px] ${
                        item.source === 'CONFIRMED'
                          ? 'bg-emerald-soft text-emerald-text'
                          : 'bg-indigo-soft text-indigo'
                      }`}
                    >
                      {item.source === 'CONFIRMED' ? 'Confirmed' : 'Added by us'}
                    </span>
                  </label>

                  {!readOnly && onUpdate && (
                    <div className="flex items-center gap-1">
                      <button
                        type="button"
                        aria-label={`Rename ${item.label}`}
                        onClick={() => {
                          setEditingId(item.id);
                          setDraftLabel(item.label);
                        }}
                        className="cursor-pointer rounded p-1.5 text-ink-secondary hover:bg-subtle hover:text-ink"
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                      <button
                        type="button"
                        aria-label={`Remove ${item.label}`}
                        onClick={() => void onUpdate(item, { removed: true })}
                        className="cursor-pointer rounded p-1.5 text-terracotta-text hover:bg-terracotta-soft"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </button>
                    </div>
                  )}
                </div>
              )}
            </li>
          ))}
        </ul>
      )}

      {removed.length > 0 && (
        <div className="border-t border-line pt-4">
          <p className="mb-2 font-mono text-[11px] uppercase tracking-[0.05em] text-ink-muted">
            Removed ({removed.length})
          </p>
          <ul className="space-y-1.5">
            {removed.map((item) => (
              <li
                key={item.id}
                className="flex items-center justify-between rounded-lg border border-dashed border-line-strong bg-surface/60 px-3 py-2 text-xs text-ink-muted"
              >
                <span className="line-through">{item.label}</span>
                {!readOnly && onUpdate && (
                  <button
                    type="button"
                    onClick={() => void onUpdate(item, { removed: false })}
                    className="inline-flex cursor-pointer items-center gap-1 rounded px-2 py-0.5 font-medium text-indigo hover:bg-indigo-soft"
                  >
                    <RotateCcw className="h-3 w-3" aria-hidden="true" />
                    Restore
                  </button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
