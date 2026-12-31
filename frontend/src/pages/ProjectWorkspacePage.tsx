import * as Tabs from '@radix-ui/react-tabs';
import {
  AlertTriangle,
  ArrowLeft,
  CheckSquare,
  FileCheck2,
  History,
  HelpCircle,
  Loader2,
  ScrollText,
  Trash2,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, type ChecklistItem, type GatedItem, type ProjectDetail, type PublicConfig, type Question } from '../api/client';
import { BriefEditorPanel } from '../components/BriefEditorPanel';
import { ChecklistPanel } from '../components/ChecklistPanel';
import { ConfirmDialog } from '../components/ConfirmDialog';
import { HighlightedSource } from '../components/HighlightedSource';
import { HistoryPanel } from '../components/HistoryPanel';
import { QuestionsPanel } from '../components/QuestionsPanel';
import { ScopePanel } from '../components/ScopePanel';
import { TurnstileWidget } from '../components/TurnstileWidget';

interface ProjectWorkspacePageProps {
  projectId?: string;
  bundledSample?: ProjectDetail;
  config?: PublicConfig | null;
  csrfToken: string | null;
  onBack: () => void;
  onDeleted?: () => void;
}

export function ProjectWorkspacePage({
  projectId,
  bundledSample,
  config,
  csrfToken,
  onBack,
  onDeleted,
}: ProjectWorkspacePageProps) {
  const readOnly = Boolean(bundledSample);
  const [project, setProject] = useState<ProjectDetail | null>(bundledSample ?? null);
  const [loading, setLoading] = useState(!bundledSample);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(
    bundledSample?.analysis.items[0]?.id ?? null,
  );
  const [activeTab, setActiveTab] = useState('brief');
  const [prefillManual, setPrefillManual] = useState<string | null>(null);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [captchaToken, setCaptchaToken] = useState('');
  const [captchaReset, setCaptchaReset] = useState(0);

  const handleCaptcha = useCallback((tok: string) => setCaptchaToken(tok), []);

  const loadProject = useCallback(
    async (silent = false) => {
      if (bundledSample || !projectId) return;
      if (!silent) setLoading(true);
      setError(null);
      try {
        const detail = await api.getProject(projectId);
        setProject(detail);
        setSelectedItemId((prev) => prev ?? detail.analysis.items[0]?.id ?? null);
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof ApiError ? err.message : 'Could not load project. Please retry.',
          );
        } else {
          setActionError(
            err instanceof ApiError ? err.message : 'Could not refresh project. Please retry.',
          );
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [bundledSample, projectId],
  );

  useEffect(() => {
    void loadProject();
  }, [loadProject]);

  async function handleItemAction(
    itemId: string,
    body: { action: 'REWORD' | 'REJECT' | 'RESTORE' | 'MOVE'; text?: string; slot?: string },
  ) {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      const updated = await api.patchItem(itemId, csrfToken, {
        ...body,
        revision: project.revision,
      });
      setProject(updated);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setActionError('This project was edited elsewhere. Reloaded latest version.');
        await loadProject();
      } else {
        setActionError(err instanceof ApiError ? err.message : 'Could not update item.');
      }
    }
  }

  async function handleAddManualItem(slot: string, text: string) {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      const updated = await api.addManualItem(project.id, csrfToken, {
        slot,
        text,
        revision: project.revision,
      });
      setProject(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not add item.');
    }
  }

  async function handleToggleClauseExcluded(clauseNo: number, excluded: boolean) {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      const updated = await api.excludeClause(project.id, clauseNo, csrfToken, {
        excluded,
        revision: project.revision,
      });
      setProject(updated);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not update clause.');
    }
  }

  async function handleAddChecklist(label: string) {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      const created = await api.createChecklistItem(project.id, csrfToken, label);
      setProject((prev) =>
        prev ? { ...prev, checklist_items: [...prev.checklist_items, created] } : prev,
      );
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not add checklist item.');
    }
  }

  async function handleUpdateChecklist(
    item: ChecklistItem,
    patch: { ticked?: boolean; label?: string; removed?: boolean },
  ) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      const updated = await api.patchChecklistItem(item.id, csrfToken, {
        ...patch,
        revision: item.revision,
      });
      setProject((prev) =>
        prev
          ? {
              ...prev,
              checklist_items: prev.checklist_items.map((c) =>
                c.id === updated.id ? updated : c,
              ),
            }
          : prev,
      );
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setActionError('Checklist item was changed elsewhere. Reloaded latest version.');
        await loadProject();
      } else {
        setActionError(err instanceof ApiError ? err.message : 'Could not update checklist item.');
      }
    }
  }

  async function handleDraftQuestions() {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.draftQuestions(project.id, csrfToken, captchaToken || 'test-pass', project.revision);
      setCaptchaReset((n) => n + 1);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not draft questions.');
      setCaptchaReset((n) => n + 1);
    }
  }

  async function handleCreateQuestion(
    slot: string,
    text: string,
    options: Array<{ label: string }>,
  ) {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.createQuestion(project.id, csrfToken, { slot, text, options });
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not add question.');
    }
  }

  async function handleUpdateQuestion(
    q: Question,
    patch: {
      text?: string;
      options?: Array<{ id?: string; label: string; visual_key?: string | null }>;
      approved?: boolean;
    },
  ) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.patchQuestion(q.id, csrfToken, { ...patch, revision: q.revision });
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not update question.');
    }
  }

  async function handleDeleteQuestion(q: Question) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.deleteQuestion(q.id, csrfToken);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not remove question.');
    }
  }

  async function handleCreateLink() {
    if (!project || !csrfToken || readOnly) {
      throw new Error('Cannot create link.');
    }
    const res = await api.createAnswerLink(project.id, csrfToken);
    await loadProject(true);
    return res;
  }

  async function handleExtendLink(linkId: string, expiresAtIso: string) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.extendLink(linkId, csrfToken, expiresAtIso);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not extend link.');
    }
  }

  async function handleRevokeLink(linkId: string) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.revokeLink(linkId, csrfToken);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not revoke link.');
    }
  }

  async function handlePasteReply(replyText: string, kind: 'REPLY' | 'FOLLOWUP' = 'REPLY') {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      const updated = await api.postReplyMessage(
        project.id,
        csrfToken,
        captchaToken || 'test-pass',
        replyText,
        project.revision,
        kind,
      );
      setProject(updated);
      setCaptchaReset((n) => n + 1);
      setActiveTab(kind === 'FOLLOWUP' || updated.scope_versions.length > 0 ? 'history' : 'brief');
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not analyse message.');
      setCaptchaReset((n) => n + 1);
    }
  }

  async function handleDecideChange(
    changeId: string,
    body: {
      decision: 'ACCEPTED' | 'REJECTED';
      outcome?: 'REPEAT' | 'CHANGED' | 'REMOVES' | 'NEW' | 'REVIEW';
      locked_item_id?: string | null;
      revision: number;
    },
  ) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.patchChange(changeId, csrfToken, body);
      await loadProject(true);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setActionError('This change was updated elsewhere. Reloaded latest state.');
        await loadProject(true);
      } else {
        setActionError(err instanceof ApiError ? err.message : 'Could not update change.');
      }
    }
  }

  async function handleLockScope() {
    if (!project || !csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.lockScopeVersion(project.id, csrfToken, project.revision);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not lock scope version.');
    }
  }

  async function handleCreateApprovalLink(versionId: string) {
    if (!csrfToken || readOnly) throw new Error('Cannot create approval link.');
    const res = await api.createApprovalLink(versionId, csrfToken);
    await loadProject(true);
    return res;
  }

  async function handleRecordPastedApproval(
    versionId: string,
    replyText: string,
    decision: 'APPROVED' | 'CHANGES_REQUESTED',
  ) {
    if (!csrfToken || readOnly) return;
    setActionError(null);
    try {
      await api.recordPastedApproval(versionId, csrfToken, replyText, decision);
      await loadProject(true);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : 'Could not record decision.');
    }
  }

  async function handleDeleteProject() {
    if (!project || !csrfToken || readOnly) return;
    await api.deleteProject(project.id, csrfToken);
    onDeleted?.();
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center py-20 text-sm text-ink-secondary">
        <Loader2 className="mr-2 h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
        Loading project workspace…
      </div>
    );
  }

  if (error || !project) {
    return (
      <div className="mx-auto max-w-md py-16 text-center">
        <div
          role="alert"
          className="mb-4 flex items-start gap-2 rounded-xl border border-[#eabdbd] bg-terracotta-soft p-4 text-left text-sm text-[#7f1d1d]"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{error ?? 'Project not found.'}</span>
        </div>
        <button
          type="button"
          onClick={onBack}
          className="cursor-pointer rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas hover:bg-indigo"
        >
          Back to dashboard
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {readOnly && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#c5c2eb] bg-indigo-soft/70 px-4 py-2.5 text-xs text-navy">
          <p className="m-0">
            <strong>Sample project (read-only)</strong> — bundled synthetic example requiring no
            workspace, AI, or CAPTCHA.
          </p>
        </div>
      )}

      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
        <div>
          <button
            type="button"
            onClick={onBack}
            className="mb-1.5 inline-flex min-h-[28px] cursor-pointer items-center gap-1.5 py-1 text-xs font-medium text-indigo hover:underline"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            {readOnly ? 'Back to BriefReady' : 'Back to dashboard'}
          </button>
          <h1 className="font-display text-3xl font-bold text-navy">{project.title}</h1>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <span className="rounded-full border border-line bg-surface px-3 py-1 font-mono text-[11px] tabular-nums text-ink-muted">
            Rev {project.revision} · Rule v{project.analysis.rule_version}
          </span>
          {!readOnly && (
            <button
              type="button"
              onClick={() => setDeleteOpen(true)}
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 py-1 text-xs font-medium text-terracotta-text hover:bg-terracotta-soft"
            >
              <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
              Delete project
            </button>
          )}
        </div>
      </div>

      {actionError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-[#eabdbd] bg-terracotta-soft px-3.5 py-2.5 text-xs text-[#7f1d1d]"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span>{actionError}</span>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[1.02fr_0.98fr] lg:items-start">
        <div className="lg:sticky lg:top-6">
          <HighlightedSource
            analysis={project.analysis}
            selectedItemId={selectedItemId}
            onSelectItem={(item: GatedItem) => setSelectedItemId(item.id)}
            readOnly={readOnly}
            onToggleClauseExcluded={handleToggleClauseExcluded}
            onAddFromClause={(txt) => {
              setActiveTab('brief');
              setPrefillManual(txt);
            }}
          />
        </div>

        <Tabs.Root value={activeTab} onValueChange={setActiveTab} className="space-y-4">
          <Tabs.List className="flex flex-wrap gap-1 rounded-xl border border-line bg-surface p-1">
            <Tabs.Trigger
              value="brief"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-ink-secondary transition data-[state=active]:bg-card data-[state=active]:text-navy data-[state=active]:shadow-[var(--shadow-card)]"
            >
              <ScrollText className="h-3.5 w-3.5" aria-hidden="true" />
              Brief
            </Tabs.Trigger>
            <Tabs.Trigger
              value="checklist"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-ink-secondary transition data-[state=active]:bg-card data-[state=active]:text-navy data-[state=active]:shadow-[var(--shadow-card)]"
            >
              <CheckSquare className="h-3.5 w-3.5" aria-hidden="true" />
              Checklist
            </Tabs.Trigger>
            <Tabs.Trigger
              value="questions"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-ink-secondary transition data-[state=active]:bg-card data-[state=active]:text-navy data-[state=active]:shadow-[var(--shadow-card)]"
            >
              <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
              Questions
            </Tabs.Trigger>
            <Tabs.Trigger
              value="scope"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-ink-secondary transition data-[state=active]:bg-card data-[state=active]:text-navy data-[state=active]:shadow-[var(--shadow-card)]"
            >
              <FileCheck2 className="h-3.5 w-3.5" aria-hidden="true" />
              Scope
            </Tabs.Trigger>
            <Tabs.Trigger
              value="history"
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-ink-secondary transition data-[state=active]:bg-card data-[state=active]:text-navy data-[state=active]:shadow-[var(--shadow-card)]"
            >
              <History className="h-3.5 w-3.5" aria-hidden="true" />
              History
            </Tabs.Trigger>
          </Tabs.List>

          <Tabs.Content value="brief" className="outline-none">
            <BriefEditorPanel
              project={project}
              selectedItemId={selectedItemId}
              onSelectItem={(item) => setSelectedItemId(item.id)}
              readOnly={readOnly}
              onItemAction={handleItemAction}
              onAddManualItem={handleAddManualItem}
              prefillManualText={prefillManual}
              onClearPrefill={() => setPrefillManual(null)}
            />
          </Tabs.Content>

          <Tabs.Content value="checklist" className="outline-none">
            <ChecklistPanel
              title={project.title}
              items={project.checklist_items}
              readOnly={readOnly}
              onAdd={handleAddChecklist}
              onUpdate={handleUpdateChecklist}
            />
          </Tabs.Content>

          <Tabs.Content value="questions" className="outline-none">
            {config && !readOnly && (
              <TurnstileWidget
                enabled={config.turnstile_enabled}
                siteKey={config.turnstile_site_key}
                onToken={handleCaptcha}
                resetSignal={captchaReset}
              />
            )}
            <QuestionsPanel
              projectTitle={project.title}
              questions={project.questions}
              links={project.links}
              readOnly={readOnly}
              onDraft={handleDraftQuestions}
              onCreateQuestion={handleCreateQuestion}
              onUpdateQuestion={handleUpdateQuestion}
              onDeleteQuestion={handleDeleteQuestion}
              onCreateLink={handleCreateLink}
              onExtendLink={handleExtendLink}
              onRevokeLink={handleRevokeLink}
              onPasteReply={handlePasteReply}
            />
          </Tabs.Content>

          <Tabs.Content value="scope" className="outline-none">
            <ScopePanel
              project={project}
              readOnly={readOnly}
              onLockScope={handleLockScope}
              onCreateApprovalLink={handleCreateApprovalLink}
              onRecordPastedApproval={handleRecordPastedApproval}
            />
          </Tabs.Content>

          <Tabs.Content value="history" className="outline-none">
            {config && !readOnly && (
              <TurnstileWidget
                enabled={config.turnstile_enabled}
                siteKey={config.turnstile_site_key}
                onToken={handleCaptcha}
                resetSignal={captchaReset}
              />
            )}
            <HistoryPanel
              project={project}
              readOnly={readOnly}
              onPasteFollowup={(kind, txt) => handlePasteReply(txt, kind)}
              onDecideChange={handleDecideChange}
            />
          </Tabs.Content>
        </Tabs.Root>
      </div>

      {!readOnly && (
        <ConfirmDialog
          open={deleteOpen}
          title="Delete this project?"
          description={`Permanently remove "${project.title}" and all its messages, analyses, and checklist items. This cannot be undone.`}
          confirmLabel="Delete project"
          destructive={true}
          onConfirm={handleDeleteProject}
          onClose={() => setDeleteOpen(false)}
        />
      )}
    </div>
  );
}
