import { FormEvent, useEffect, useState } from 'react';
import { api } from './api';
import Icon from './icons';
import type { ApiKeyItem } from './types';
import { copyText } from './util';

function fmt(ts: string | null): string {
  if (!ts) return '从未使用';
  const d = new Date(ts);
  if (Number.isNaN(d.getTime())) return ts;
  return d.toLocaleString('zh-CN', { hour12: false });
}

export default function KeysPage() {
  const [items, setItems] = useState<ApiKeyItem[]>([]);
  const [name, setName] = useState('');
  const [created, setCreated] = useState<{ key: string; name: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function load() {
    try {
      setItems(await api.listKeys());
    } catch (e) {
      setError(e instanceof Error ? e.message : '加载失败');
    }
  }

  useEffect(() => { load(); }, []);

  async function create(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError('');
    setCopied(false);
    try {
      const r = await api.createKey(name);
      setCreated({ key: r.key, name: r.name });
      setName('');
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : '生成失败');
    } finally {
      setBusy(false);
    }
  }

  async function remove(item: ApiKeyItem) {
    if (!window.confirm(`删除「${item.name}」后，用这个 Key 的上报会立即失败，确定删除？`)) return;
    setError('');
    try {
      await api.deleteKey(item.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : '删除失败');
    }
  }

  async function copyKey() {
    if (!created) return;
    if (await copyText(created.key)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  }

  return (
    <div className="page keys-page">
      <section className="card pad">
        <h2 className="sec-title">上报 Key</h2>
        <p className="hint" style={{ marginBottom: 14 }}>
          客户端上报时在请求头带 <code>X-Api-Key: 生成的 Key</code> 即可，<b>不用登录、不用密码</b>。
          一个 Key 可给多台设备共用；泄露了随时删掉重新生成。明文只在生成时显示一次。
        </p>

        <form className="keys-create" onSubmit={create}>
          <label className="field grow">
            <span className="lb">备注名称（可选）</span>
            <input
              placeholder="例如：柴米助手-备用机"
              maxLength={64}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <button className="btn primary keys-create-btn" type="submit" disabled={busy}>
            <Icon name="key" size={17} />{busy ? '生成中…' : '生成新 Key'}
          </button>
        </form>

        {created && (
          <div className="key-new">
            <div className="key-new-head">
              <span className="key-new-ico"><Icon name="alert" size={17} /></span>
              <b>新 Key 已生成（{created.name}）</b>
              <span className="key-warn">只显示这一次，请立即复制保存</span>
            </div>
            <code className="key-plain">{created.key}</code>
            <div className="key-new-actions">
              <button type="button" className="btn small primary" onClick={copyKey}>
                <Icon name={copied ? 'check' : 'copy'} size={15} />{copied ? '已复制' : '复制 Key'}
              </button>
              <button type="button" className="btn small ghost" onClick={() => setCreated(null)}>我已保存</button>
            </div>
          </div>
        )}

        {error && <div className="form-error" style={{ marginTop: 12 }}><Icon name="alert" size={16} /><span>{error}</span></div>}
      </section>

      <section className="card pad">
        <h3 className="sec-title">已生成的 Key（{items.length}）</h3>
        {items.length === 0 ? (
          <div className="empty small">还没有 Key，点上面「生成新 Key」创建一个。</div>
        ) : (
          <div className="key-list">
            <div className="key-row key-head" aria-hidden="true">
              <span>名称</span><span>Key</span><span>创建时间</span><span>最后使用</span><span />
            </div>
            {items.map((it) => (
              <div className="key-row" key={it.id}>
                <div className="k-name">{it.name}</div>
                <div className="k-prefix"><code>{it.key_prefix}…</code></div>
                <div className="k-created">{fmt(it.created_at)}</div>
                <div className="k-used">{fmt(it.last_used_at)}</div>
                <div className="k-act">
                  <button className="btn small danger" onClick={() => remove(it)}>
                    <Icon name="trash" size={14} />删除
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
