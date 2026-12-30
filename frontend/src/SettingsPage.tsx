import { FormEvent, useEffect, useState } from 'react';
import { api } from './api';
import Icon from './icons';
import type { TrackingSettings, TrackTestResult } from './types';

const PROVIDER_TEXT: Record<TrackingSettings['provider'], string> = {
  wxapp: 'YYB 微信通道（快递100 小程序，3 个微信账号轮流查）',
  user: '快递100 个人版 Key（100 次/天）',
  open: '快递100 开放平台 Key',
  free: '免 Key 公开额度（每日次数很少，建议填个人版 Key）',
};

export default function SettingsPage() {
  const [cfg, setCfg] = useState<TrackingSettings | null>(null);
  const [userKey, setUserKey] = useState('');
  const [openKey, setOpenKey] = useState('');
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  const [testWb, setTestWb] = useState('');
  const [testTail, setTestTail] = useState('');
  const [testing, setTesting] = useState(false);
  const [testRes, setTestRes] = useState<TrackTestResult | null>(null);

  async function load() {
    try {
      setCfg(await api.getTrackingSettings());
    } catch (e) {
      setErr(e instanceof Error ? e.message : '加载失败');
    }
  }
  useEffect(() => { load(); }, []);

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(''); setMsg('');
    try {
      const payload: { user_key?: string; open_key?: string } = {};
      if (userKey.trim()) payload.user_key = userKey.trim();
      if (openKey.trim()) payload.open_key = openKey.trim();
      if (!payload.user_key && !payload.open_key) {
        setErr('请先填写要保存的 Key');
        return;
      }
      const next = await api.saveTrackingSettings(payload);
      setCfg(next);
      setUserKey(''); setOpenKey('');
      setMsg('已保存，立即生效');
    } catch (e) {
      setErr(e instanceof Error ? e.message : '保存失败');
    } finally {
      setBusy(false);
    }
  }

  async function clearKey(field: 'user' | 'open') {
    if (!window.confirm('清除后该 Key 不再使用，确定清除？')) return;
    setBusy(true); setErr(''); setMsg('');
    try {
      const next = await api.saveTrackingSettings(field === 'user' ? { user_key: '' } : { open_key: '' });
      setCfg(next);
      setMsg('已清除');
    } catch (e) {
      setErr(e instanceof Error ? e.message : '清除失败');
    } finally {
      setBusy(false);
    }
  }

  async function runTest(e: FormEvent) {
    e.preventDefault();
    if (testing || !testWb.trim()) return;
    setTesting(true); setTestRes(null); setErr('');
    try {
      setTestRes(await api.testTracking(testWb.trim(), testTail.trim()));
    } catch (e) {
      setTestRes({ ok: false, message: e instanceof Error ? e.message : '测试失败' });
    } finally {
      setTesting(false);
    }
  }

  return (
    <div className="page settings-page">
      <section className="card pad">
        <div className="sp-head">
          <div>
            <h2 className="sec-title">物流查询设置</h2>
            <p className="hint">
              当前查询源：<b>{cfg ? PROVIDER_TEXT[cfg.provider] : '…'}</b>
              {cfg && cfg.track_ttl_min > 0 && ` · 同单号 ${cfg.track_ttl_min} 分钟内不重复查询`}
            </p>
          </div>
          <span className={`src-badge ${cfg?.provider === 'free' ? 'warn' : 'ok'}`}>
            <Icon name={cfg?.provider === 'free' ? 'alert' : 'check'} size={14} />
            {cfg ? (cfg.provider === 'free' ? '免费额度' : cfg.provider === 'wxapp' ? '微信通道' : 'Key 已配置') : '读取中'}
          </span>
        </div>
        <p className="hint" style={{ marginTop: 8 }}>
          <b>优先走微信通道</b>：通过 YYB 上的 {cfg?.wxapp_accounts ?? 3} 个微信账号轮流查快递100 小程序，
          免费、不消耗个人版 Key 额度；通道不可用时自动回落到下面的个人版 Key / 公开接口。
        </p>
        <p className="hint" style={{ marginTop: 6 }}>
          兜底可填「快递100 个人版 Key」：微信搜索 <b>快递100</b> 小程序 → 我的 → <b>API KEY</b> → 申请，
          免费 <b>100 次/天</b>。填好保存后立即生效，不用重启。
        </p>
      </section>

      <section className="card pad">
        <h3 className="sec-title">查询源 Key</h3>
        <form className="settings-form" onSubmit={save}>
          <label className="field">
            <span className="lb">快递100 个人版 Key（备用兜底）</span>
            <input
              placeholder={cfg?.user_key_set ? `已设置：${cfg.user_key_mask}（输入新 Key 可替换）` : '粘贴小程序里申请的 API KEY'}
              value={userKey}
              onChange={(e) => setUserKey(e.target.value)}
              autoComplete="off"
            />
          </label>
          {cfg?.user_key_set && (
            <div className="settings-row">
              <span className="hint"><Icon name="check" size={14} />已保存：{cfg.user_key_mask}</span>
              <button type="button" className="btn small danger" onClick={() => clearKey('user')} disabled={busy}>清除</button>
            </div>
          )}
          <label className="field">
            <span className="lb">快递100 开放平台 Key（可选，企业/付费）</span>
            <input
              placeholder={cfg?.open_key_set ? `已设置：${cfg.open_key_mask}（输入新 Key 可替换）` : '不填则用公开免费额度'}
              value={openKey}
              onChange={(e) => setOpenKey(e.target.value)}
              autoComplete="off"
            />
          </label>
          {cfg?.open_key_set && (
            <div className="settings-row">
              <span className="hint"><Icon name="check" size={14} />已保存：{cfg.open_key_mask}</span>
              <button type="button" className="btn small danger" onClick={() => clearKey('open')} disabled={busy}>清除</button>
            </div>
          )}
          {msg && <div className="hint ok-line"><Icon name="check" size={15} />{msg}</div>}
          {err && <div className="form-error"><Icon name="alert" size={16} /><span>{err}</span></div>}
          <div>
            <button className="btn primary" type="submit" disabled={busy || (!userKey.trim() && !openKey.trim())}>
              {busy ? '保存中…' : '保存 Key'}
            </button>
          </div>
        </form>
      </section>

      <section className="card pad">
        <h3 className="sec-title">测试查询</h3>
        <form className="settings-test" onSubmit={runTest}>
          <label className="field grow">
            <span className="lb">快递单号</span>
            <input placeholder="如 YT1234567890123" value={testWb} onChange={(e) => setTestWb(e.target.value)} />
          </label>
          <label className="field tail">
            <span className="lb">手机后四位（顺丰/中通可能需要）</span>
            <input placeholder="选填" maxLength={8} inputMode="numeric" value={testTail} onChange={(e) => setTestTail(e.target.value)} />
          </label>
          <button className="btn test-btn" type="submit" disabled={testing || !testWb.trim()}>
            <Icon name="search" size={16} />{testing ? '查询中…' : '测试'}
          </button>
        </form>
        {testRes && (
          <div className={`settings-result ${testRes.ok ? 'ok' : 'bad'}`}>
            <div className="sr-head">
              <Icon name={testRes.ok ? 'check' : 'alert'} size={16} />
              <b>{testRes.message}</b>
            </div>
            {testRes.ok && testRes.latest_time && (
              <div className="hint" style={{ marginTop: 6 }}>{testRes.latest_time} · {testRes.latest_context}</div>
            )}
          </div>
        )}
      </section>

      <section className="card pad">
        <h3 className="sec-title">省额度规则（已内置）</h3>
        <ul className="settings-rules">
          <li><b>重复上报不重复查</b>：同一单号 {cfg?.track_ttl_min ?? 30} 分钟内再次上报，直接用已有轨迹，不再消耗额度（要强制查可传 <code>force_track: true</code>）。</li>
          <li><b>已签收 / 拒签不再查</b>：页面点刷新也不会再调上游；确需复查可调 <code>POST /api/packages/&#123;id&#125;/refresh?force=true</code>。</li>
          <li><b>刷新有缓存</b>：{cfg?.track_ttl_min ?? 30} 分钟内刷新直接返回本地结果，不消耗额度。</li>
          <li><b>查询失败也计窗口</b>：失败后短时间内不反复重试，失败不会覆盖已有轨迹。</li>
          <li><b>卡券 / 未发货不查</b>：没有单号的记录不会触发物流查询。</li>
        </ul>
      </section>
    </div>
  );
}
