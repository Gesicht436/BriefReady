import {
  BookOpen,
  Calendar,
  CalendarClock,
  Check,
  CheckCircle2,
  FileCode2,
  FileText,
  Globe,
  HelpCircle,
  Image,
  LayoutDashboard,
  LayoutGrid,
  Link2,
  Mail,
  MinusCircle,
  Palette,
  PenTool,
  Rocket,
  Smartphone,
  Target,
  UserCheck,
  Users,
  Wrench,
} from 'lucide-react';

function StylePreviewSvg({ visualKey }: { visualKey: string }) {
  if (visualKey === 'style_minimal') {
    return (
      <svg
        viewBox="0 0 180 76"
        className="h-[68px] w-full rounded-lg border border-line bg-[#fafaf8]"
        aria-hidden="true"
      >
        <rect x="14" y="14" width="70" height="8" rx="4" fill="#1e1b4b" />
        <rect x="14" y="29" width="122" height="5" rx="2.5" fill="#c7c4d6" />
        <rect x="14" y="39" width="96" height="5" rx="2.5" fill="#d9d7e3" />
        <rect x="14" y="54" width="44" height="10" rx="5" fill="#3730a3" />
      </svg>
    );
  }
  if (visualKey === 'style_bold') {
    return (
      <svg
        viewBox="0 0 180 76"
        className="h-[68px] w-full rounded-lg bg-[#1e1b4b]"
        aria-hidden="true"
      >
        <rect x="14" y="16" width="66" height="9" rx="4.5" fill="#faf8f5" />
        <rect x="14" y="32" width="52" height="6" rx="3" fill="#e5e1f5" />
        <rect x="14" y="48" width="40" height="11" rx="5.5" fill="#f59e0b" />
        <circle cx="136" cy="38" r="24" fill="#ea580c" />
      </svg>
    );
  }
  if (visualKey === 'style_editorial') {
    return (
      <svg
        viewBox="0 0 180 76"
        className="h-[68px] w-full rounded-lg border border-[#e2dbd0] bg-[#faf8f5]"
        aria-hidden="true"
      >
        <rect x="14" y="12" width="28" height="3" rx="1.5" fill="#b24322" />
        <rect x="14" y="21" width="98" height="9" rx="2" fill="#1c1917" />
        <rect x="14" y="37" width="84" height="4" rx="2" fill="#a8a29e" />
        <rect x="14" y="46" width="76" height="4" rx="2" fill="#d6d3d1" />
        <rect x="118" y="18" width="48" height="44" rx="4" fill="#e7f3ec" stroke="#b7dcc6" />
      </svg>
    );
  }
  return (
    <svg
      viewBox="0 0 180 76"
      className="h-[68px] w-full rounded-lg bg-[#141413]"
      aria-hidden="true"
    >
      <rect x="14" y="14" width="152" height="10" rx="3" fill="#27272a" />
      <circle cx="23" cy="19" r="2.2" fill="#22c55e" />
      <rect x="14" y="33" width="66" height="29" rx="4" fill="#27272a" stroke="#3f3f46" />
      <rect x="88" y="33" width="78" height="29" rx="4" fill="#1f1f23" stroke="#3f3f46" />
      <rect x="22" y="42" width="44" height="4" rx="2" fill="#6366f1" />
      <rect x="96" y="42" width="54" height="4" rx="2" fill="#a1a1aa" />
      <rect x="96" y="51" width="38" height="4" rx="2" fill="#52525b" />
    </svg>
  );
}

function OptionIcon({ visualKey }: { visualKey: string | null | undefined }) {
  const cls = 'h-4 w-4 shrink-0 text-indigo';
  switch (visualKey) {
    case 'web':
      return <Globe className={cls} aria-hidden="true" />;
    case 'app':
      return <LayoutDashboard className={cls} aria-hidden="true" />;
    case 'brand':
      return <Palette className={cls} aria-hidden="true" />;
    case 'copy':
      return <BookOpen className={cls} aria-hidden="true" />;
    case 'form':
      return <Mail className={cls} aria-hidden="true" />;
    case 'gallery':
      return <Image className={cls} aria-hidden="true" />;
    case 'calendar':
    case 'cal_fast':
    case 'cal_2w':
    case 'cal_1m':
      return <Calendar className={cls} aria-hidden="true" />;
    case 'cal_flex':
      return <CalendarClock className={cls} aria-hidden="true" />;
    case 'grid':
      return <LayoutGrid className={cls} aria-hidden="true" />;
    case 'pages_1':
    case 'pages_3':
    case 'pages_5':
    case 'pages_many':
      return <FileText className={cls} aria-hidden="true" />;
    case 'user':
      return <UserCheck className={cls} aria-hidden="true" />;
    case 'split':
      return <Users className={cls} aria-hidden="true" />;
    case 'pen':
      return <PenTool className={cls} aria-hidden="true" />;
    case 'rocket':
      return <Rocket className={cls} aria-hidden="true" />;
    case 'files':
      return <FileCode2 className={cls} aria-hidden="true" />;
    case 'check':
      return <CheckCircle2 className={cls} aria-hidden="true" />;
    case 'target':
      return <Target className={cls} aria-hidden="true" />;
    case 'mobile':
      return <Smartphone className={cls} aria-hidden="true" />;
    case 'link':
      return <Link2 className={cls} aria-hidden="true" />;
    case 'wrench':
      return <Wrench className={cls} aria-hidden="true" />;
    case 'minus':
      return <MinusCircle className="h-4 w-4 shrink-0 text-terracotta-text" aria-hidden="true" />;
    default:
      return <HelpCircle className="h-4 w-4 shrink-0 text-ink-muted" aria-hidden="true" />;
  }
}

export interface ChoiceCardOption {
  id: string;
  label: string;
  concrete: boolean;
  visual_key?: string | null;
}

interface ChoiceCardProps {
  option: ChoiceCardOption;
  selected: boolean;
  disabled?: boolean;
  onSelect: () => void;
}

const STYLE_KEYS = new Set(['style_minimal', 'style_bold', 'style_editorial', 'style_dark']);

export function ChoiceCard({ option, selected, disabled = false, onSelect }: ChoiceCardProps) {
  const isStyle = option.visual_key ? STYLE_KEYS.has(option.visual_key) : false;

  return (
    <button
      type="button"
      role="radio"
      aria-checked={selected}
      disabled={disabled}
      onClick={onSelect}
      className={`group flex min-h-[48px] w-full cursor-pointer flex-col items-stretch gap-2 rounded-xl border p-3 text-left transition disabled:cursor-default ${
        selected
          ? 'border-indigo bg-indigo-soft/65 shadow-[0_0_0_2px_rgba(55,48,163,0.18)]'
          : 'border-line-strong bg-card hover:border-indigo/60 hover:bg-[#fffefc]'
      }`}
    >
      {isStyle && option.visual_key && <StylePreviewSvg visualKey={option.visual_key} />}
      <div className="flex items-center justify-between gap-2.5">
        <div className="flex min-w-0 items-center gap-2.5">
          {!isStyle && <OptionIcon visualKey={option.visual_key} />}
          <span className={`text-sm font-medium ${selected ? 'text-navy' : 'text-ink'}`}>
            {option.label}
          </span>
        </div>
        <span
          className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border transition ${
            selected
              ? 'border-indigo bg-indigo text-canvas'
              : 'border-line-strong bg-canvas group-hover:border-indigo/60'
          }`}
          aria-hidden="true"
        >
          {selected && <Check className="h-3 w-3" />}
        </span>
      </div>
    </button>
  );
}
