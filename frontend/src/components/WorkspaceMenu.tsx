import * as Checkbox from '@radix-ui/react-checkbox';
import * as Dialog from '@radix-ui/react-dialog';
import * as DropdownMenu from '@radix-ui/react-dropdown-menu';
import { Check, KeyRound, LogOut, MoreHorizontal, Trash2 } from 'lucide-react';
import { useRef, useState } from 'react';
import { ConfirmDialog } from './ConfirmDialog';

interface WorkspaceMenuProps {
  onRotateKey: (endOtherSessions: boolean) => Promise<void>;
  onForgetBrowser: () => Promise<void>;
  onDeleteWorkspace: () => Promise<void>;
}

export function WorkspaceMenu({
  onRotateKey,
  onForgetBrowser,
  onDeleteWorkspace,
}: WorkspaceMenuProps) {
  const [rotateOpen, setRotateOpen] = useState(false);
  const [endOthers, setEndOthers] = useState(true);
  const [rotating, setRotating] = useState(false);
  const [forgetOpen, setForgetOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);

  async function handleRotate() {
    setRotating(true);
    try {
      await onRotateKey(endOthers);
      setRotateOpen(false);
    } finally {
      setRotating(false);
    }
  }

  return (
    <>
      <DropdownMenu.Root>
        <DropdownMenu.Trigger asChild>
          <button
            ref={triggerRef}
            type="button"
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-ink hover:bg-subtle"
            aria-label="Workspace settings"
          >
            <MoreHorizontal className="h-4 w-4 text-ink-secondary" aria-hidden="true" />
            <span className="hidden sm:inline">Workspace</span>
          </button>
        </DropdownMenu.Trigger>
        <DropdownMenu.Portal>
          <DropdownMenu.Content
            align="end"
            sideOffset={6}
            className="z-40 min-w-[210px] rounded-xl border border-line bg-card p-1.5 shadow-lg"
          >
            <DropdownMenu.Item
              onSelect={() => setRotateOpen(true)}
              className="flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink outline-none hover:bg-subtle focus:bg-subtle"
            >
              <KeyRound className="h-4 w-4 text-indigo" aria-hidden="true" />
              Replace recovery link
            </DropdownMenu.Item>
            <DropdownMenu.Item
              onSelect={() => setForgetOpen(true)}
              className="flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-ink outline-none hover:bg-subtle focus:bg-subtle"
            >
              <LogOut className="h-4 w-4 text-ink-secondary" aria-hidden="true" />
              Forget this browser
            </DropdownMenu.Item>
            <DropdownMenu.Separator className="my-1 h-px bg-line" />
            <DropdownMenu.Item
              onSelect={() => setDeleteOpen(true)}
              className="flex cursor-pointer items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-[#7f1d1d] outline-none hover:bg-terracotta-soft focus:bg-terracotta-soft"
            >
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              Delete workspace
            </DropdownMenu.Item>
          </DropdownMenu.Content>
        </DropdownMenu.Portal>
      </DropdownMenu.Root>

      {/* Replace recovery link modal */}
      <Dialog.Root open={rotateOpen} onOpenChange={setRotateOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-[#1c1917]/40 backdrop-blur-[2px]" />
          <Dialog.Content
            onCloseAutoFocus={(e) => {
              if (triggerRef.current) {
                e.preventDefault();
                triggerRef.current.focus();
              }
            }}
            className="fixed left-1/2 top-1/2 z-50 w-[min(92vw,440px)] -translate-x-1/2 -translate-y-1/2 rounded-2xl border border-line bg-card p-6 shadow-xl"
          >
            <Dialog.Title className="font-display text-xl font-semibold text-ink">
              Replace recovery link?
            </Dialog.Title>
            <Dialog.Description className="mt-2 text-sm leading-relaxed text-ink-secondary">
              This generates a new private link and immediately revokes the old one. You will need
              to save the new link.
            </Dialog.Description>
            <label className="mt-4 flex cursor-pointer items-start gap-2.5 rounded-lg bg-surface p-3 text-sm text-ink">
              <Checkbox.Root
                checked={endOthers}
                onCheckedChange={(v) => setEndOthers(v === true)}
                className="mt-0.5 flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded border border-line-strong bg-card"
              >
                <Checkbox.Indicator>
                  <Check className="h-3.5 w-3.5 text-indigo" />
                </Checkbox.Indicator>
              </Checkbox.Root>
              <span>Also sign out all other browsers using this workspace</span>
            </label>
            <div className="mt-5 flex justify-end gap-2.5">
              <button
                type="button"
                onClick={() => setRotateOpen(false)}
                className="cursor-pointer rounded-lg border border-line-strong bg-card px-3.5 py-2 text-sm font-medium text-ink hover:bg-subtle"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={rotating}
                onClick={handleRotate}
                className="cursor-pointer rounded-lg bg-navy px-3.5 py-2 text-sm font-medium text-canvas hover:bg-indigo disabled:opacity-50"
              >
                {rotating ? 'Replacing…' : 'Generate new link'}
              </button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      <ConfirmDialog
        open={forgetOpen}
        title="Forget this browser?"
        description="Ends this browser's session. Your projects stay safe in your workspace — you can reopen them anytime with your saved recovery link."
        confirmLabel="Forget browser"
        onConfirm={onForgetBrowser}
        onClose={() => setForgetOpen(false)}
        returnFocusRef={triggerRef}
      />

      <ConfirmDialog
        open={deleteOpen}
        title="Delete workspace permanently?"
        description="This immediately removes all projects, pasted messages, analyses, checklists, and recovery links in this workspace. This cannot be undone."
        confirmLabel="Delete workspace"
        destructive={true}
        requireTypeText="DELETE"
        onConfirm={onDeleteWorkspace}
        onClose={() => setDeleteOpen(false)}
        returnFocusRef={triggerRef}
      />
    </>
  );
}
