import { ShieldCheck } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, type PublicConfig } from './api/client';
import { RecoveryModal } from './components/RecoveryModal';
import { WorkspaceMenu } from './components/WorkspaceMenu';
import { BUNDLED_SAMPLE_PROJECT } from './data/sampleProject';
import { ClientLinkRouter } from './pages/ClientLinkRouter';
import { DashboardPage } from './pages/DashboardPage';
import { NewProjectPage } from './pages/NewProjectPage';
import { ProjectWorkspacePage } from './pages/ProjectWorkspacePage';
import { RestorePage } from './pages/RestorePage';
import { useRouter } from './router';

export default function App() {
  const { route, navigate } = useRouter();
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [csrfToken, setCsrfToken] = useState<string | null>(null);
  const [hasWorkspace, setHasWorkspace] = useState(false);
  const [workspaceReady, setWorkspaceReady] = useState(false);
  const [pendingRecoveryUrl, setPendingRecoveryUrl] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const cfg = await api.getConfig();
        setConfig(cfg);
      } catch {
        // Handled per-view if backend unreachable
      }
      try {
        const ws = await api.getWorkspace();
        setCsrfToken(ws.csrf_token);
        setHasWorkspace(true);
      } catch {
        setHasWorkspace(false);
      } finally {
        setWorkspaceReady(true);
      }
    })();
  }, []);

  async function handleRotateKey(endOtherSessions: boolean) {
    if (!csrfToken) return;
    const res = await api.rotateRecoveryLink(csrfToken, endOtherSessions);
    setPendingRecoveryUrl(res.recovery_url);
  }

  async function handleForgetBrowser() {
    if (!csrfToken) return;
    await api.forgetBrowser(csrfToken);
    setCsrfToken(null);
    setHasWorkspace(false);
    navigate('/', { replace: true });
  }

  async function handleDeleteWorkspace() {
    if (!csrfToken) return;
    await api.deleteWorkspace(csrfToken);
    setCsrfToken(null);
    setHasWorkspace(false);
    navigate('/', { replace: true });
  }

  const onboardingNewView = (
    <NewProjectPage
      config={config}
      hasWorkspace={hasWorkspace}
      csrfToken={csrfToken}
      showBackToDashboard={false}
      onViewSample={() => navigate('/sample')}
      onWorkspaceCreated={(csrf, recoveryUrl) => {
        setCsrfToken(csrf);
        setHasWorkspace(true);
        setPendingRecoveryUrl(recoveryUrl);
      }}
      onProjectCreated={(created) => navigate(`/p/${created.id}`)}
    />
  );

  if (route.name === 'client') {
    return <ClientLinkRouter />;
  }

  return (
    <div className="min-h-screen bg-canvas text-ink">
      {/* Top bar */}
      <header className="border-b border-line bg-card/85 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4">
          <div className="flex items-baseline gap-3">
            <button
              type="button"
              onClick={() => navigate('/')}
              className="cursor-pointer font-display text-2xl font-bold tracking-tight text-navy"
            >
              BriefReady
            </button>
            <span className="hidden text-xs font-medium text-terracotta-text sm:inline">
              Don’t just ask. Let the client choose.
            </span>
          </div>

          <div className="flex items-center gap-2.5 text-xs text-ink-secondary">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 py-1 font-mono text-[11px] text-ink-muted">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-text" aria-hidden="true" />
              <span className="hidden xs:inline sm:inline">No login required</span>
            </span>
            {hasWorkspace && csrfToken && (
              <WorkspaceMenu
                onRotateKey={handleRotateKey}
                onForgetBrowser={handleForgetBrowser}
                onDeleteWorkspace={handleDeleteWorkspace}
              />
            )}
          </div>
        </div>
      </header>

      {/* Prototype / AI privacy notice */}
      <div
        role="region"
        aria-label="Prototype notice"
        className="border-b border-line bg-surface/75"
      >
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-5 py-2 text-xs text-ink-secondary">
          <p className="m-0">
            <strong>Notice:</strong> Prototype mode ({config?.ai_mode ?? 'loading'} ·{' '}
            <span className="font-mono text-[11px]">{config?.model_id ?? '...'}</span>). Use
            synthetic text only. Workspaces auto-delete after 30 idle days.
            {config?.turnstile_enabled === false
              ? ' Rate-limited (Turnstile pending domain).'
              : ' Protected by Cloudflare Turnstile.'}
          </p>
        </div>
      </div>

      <main className="mx-auto max-w-6xl px-5 py-8">
        {route.name === 'sample' && (
          <ProjectWorkspacePage
            bundledSample={BUNDLED_SAMPLE_PROJECT}
            csrfToken={null}
            onBack={() => navigate('/')}
          />
        )}

        {route.name === 'restore' && (
          <RestorePage
            config={config}
            onRestored={(csrf) => {
              setCsrfToken(csrf);
              setHasWorkspace(true);
              navigate('/', { replace: true });
            }}
            onGoHome={() => navigate('/', { replace: true })}
          />
        )}

        {route.name === 'new' && (
          <NewProjectPage
            config={config}
            hasWorkspace={hasWorkspace}
            csrfToken={csrfToken}
            showBackToDashboard={hasWorkspace}
            onBack={() => navigate('/')}
            onViewSample={() => navigate('/sample')}
            onWorkspaceCreated={(csrf, recoveryUrl) => {
              setCsrfToken(csrf);
              setHasWorkspace(true);
              setPendingRecoveryUrl(recoveryUrl);
            }}
            onProjectCreated={(created) => navigate(`/p/${created.id}`)}
          />
        )}

        {route.name === 'project' && (
          <ProjectWorkspacePage
            projectId={route.id}
            config={config}
            csrfToken={csrfToken}
            onBack={() => navigate('/')}
            onDeleted={() => navigate('/', { replace: true })}
          />
        )}

        {route.name === 'dashboard' && workspaceReady && (
          <DashboardPage
            hasWorkspace={hasWorkspace}
            onNavigate={navigate}
            emptyStateNode={onboardingNewView}
          />
        )}
      </main>

      <RecoveryModal
        recoveryUrl={pendingRecoveryUrl}
        onConfirmSaved={() => setPendingRecoveryUrl(null)}
      />
    </div>
  );
}
