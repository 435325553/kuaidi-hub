import { FormEvent, useState } from 'react';
import { api, tokenStore } from './api';
import Icon from './icons';

export default function LoginPage({ onSuccess }: { onSuccess: () => void }) {
  const [password, setPassword] = useState('');
  const [show, setShow] = useState(false);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!password || loading) return;
    setError('');
    setLoading(true);
    try {
      const res = await api.loginPassword(password);
      tokenStore.set(res.access_token);
      onSuccess();
    } catch (err) {
      setError(err instanceof Error ? err.message : '登录失败');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={submit}>
        <div className="login-head">
          <span className="login-mark"><Icon name="box" size={26} /></span>
          <div>
            <div className="login-brand">快递管家</div>
            <div className="login-tip">输入访问密码即可进入，无需邮箱</div>
          </div>
        </div>

        <div className="field">
          <label className="lb" htmlFor="login-pwd">访问密码</label>
          <div className="pwd-wrap">
            <input
              id="login-pwd"
              className="pwd-input"
              type={show ? 'text' : 'password'}
              autoFocus
              autoComplete="current-password"
              placeholder="请输入访问密码"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <button
              type="button" className="pwd-eye" aria-label={show ? '隐藏密码' : '显示密码'}
              onClick={() => setShow((v) => !v)}
            >
              <Icon name={show ? 'eye-off' : 'eye'} size={18} />
            </button>
          </div>
        </div>

        {error && <div className="form-error"><Icon name="alert" size={16} /><span>{error}</span></div>}

        <button className="btn primary block" type="submit" disabled={loading || !password}>
          {loading ? '登录中…' : '登录'}
        </button>
      </form>
    </div>
  );
}
