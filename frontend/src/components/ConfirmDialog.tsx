import * as Dialog from '@radix-ui/react-dialog';
import { useState } from 'react';

interface ConfirmDialogProps {
  open: boolean;
  title: string;
  description: string;
  confirmLabel: string;
  destructive?: boolean;
  requireTypeText?: string;
  onConfirm: () => Promise<void> | void;
  onClose: () => void;
  returnFocusRef?: React.RefObject<HTMLElement | null>;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel,
  destructive = false,
  requireTypeText,
  onConfirm,
  onClose,
  returnFocusRef,
}: ConfirmDialogProps) {
  const [typed, setTyped] = useState('');
  const [busy, setBusy] = useState(false);

  const canConfirm = requireTypeText ? typed === requireTypeText : true;

  async function handleConfirm() {
    if (!canConfirm || busy) return;
    setBusy(true);
    try {
      await onConfirm();
      setTyped('');
      onClose();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(val) => {
        if (!val) {
          setTyped('');
          onClose();
        }
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
        <Dialog.Content
          onCloseAutoFocus={(e) => {
            if (returnFocusRef?.current) {
              e.preventDefault();
              returnFocusRef.current.focus();
            }
          }}
          className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,440px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl"
        >
          <Dialog.Title className="font-display text-xl font-semibold text-ink">
            {title}
          </Dialog.Title>
          <Dialog.Description className="mt-2 text-sm leading-relaxed text-ink-secondary">
            {description}
          </Dialog.Description>

          {requireTypeText && (
            <div className="mt-4">
              <label
                htmlFor="confirm-type-input"
                className="mb-1.5 block text-xs font-medium text-ink"
              >
                Type <code className="rounded bg-surface px-1 font-mono">{requireTypeText}</code> to
                confirm
              </label>
              <input
                id="confirm-type-input"
                name="confirm-type-input"
                type="text"
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                autoComplete="off"
                placeholder={requireTypeText}
                className="w-full rounded-lg border border-line-strong bg-canvas px-3 py-2 font-mono text-sm text-ink focus:border-terracotta"
              />
            </div>
          )}

          <div className="mt-5 flex justify-end gap-2.5">
            <button
              type="button"
              onClick={() => {
                setTyped('');
                onClose();
              }}
              className="cursor-pointer rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-subtle"
            >
              Cancel
            </button>
            <button
              type="button"
              disabled={!canConfirm || busy}
              onClick={handleConfirm}
              className={`cursor-pointer rounded-lg px-3.5 py-2 text-sm font-medium text-canvas transition disabled:cursor-not-allowed disabled:opacity-45 ${
                destructive ? 'bg-terracotta hover:bg-[#9a3412]' : 'bg-navy hover:bg-indigo'
              }`}
            >
              {busy ? 'Working…' : confirmLabel}
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
