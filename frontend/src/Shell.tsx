import { useState } from 'react';
import ChangePasswordModal from './ChangePasswordModal';
import Dashboard from './Dashboard';
import GuidePage from './GuidePage';
import Icon from './icons';
import type { IconName } from './icons';
import KeysPage from './KeysPage';
import ReportPage from './ReportPage';
import SettingsPage from './SettingsPage';

type Tab = 'packages' | 'report' | 'guide' | 'keys' | 'settings';

const TABS: { key: Tab; label: string; icon: IconName }[] = [
  { key: 'packages', label: '快递', icon: 'box' },
  { key: 'report', label: '上报快递', icon: 'upload' },
  { key: 'guide', label: '上报说明', icon: 'doc' },
  { key: 'keys', label: '上报 Key', icon: 'key' },
  { key: 'settings', label: '查询设置', icon: 'gear' },
];

export default function Shell({ authEnabled = false, onLogout }: { authEnabled?: boolean; onLogout?: () => void }) {
  const [tab, setTab] = useState<Tab>('packages');
  const [pwdOpen, setPwdOpen] = useState(false);

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-mark"><Icon name="box" size={17} /></span>
          <span className="brand-txt">快递管家</span>
        </div>

        <nav className="nav" aria-label="主导航">
          {TABS.map((t) => (
            <button
              key={t.key}
              className={tab === t.key ? 'on' : ''}
              aria-current={tab === t.key ? 'page' : undefined}
              onClick={() => setTab(t.key)}
            >
              <span className="nav-ico"><Icon name={t.icon} size={21} /></span>
              <span className="nav-txt">{t.label}</span>
            </button>
          ))}
        </nav>

        <div className="userbox">
          {authEnabled ? (
            <>
              <button className="btn small ghost ua-btn" onClick={() => setPwdOpen(true)}>
                <span className="ua-ico"><Icon name="lock" size={16} /></span>修改密码
              </button>
              <button className="btn small ghost ua-btn" onClick={onLogout}>
                <span className="ua-ico"><Icon name="logout" size={16} /></span>退出登录
              </button>
            </>
          ) : (
            <span className="mode-pill">本机模式 · 免登录</span>
          )}
        </div>
      </header>

      <main className="main">
        {tab === 'packages' && <Dashboard onReport={() => setTab('report')} />}
        {tab === 'report' && <ReportPage onGoList={() => setTab('packages')} />}
        {tab === 'guide' && <GuidePage />}
        {tab === 'keys' && <KeysPage />}
        {tab === 'settings' && <SettingsPage />}
      </main>

      {pwdOpen && <ChangePasswordModal onClose={() => setPwdOpen(false)} />}
    </div>
  );
}
