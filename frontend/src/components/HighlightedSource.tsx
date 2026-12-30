import { EyeOff, Plus, RotateCcw } from 'lucide-react';
import type { Analysis, GatedItem } from '../api/client';

interface HighlightedSourceProps {
  analysis: Analysis;
  selectedItemId: string | null;
  onSelectItem: (item: GatedItem) => void;
  readOnly?: boolean;
  onToggleClauseExcluded?: (clauseNo: number, excluded: boolean) => void;
  onAddFromClause?: (clauseText: string) => void;
}

interface TextSegment {
  text: string;
  item?: GatedItem;
}

function buildClauseSegments(
  codePoints: string[],
  clauseStart: number,
  clauseEnd: number,
  clauseItems: GatedItem[],
): TextSegment[] {
  const sorted = [...clauseItems].sort((a, b) => a.start - b.start || b.end - a.end);
  const segments: TextSegment[] = [];
  let cursor = clauseStart;

  for (const item of sorted) {
    const start = Math.max(clauseStart, item.start);
    const end = Math.min(clauseEnd, item.end);
    if (start < cursor || end <= start) continue;
    if (start > cursor) {
      segments.push({ text: codePoints.slice(cursor, start).join('') });
    }
    segments.push({ text: codePoints.slice(start, end).join(''), item });
    cursor = end;
  }
  if (cursor < clauseEnd) {
    segments.push({ text: codePoints.slice(cursor, clauseEnd).join('') });
  }
  return segments;
}

function itemHighlightClass(item: GatedItem, isSelected: boolean): string {
  if (item.rejected || item.clause_excluded) {
    return 'rounded px-0.5 line-through opacity-50 text-ink-muted';
  }
  const base =
    item.status === 'UNCLEAR'
      ? 'hl-unclear'
      : item.polarity === 'EXCLUDE'
        ? 'hl-excluded'
        : 'hl-confirmed';
  return isSelected ? `${base} hl-selected` : base;
}

function itemAriaLabel(item: GatedItem, text: string): string {
  const prefix =
    item.rejected || item.clause_excluded
      ? 'REJECTED'
      : item.status === 'UNCLEAR'
        ? 'UNCLEAR'
        : item.polarity === 'EXCLUDE'
          ? 'EXCLUDED'
          : 'CONFIRMED';
  return `${prefix}: ${text}${item.reason ? ` — ${item.reason}` : ''}`;
}

export function HighlightedSource({
  analysis,
  selectedItemId,
  onSelectItem,
  readOnly = false,
  onToggleClauseExcluded,
  onAddFromClause,
}: HighlightedSourceProps) {
  const codePoints = Array.from(analysis.source_text);

  return (
    <div className="rounded-xl border border-line bg-card p-6 shadow-[var(--shadow-paper)]">
      <div className="mb-4 flex items-center justify-between gap-3 border-b border-line pb-3">
        <div>
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-ink-muted">
            Original client message
          </p>
          <p className="mt-0.5 text-xs text-ink-secondary">
            Click any highlighted phrase to jump to its decision and reason.
          </p>
        </div>
        <span className="shrink-0 whitespace-nowrap font-mono text-[11px] tabular-nums text-ink-muted">
          {analysis.clauses.length} clauses
        </span>
      </div>

      <div className="space-y-3 measure text-[15px] leading-[1.7] text-ink">
        {analysis.clauses.map((clause) => {
          const items = analysis.items.filter(
            (it) => it.source === 'CLIENT_MESSAGE' && it.clause_id === clause.id,
          );
          const segments = buildClauseSegments(codePoints, clause.start, clause.end, items);
          const clauseRawText = codePoints.slice(clause.start, clause.end).join('');
          const isExcluded = Boolean(clause.excluded);
          const covColor = isExcluded
            ? 'text-ink-muted line-through'
            : clause.coverage === 'USED'
              ? 'text-emerald-text'
              : clause.coverage === 'VAGUE'
                ? 'text-ochre-text'
                : 'text-ink-muted';

          return (
            <div key={clause.id} className="group flex items-start gap-3">
              <span
                className={`mt-1 w-7 shrink-0 select-none text-right font-mono text-[11px] tabular-nums ${covColor}`}
                title={`Clause ${clause.id}: ${isExcluded ? 'Excluded' : clause.coverage.replace('_', ' ')}`}
              >
                {String(clause.id).padStart(2, '0')}
              </span>
              <div className="min-w-0 flex-1">
                <p
                  className={`m-0 whitespace-pre-wrap break-words ${
                    isExcluded ? 'text-ink-muted line-through opacity-60' : ''
                  }`}
                >
                  {segments.map((seg, idx) =>
                    seg.item ? (
                      <button
                        key={`${clause.id}-${seg.item.id}-${idx}`}
                        type="button"
                        onClick={() => onSelectItem(seg.item!)}
                        className={`inline cursor-pointer border-0 text-left font-inherit transition-shadow ${itemHighlightClass(
                          seg.item,
                          seg.item.id === selectedItemId,
                        )}`}
                        aria-label={itemAriaLabel(seg.item, seg.text)}
                        aria-pressed={seg.item.id === selectedItemId}
                      >
                        {seg.text}
                      </button>
                    ) : (
                      <span key={`${clause.id}-t-${idx}`}>{seg.text}</span>
                    ),
                  )}
                </p>

                {!readOnly && (onToggleClauseExcluded || onAddFromClause) && (
                  <div className="mt-1 flex flex-wrap items-center gap-2 opacity-80 transition group-hover:opacity-100 sm:opacity-0">
                    {!isExcluded && clause.coverage === 'NOT_USED' && onAddFromClause && (
                      <button
                        type="button"
                        onClick={() => onAddFromClause(clauseRawText)}
                        className="inline-flex min-h-[26px] cursor-pointer items-center gap-1 rounded bg-surface px-2 py-1 font-mono text-[10px] text-indigo hover:bg-indigo-soft"
                      >
                        <Plus className="h-3 w-3" aria-hidden="true" />
                        Add manually
                      </button>
                    )}
                    {onToggleClauseExcluded && (
                      <button
                        type="button"
                        onClick={() => onToggleClauseExcluded(clause.id, !isExcluded)}
                        className="inline-flex min-h-[26px] cursor-pointer items-center gap-1 rounded bg-surface px-2 py-1 font-mono text-[10px] text-ink-secondary hover:bg-subtle"
                      >
                        {isExcluded ? (
                          <>
                            <RotateCcw className="h-3 w-3" aria-hidden="true" />
                            Restore clause
                          </>
                        ) : (
                          <>
                            <EyeOff className="h-3 w-3" aria-hidden="true" />
                            Not from client
                          </>
                        )}
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {analysis.files_mentioned.length > 0 && (
        <div className="mt-5 rounded-lg border border-line bg-surface p-3.5">
          <p className="font-mono text-[11px] font-medium uppercase tracking-[0.05em] text-ink-muted">
            Files mentioned (not reviewed)
          </p>
          <ul className="mt-1.5 flex flex-wrap gap-2">
            {analysis.files_mentioned.map((f) => (
              <li
                key={f}
                className="rounded-md border border-line bg-card px-2 py-0.5 font-mono text-xs text-ink-secondary"
              >
                {f}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
