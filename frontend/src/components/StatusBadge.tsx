import { CheckCircle2, AlertTriangle, CircleDashed, MinusCircle } from 'lucide-react';

export type BadgeKind = 'CONFIRMED' | 'UNCLEAR' | 'MISSING' | 'EXCLUDED';

interface StatusBadgeProps {
  kind: BadgeKind;
  label?: string;
}

export function StatusBadge({ kind, label }: StatusBadgeProps) {
  if (kind === 'CONFIRMED') {
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-[#b7dcc6] bg-emerald-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-emerald-text">
        <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Confirmed'}</span>
      </span>
    );
  }
  if (kind === 'EXCLUDED') {
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-[#eabdbd] bg-terracotta-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-[#7f1d1d]">
        <MinusCircle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Confirmed exclusion'}</span>
      </span>
    );
  }
  if (kind === 'UNCLEAR') {
    return (
      <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-[#edd096] bg-ochre-soft px-2.5 py-0.5 text-xs font-medium tracking-wide text-ochre-text">
        <AlertTriangle className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>{label ?? 'Unclear'}</span>
      </span>
    );
  }
  return (
    <span className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line-strong bg-[#ece8e1] px-2.5 py-0.5 text-xs font-medium tracking-wide text-[#44403c]">
      <CircleDashed className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label ?? 'Missing'}</span>
    </span>
  );
}
