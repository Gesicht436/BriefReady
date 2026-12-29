import { AlertCircle, CheckCircle2, Info, Sparkles } from 'lucide-react';
import type { Analysis, GatedItem } from '../api/client';
import { SLOT_LABELS } from '../data/samples';
import { StatusBadge } from './StatusBadge';

interface AnalysisPanelProps {
  analysis: Analysis;
  selectedItemId: string | null;
  onSelectItem: (item: GatedItem) => void;
}

function ItemCard({
  item,
  isSelected,
  onSelect,
}: {
  item: GatedItem;
  isSelected: boolean;
  onSelect: () => void;
}) {
  const badgeKind =
    item.status === 'UNCLEAR'
      ? 'UNCLEAR'
      : item.polarity === 'EXCLUDE'
        ? 'EXCLUDED'
        : 'CONFIRMED';

  return (
    <button
      type="button"
      onClick={onSelect}
      className={`w-full cursor-pointer rounded-xl border p-3.5 text-left transition ${
        isSelected
          ? 'border-indigo bg-indigo-soft/55 shadow-[0_0_0_2px_rgba(55,48,163,0.16)]'
          : 'border-line bg-card hover:border-line-strong hover:bg-[#fffefc]'
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <StatusBadge kind={badgeKind} />
        <div className="flex items-center gap-2 font-mono text-[11px] tabular-nums text-ink-muted">
          <span>{SLOT_LABELS[item.slot] ?? item.slot}</span>
          <span aria-hidden="true">·</span>
          <span>C{String(item.clause_id).padStart(2, '0')}</span>
        </div>
      </div>
      <blockquote className="mt-2.5 border-l-2 border-line-strong pl-3 text-[15px] font-medium leading-snug text-ink">
        “{item.quote}”
      </blockquote>
      {item.reason && (
        <p className="mt-2 flex items-start gap-1.5 text-xs text-ochre-text">
          <AlertCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span>{item.reason}</span>
        </p>
      )}
    </button>
  );
}

export function AnalysisPanel({
  analysis,
  selectedItemId,
  onSelectItem,
}: AnalysisPanelProps) {
  const confirmedInclusions = analysis.items.filter(
    (i) => i.status === 'CONFIRMED' && i.polarity === 'INCLUDE',
  );
  const confirmedExclusions = analysis.items.filter(
    (i) => i.status === 'CONFIRMED' && i.polarity === 'EXCLUDE',
  );
  const unclearItems = analysis.items.filter((i) => i.status === 'UNCLEAR');

  return (
    <div className="space-y-6">
      {/* Mode & Rule summary bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-surface px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-ink-secondary">
          <Sparkles className="h-4 w-4 text-indigo" aria-hidden="true" />
          <span>
            Mode:{' '}
            <strong className="font-medium text-ink">
              {analysis.mode === 'rules' ? 'Rules fallback' : 'Model + Evidence gate'}
            </strong>
          </span>
          <span aria-hidden="true">·</span>
          <span className="font-mono text-[11px] text-ink-muted">{analysis.model_id}</span>
        </div>
        <div className="flex items-center gap-3 font-mono text-[11px] tabular-nums text-ink-muted">
          <span className="text-emerald-text">{confirmedInclusions.length} confirmed</span>
          <span className="text-terracotta-text">{confirmedExclusions.length} excluded</span>
          <span className="text-ochre-text">{unclearItems.length} unclear</span>
          <span>{analysis.missing.length} missing</span>
        </div>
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
          <h2
            id="sec-confirmed"
            className="font-display text-lg font-semibold tracking-tight text-ink"
          >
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
              />
            ))}
          </div>
        )}
      </section>

      {/* 2. Confirmed exclusions */}
      {confirmedExclusions.length > 0 && (
        <section aria-labelledby="sec-excluded">
          <h2
            id="sec-excluded"
            className="mb-2.5 font-display text-lg font-semibold tracking-tight text-ink"
          >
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
              />
            ))}
          </div>
        </section>
      )}

      {/* 3. Unclear */}
      <section aria-labelledby="sec-unclear">
        <h2
          id="sec-unclear"
          className="mb-2.5 font-display text-lg font-semibold tracking-tight text-ink"
        >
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
              />
            ))}
          </div>
        )}
      </section>

      {/* 4. Missing / To be confirmed */}
      <section aria-labelledby="sec-missing">
        <h2
          id="sec-missing"
          className="mb-2.5 font-display text-lg font-semibold tracking-tight text-ink"
        >
          Missing — To be confirmed{' '}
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
                className="flex items-center gap-2 rounded-lg border border-line bg-card px-3 py-2 text-sm text-ink"
              >
                <StatusBadge kind="MISSING" label="To be confirmed" />
                <span className="truncate">{SLOT_LABELS[slot] ?? slot}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
