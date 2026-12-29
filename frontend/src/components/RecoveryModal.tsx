import * as Dialog from '@radix-ui/react-dialog';
import * as Checkbox from '@radix-ui/react-checkbox';
import { Check, Copy, Download, ShieldAlert } from 'lucide-react';
import { useState } from 'react';

interface RecoveryModalProps {
  recoveryUrl: string | null;
  onConfirmSaved: () => void;
}

export function RecoveryModal({ recoveryUrl, onConfirmSaved }: RecoveryModalProps) {
  const [copied, setCopied] = useState(false);
  const [checked, setChecked] = useState(false);

  if (!recoveryUrl) return null;

  async function handleCopy() {
    if (!recoveryUrl) return;
    await navigator.clipboard.writeText(recoveryUrl);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  function handleDownload() {
    if (!recoveryUrl) return;
    const text = [
      'BriefReady Workspace Recovery Link',
      '==================================',
      '',
      'Anyone with this link controls your private workspace.',
      'Losing both this link and your browser cookie loses your data.',
      '',
      recoveryUrl,
      '',
    ].join('\n');
    const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'briefready-recovery-link.txt';
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Dialog.Root open={true}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
        <Dialog.Content
          onEscapeKeyDown={(e) => e.preventDefault()}
          onPointerDownOutside={(e) => e.preventDefault()}
          className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,520px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl"
        >
          <div className="mb-3 flex items-center gap-2.5 text-ochre-text">
            <ShieldAlert className="h-5 w-5 shrink-0" aria-hidden="true" />
            <Dialog.Title className="font-display text-2xl font-semibold text-ink">
              Save your recovery link
            </Dialog.Title>
          </div>
          <Dialog.Description className="text-sm leading-relaxed text-ink-secondary">
            BriefReady uses no login or passwords. Anyone with this private link controls your
            workspace, and it is shown <strong>only once</strong>.
          </Dialog.Description>

          <div className="mt-4 rounded-lg border border-line-strong bg-surface p-3 font-mono text-xs break-all text-navy">
            {recoveryUrl}
          </div>

          <div className="mt-4 flex flex-wrap gap-2.5">
            <button
              type="button"
              onClick={handleCopy}
              className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-subtle"
            >
              {copied ? <Check className="h-4 w-4 text-emerald-text" /> : <Copy className="h-4 w-4" />}
              {copied ? 'Copied' : 'Copy link'}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              className="inline-flex cursor-pointer items-center gap-2 rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-subtle"
            >
              <Download className="h-4 w-4" />
              Download as .txt
            </button>
          </div>

          <label className="mt-5 flex cursor-pointer items-start gap-2.5 rounded-lg bg-ochre-soft/60 p-3 text-sm text-ochre-text">
            <Checkbox.Root
              checked={checked}
              onCheckedChange={(val) => setChecked(val === true)}
              className="mt-0.5 flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded border border-[#b45309] bg-card"
            >
              <Checkbox.Indicator>
                <Check className="h-3.5 w-3.5 text-ochre-text" />
              </Checkbox.Indicator>
            </Checkbox.Root>
            <span>
              I saved this recovery link somewhere safe. I understand losing both it and this browser
              cookie loses my workspace data.
            </span>
          </label>

          <div className="mt-5 flex justify-end">
            <button
              type="button"
              disabled={!checked}
              onClick={onConfirmSaved}
              className="cursor-pointer rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas transition hover:bg-indigo disabled:cursor-not-allowed disabled:opacity-45"
            >
              Continue to workspace
            </button>
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
