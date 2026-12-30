import { FormEvent, useState } from 'react';
import { api } from './api';
import Icon from './icons';

export default function ChangePasswordModal({ onClose }: { onClose: () => void }) {
  const [oldPwd, setOldPwd] = useState('');
  const [newPwd, setNewPwd] = useState('');
  const [confirmPwd, setConfirmPwd] = useState('');
  const [error, setError] = useState('');
  const [done, setDone] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError('');
    if (newPwd.length < 6) {
      setError('新密码至少 6 位');
      return;
    }
    if (newPwd !== confirmPwd) {
      setError('两次输入的新密码不一致');
      return;
    }
    setBusy(true);
    try {
      const res = await api.changePassword(oldPwd, newPwd);
      setDone(res.message || '访问密码已修改');
      setOldPwd('');
      setNewPwd('');
      setConfirmPwd('');
    } catch (err) {
      setError(err instanceof Error ? err.message : '修改失败');
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal" role="dialog" aria-label="修改访问密码" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>修改访问密码</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="关闭"><Icon name="close" size={19} /></button>
        </div>
        {done ? (
          <>
            <div className="form-ok" style={{ marginTop: 10 }}>
              <Icon name="check" size={17} />
              <span>{done}，下次登录请使用新密码（当前登录态保持有效）。</span>
            </div>
            <div className="modal-actions">
              <button className="btn primary" onClick={onClose}>知道了</button>
            </div>
          </>
        ) : (
          <form className="modal-form" onSubmit={submit}>
            <label className="field">
              <span className="lb">当前密码</span>
              <input type="password" autoFocus autoComplete="current-password" value={oldPwd} onChange={(e) => setOldPwd(e.target.value)} />
            </label>
            <label className="field">
              <span className="lb">新密码（至少 6 位）</span>
              <input type="password" autoComplete="new-password" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} />
            </label>
            <label className="field">
              <span className="lb">确认新密码</span>
              <input type="password" autoComplete="new-password" value={confirmPwd} onChange={(e) => setConfirmPwd(e.target.value)} />
            </label>
            {error && <div className="form-error"><Icon name="alert" size={16} /><span>{error}</span></div>}
            <div className="modal-actions">
              <button type="button" className="btn ghost" onClick={onClose}>取消</button>
              <button type="submit" className="btn primary" disabled={busy || !oldPwd || !newPwd || !confirmPwd}>
                {busy ? '保存中…' : '保存新密码'}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}
