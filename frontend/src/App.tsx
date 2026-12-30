import { useEffect, useState } from 'react';
import { api, tokenStore, UNAUTHORIZED_EVENT } from './api';
import LoginPage from './LoginPage';
import Shell from './Shell';

type Phase = 'loading' | 'login' | 'ready';

export default function App() {
  const [phase, setPhase] = useState<Phase>('loading');
  const [authEnabled, setAuthEnabled] = useState(false);

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const cfg = await api.authConfig();
        if (!alive) return;
        setAuthEnabled(cfg.password_login);
        if (!cfg.password_login) {
          setPhase('ready');
          return;
        }
        if (tokenStore.get()) {
          try {
            await api.me();
            if (alive) setPhase('ready');
            return;
          } catch {
            tokenStore.clear();
          }
        }
        if (alive) setPhase('login');
      } catch {
        // 后端连不上时也停在登录页，登录时会给出明确错误
        if (alive) setPhase('login');
      }
    })();
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    const onUnauthorized = () => setPhase('login');
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
  }, []);

  if (phase === 'loading') return <div className="boot">加载中…</div>;
  if (phase === 'login') return <LoginPage onSuccess={() => setPhase('ready')} />;
  return (
    <Shell
      authEnabled={authEnabled}
      onLogout={() => {
        tokenStore.clear();
        setPhase('login');
      }}
    />
  );
}
