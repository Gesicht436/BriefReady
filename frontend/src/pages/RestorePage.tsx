import { AlertTriangle, KeyRound, Loader2 } from 'lucide-react';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, api, type PublicConfig } from '../api/client';
import { TurnstileWidget } from '../components/TurnstileWidget';

interface RestorePageProps {
  config: PublicConfig | null;
  onRestored: (csrf: string) => void;
  onGoHome: () => void;
}

export function RestorePage({ config, onRestored, onGoHome }: RestorePageProps) {
  const [recoveryKey] = useState<string | null>(() => {
    const rawHash = window.location.hash;
    return rawHash.startsWith('#') && rawHash.length > 1 ? rawHash.slice(1).trim() : null;
  });
  const [captchaToken, setCaptchaToken] = useState('');
  const [status, setStatus] = useState<'reading' | 'restoring' | 'error'>(
    recoveryKey ? 'reading' : 'error',
  );
  const [error, setError] = useState<string | null>(
    recoveryKey
      ? null
      : 'No recovery key was found in this link. Open your full saved recovery URL.',
  );
  const attemptedRef = useRef(false);

  const handleCaptchaToken = useCallback((tok: string) => setCaptchaToken(tok), []);

  // Immediately strip fragment from address bar after capturing it in state (spec §3A)
  useEffect(() => {
    if (window.location.hash) {
      window.history.replaceState(null, '', '/r');
    }
  }, []);

  useEffect(() => {
    if (!recoveryKey || !captchaToken || attemptedRef.current) return;
    attemptedRef.current = true;
    setStatus('restoring');
    void (async () => {
      try {
        const res = await api.restoreWorkspace(recoveryKey, captchaToken);
        onRestored(res.csrf_token);
      } catch (err) {
        setStatus('error');
        setError(
          err instanceof ApiError
            ? err.message
            : 'Could not restore workspace. Check your connection and try again.',
        );
      }
    })();
  }, [recoveryKey, captchaToken, onRestored]);

  return (
    <div className="mx-auto max-w-md py-16">
      <div className="rounded-2xl border border-line bg-card p-7 text-center shadow-[var(--shadow-paper)]">
        {config && (
          <TurnstileWidget
            enabled={config.turnstile_enabled}
            siteKey={config.turnstile_site_key}
            onToken={handleCaptchaToken}
            resetSignal={0}
          />
        )}

        <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full bg-indigo-soft text-indigo">
          <KeyRound className="h-5 w-5" aria-hidden="true" />
        </div>

        <h1 className="font-display text-2xl font-bold text-navy">Restoring workspace</h1>

        {status !== 'error' ? (
          <div className="mt-4 flex items-center justify-center gap-2 text-sm text-ink-secondary">
            <Loader2 className="h-4 w-4 animate-spin text-indigo" aria-hidden="true" />
            <span>Verifying your recovery link and starting a new browser session…</span>
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            <div
              role="alert"
              className="flex items-start gap-2 rounded-lg border border-[#eabdbd] bg-terracotta-soft px-3.5 py-2.5 text-left text-xs text-[#7f1d1d]"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={onGoHome}
              className="cursor-pointer rounded-lg bg-navy px-4 py-2 text-sm font-medium text-canvas hover:bg-indigo"
            >
              Return to BriefReady
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
