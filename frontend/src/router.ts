import { useCallback, useEffect, useState } from 'react';

export type Route =
  | { name: 'dashboard' }
  | { name: 'new' }
  | { name: 'project'; id: string }
  | { name: 'restore' }
  | { name: 'sample' }
  | { name: 'client' };

export function parseRoute(pathname: string): Route {
  const clean = pathname.replace(/\/+$/, '') || '/';
  if (clean === '/') return { name: 'dashboard' };
  if (clean === '/new') return { name: 'new' };
  if (clean === '/r') return { name: 'restore' };
  if (clean === '/c') return { name: 'client' };
  if (clean === '/sample') return { name: 'sample' };
  const projMatch = clean.match(/^\/p\/([0-9a-fA-F-]+)$/);
  if (projMatch && projMatch[1]) return { name: 'project', id: projMatch[1] };
  return { name: 'dashboard' };
}

export function useRouter() {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));

  useEffect(() => {
    const onPop = () => setRoute(parseRoute(window.location.pathname));
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  const navigate = useCallback((to: string, opts?: { replace?: boolean }) => {
    if (opts?.replace) {
      window.history.replaceState(null, '', to);
    } else {
      window.history.pushState(null, '', to);
    }
    setRoute(parseRoute(window.location.pathname));
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  return { route, navigate };
}
