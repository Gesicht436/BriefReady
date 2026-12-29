import { CheckCircle2, AlertTriangle, CircleDashed, MinusCircle } from 'lucide-react';

export type BadgeKind = 'CONFIRMED' | 'UNCLEAR' | 'MISSING' | 'EXCLUDED';

interface StatusBadgeProps {
  kind: BadgeKind;
  label?: string;
}

export function StatusBadge({ kind, label }: StatusBadgeProps) {
  if (kind === 'CONFIRMED') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-emerald-text border border-[#b7dcc6]">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Confirmed'}</span>
      </span>
    );
  }
  if (kind === 'EXCLUDED') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-terracotta-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-[#7f1d1d] border border-[#eabdbd]">
        <MinusCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Confirmed exclusion'}</span>
      </span>
    );
  }
  if (kind === 'UNCLEAR') {
    return (
      <span className="inline-flex items-center gap-1.5 rounded-full bg-ochre-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-ochre-text border border-[#edd096]">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Unclear'}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-[#ece8e1] px-2.5 py-0.5 text-xs font-medium tracking-wide text-[#44403c] border border-line-strong">
      <CircleDashed className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label ?? 'Missing'}</span>
    </span>
  );
}
