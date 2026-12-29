import { AlertTriangle, ArrowLeft, CheckCircle2, FileText, Loader2, ShieldCheck } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { ApiError, api, type GatedItem, type ProjectDetail, type PublicConfig } from './api/client';
import { AnalysisPanel } from './components/AnalysisPanel';
import { HighlightedSource } from './components/HighlightedSource';
import { RecoveryModal } from './components/RecoveryModal';
import { TurnstileWidget } from './components/TurnstileWidget';
import { SAMPLE_EMAILS, type SampleEmail } from './data/samples';

const MAX_CHARS = 10_000;

export default function App() {
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [csrfToken, setCsrfToken] = useState<string | null>(null);
  const [hasWorkspace, setHasWorkspace] = useState(false);
  const [pendingRecoveryUrl, setPendingRecoveryUrl] = useState<string | null>(null);

  const [title, setTitle] = useState('');
  const [messageText, setMessageText] = useState('');
  const [captchaToken, setCaptchaToken] = useState('');
  const [captchaReset, setCaptchaReset] = useState(0);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [project, setProject] = useState<ProjectDetail | null>(null);
  const [selectedItemId, setSelectedItemId] = useState<string | null>(null);

  const handleCaptchaToken = useCallback((tok: string) => setCaptchaToken(tok), []);

  useEffect(() => {
    void (async () => {
      try {
        const cfg = await api.getConfig();
        setConfig(cfg);
      } catch {
        setError('Could not load app configuration. Ensure the backend server is running.');
      }
      try {
        const ws = await api.getWorkspace();
        setCsrfToken(ws.csrf_token);
        setHasWorkspace(true);
      } catch {
        setHasWorkspace(false);
      }
    })();
  }, []);

  function loadSample(sample: SampleEmail) {
    setTitle(sample.projectTitle);
    setMessageText(sample.body);
    setError(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);

    const trimmedTitle = title.trim();
    const charCount = Array.from(messageText).length;
    if (!trimmedTitle) {
      setError('Add a short project title before analysing.');
      return;
    }
    if (!messageText.trim()) {
      setError('Paste a client email or chat message before analysing.');
      return;
    }
    if (charCount > MAX_CHARS) {
      setError(`Message is ${charCount.toLocaleString()} characters (limit is 10,000).`);
      return;
    }
    if (!captchaToken) {
      setError('Verification check is still completing. Please wait a second and retry.');
      return;
    }

    setSubmitting(true);
    try {
      let activeCsrf = csrfToken;
      if (!hasWorkspace || !activeCsrf) {
        const ws = await api.createWorkspace(captchaToken);
        activeCsrf = ws.csrf_token;
        setCsrfToken(ws.csrf_token);
        setHasWorkspace(true);
        setPendingRecoveryUrl(ws.recovery_url);
      }
      const created = await api.createProject(trimmedTitle, messageText, activeCsrf, captchaToken);
      setProject(created);
      setSelectedItemId(created.analysis.items[0]?.id ?? null);
      setCaptchaReset((n) => n + 1);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError('Network error while analysing. Check your connection and try again.');
      }
      setCaptchaReset((n) => n + 1);
    } finally {
      setSubmitting(false);
    }
  }

  function handleSelectItem(item: GatedItem) {
    setSelectedItemId(item.id);
  }

  const charCount = Array.from(messageText).length;

  return (
    <div className="min-h-screen bg-canvas text-ink">
      {/* Top bar */}
      <header className="border-b border-line bg-card/85 backdrop-blur-sm">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-4 px-5 py-4">
          <div className="flex items-baseline gap-3">
            <button
              type="button"
              onClick={() => {
                setProject(null);
                setSelectedItemId(null);
              }}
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
              No login required
            </span>
          </div>
        </div>
      </header>

      {/* Prototype / AI privacy notice */}
      <div className="border-b border-line bg-surface/75">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2 px-5 py-2 text-xs text-ink-secondary">
          <p className="m-0">
            <strong>Notice:</strong> Prototype mode ({config?.ai_mode ?? 'loading'} ·{' '}
            <span className="font-mono text-[11px]">{config?.model_id ?? '...'}</span>). Use
            synthetic text only. Workspaces auto-delete after 30 idle days. Protected by Cloudflare
            Turnstile.
          </p>
        </div>
      </div>

      <main className="mx-auto max-w-6xl px-5 py-8">
        {!project ? (
          <div className="grid gap-8 lg:grid-cols-[1.05fr_0.95fr]">
            {/* Left column: editorial intro & 3-step hint */}
            <section className="space-y-6">
              <div>
                <p className="font-mono text-[11px] font-medium uppercase tracking-[0.08em] text-terracotta-text">
                  Evidence-gated project intake
                </p>
                <h1 className="font-display mt-2 text-[clamp(2rem,4vw,2.85rem)] font-bold text-navy">
                  Vague requests invite costly guesswork.
                </h1>
                <p className="measure mt-3 text-[15px] leading-relaxed text-ink-secondary">
                  Paste an informal client email or chat. BriefReady checks every claim through a
                  deterministic evidence gate so only quoted, unambiguous items become{' '}
                  <strong className="font-medium text-emerald-text">Confirmed</strong>. Unanswered
                  items stay <strong className="font-medium text-ink">To be confirmed</strong>.
                </p>
              </div>

              <div className="rounded-2xl border border-line bg-card p-5 shadow-[var(--shadow-paper)]">
                <p className="font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-ink-muted">
                  How it works
                </p>
                <ol className="mt-3.5 space-y-3 text-sm text-ink-secondary">
                  <li className="flex items-start gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-indigo-soft font-mono text-xs font-medium text-indigo">
                      01
                    </span>
                    <span>
                      <strong className="font-medium text-ink">Paste client request</strong> — text
                      only, up to 10,000 characters. List attached filenames under{' '}
                      <code className="rounded bg-surface px-1 py-0.5 font-mono text-xs">
                        Attachments:
                      </code>
                    </span>
                  </li>
                  <li className="flex items-start gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-emerald-soft font-mono text-xs font-medium text-emerald-text">
                      02
                    </span>
                    <span>
                      <strong className="font-medium text-ink">Evidence gate checks</strong> — code,
                      not AI, decides what is Confirmed, Unclear (with reason), or Missing.
                    </span>
                  </li>
                  <li className="flex items-start gap-3">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ochre-soft font-mono text-xs font-medium text-ochre-text">
                      03
                    </span>
                    <span>
                      <strong className="font-medium text-ink">Inspect quoted proof</strong> — every
                      line links straight back to its exact phrase in the original message.
                    </span>
                  </li>
                </ol>
              </div>

              {/* Multi-template synthetic sample loader */}
              <div>
                <p className="mb-2 font-mono text-[11px] font-medium uppercase tracking-[0.06em] text-ink-muted">
                  Load sample email (synthetic)
                </p>
                <div className="flex flex-wrap gap-2">
                  {SAMPLE_EMAILS.map((sample) => (
                    <button
                      key={sample.id}
                      type="button"
                      onClick={() => loadSample(sample)}
                      className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-line-strong bg-card px-3 py-1.5 text-xs font-medium text-ink transition hover:border-indigo hover:bg-indigo-soft/45 hover:text-navy"
                    >
                      <FileText className="h-3.5 w-3.5 text-indigo" aria-hidden="true" />
                      {sample.label}
                    </button>
                  ))}
                </div>
              </div>
            </section>

            {/* Right column: Paste & analyse card */}
            <section className="rounded-2xl border border-line bg-card p-6 shadow-[var(--shadow-paper)]">
              <form onSubmit={handleSubmit} className="space-y-4">
                <div>
                  <label
                    htmlFor="project-title"
                    className="mb-1.5 block text-sm font-medium text-ink"
                  >
                    Project title
                  </label>
                  <input
                    id="project-title"
                    type="text"
                    value={title}
                    onChange={(e) => setTitle(e.target.value)}
                    maxLength={200}
                    placeholder="e.g., Bakery website refresh"
                    className="w-full rounded-lg border border-line-strong bg-canvas px-3.5 py-2.5 text-sm text-ink placeholder:text-ink-muted/70 focus:border-indigo"
                  />
                </div>

                <div>
                  <div className="mb-1.5 flex items-baseline justify-between">
                    <label htmlFor="client-text" className="text-sm font-medium text-ink">
                      Client email or chat message
                    </label>
                    <span
                      className={`font-mono text-[11px] tabular-nums ${
                        charCount > MAX_CHARS ? 'text-terracotta-text' : 'text-ink-muted'
                      }`}
                    >
                      {charCount.toLocaleString()} / 10,000
                    </span>
                  </div>
                  <textarea
                    id="client-text"
                    value={messageText}
                    onChange={(e) => setMessageText(e.target.value)}
                    rows={11}
                    placeholder="Paste the client's message here, or load a sample email..."
                    className="w-full resize-y rounded-lg border border-line-strong bg-canvas p-3.5 text-[14px] leading-relaxed text-ink placeholder:text-ink-muted/70 focus:border-indigo"
                  />
                </div>

                {error && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 rounded-lg border border-[#eabdbd] bg-terracotta-soft px-3.5 py-2.5 text-xs text-[#7f1d1d]"
                  >
                    <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
                    <span>{error}</span>
                  </div>
                )}

                {config && (
                  <TurnstileWidget
                    siteKey={config.turnstile_site_key}
                    onToken={handleCaptchaToken}
                    resetSignal={captchaReset}
                  />
                )}

                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex w-full cursor-pointer items-center justify-center gap-2 rounded-lg bg-navy px-4 py-2.5 text-sm font-medium text-canvas shadow-[var(--shadow-card)] transition hover:bg-indigo disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                      Analysing through evidence gate…
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                      Analyse request
                    </>
                  )}
                </button>
              </form>
            </section>
          </div>
        ) : (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
              <div>
                <button
                  type="button"
                  onClick={() => {
                    setProject(null);
                    setSelectedItemId(null);
                  }}
                  className="mb-1.5 inline-flex cursor-pointer items-center gap-1.5 text-xs font-medium text-indigo hover:underline"
                >
                  <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
                  Analyse another request
                </button>
                <h1 className="font-display text-3xl font-bold text-navy">{project.title}</h1>
              </div>
              <span className="rounded-full border border-line bg-surface px-3 py-1 font-mono text-[11px] tabular-nums text-ink-muted">
                Revision {project.revision} · Rule v{project.analysis.rule_version}
              </span>
            </div>

            <div className="grid gap-6 lg:grid-cols-[1.05fr_0.95fr] lg:items-start">
              <div className="lg:sticky lg:top-6">
                <HighlightedSource
                  analysis={project.analysis}
                  selectedItemId={selectedItemId}
                  onSelectItem={handleSelectItem}
                />
              </div>
              <AnalysisPanel
                analysis={project.analysis}
                selectedItemId={selectedItemId}
                onSelectItem={handleSelectItem}
              />
            </div>
          </div>
        )}
      </main>

      <RecoveryModal
        recoveryUrl={pendingRecoveryUrl}
        onConfirmSaved={() => setPendingRecoveryUrl(null)}
      />
    </div>
  );
}
