import { ReactNode, useEffect, useMemo, useState } from 'react';
import { api } from './api';
import Icon from './icons';
import type { Overview, PackageItem, TrackEvent } from './types';
import { copyText, fmtFull, fmtTime, SOURCE_LABEL } from './util';

type Filter = 'all' | 'pending' | 'moving' | 'delivering' | 'pickup' | 'signed' | 'rejected';
type Kind = 'all' | 'physical' | 'card';

const FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: '全部' },
  { key: 'pending', label: '待发货' },
  { key: 'moving', label: '运输中' },
  { key: 'delivering', label: '待签收' },
  { key: 'pickup', label: '待取件' },
  { key: 'signed', label: '已签收' },
  { key: 'rejected', label: '已拒签' },
];

/** 卡券类型下的细分状态（卡券没有物流轨迹，只有待发放 / 已发放） */
const CARD_FILTERS: { key: Filter; label: string }[] = [
  { key: 'all', label: '全部卡券' },
  { key: 'pending', label: '待发放' },
  { key: 'signed', label: '已发放' },
];

const KINDS: { key: Kind; label: string }[] = [
  { key: 'all', label: '全部类型' },
  { key: 'physical', label: '实物包裹' },
  { key: 'card', label: '虚拟卡券' },
];

const STATE_TEXT: Record<number, string> = {
  0: '待揽收', 1: '已揽收', 2: '运输中', 3: '已签收', 4: '退回中',
  5: '待签收', 8: '清关中', 9: '已拒签', 10: '待取件',
};

/** 状态文案：卡券显示「已发放」，其余用后端真实物流状态（已签收 / 待签收 / 待取件 / 待发货…） */
function statusLabel(p: PackageItem): string {
  if (p.status_text) return p.status_text;
  if (p.order_type === '虚拟卡券') return '已发放';
  return STATE_TEXT[p.state] ?? '待揽收';
}

/** 只有订单状态、还没有物流单号的实物（如 App 把运单号填成 0000 被清空）：用单独的琥珀色标注，避免和「运输中」混在一起 */
function isOrderOnly(p: PackageItem): boolean {
  const label = statusLabel(p);
  return p.order_type !== '虚拟卡券' && !p.waybill && (label === '待发货' || label === '已发货');
}

function chipClass(p: PackageItem): string {
  if (p.state === 9) return 'chip-rejected';
  if (isOrderOnly(p)) return 'chip-info';
  return `chip-${p.group}`;
}

/** 无单号的实物不显示「未知快递」，改为「暂无物流单号」 */
function companyLabel(p: PackageItem): string {
  if (p.company_name || p.card_brand) return p.company_name || p.card_brand || '';
  if (p.order_type === '虚拟卡券') return '虚拟卡券';
  return p.waybill ? '未知快递' : '暂无物流单号';
}

export default function Dashboard({ onReport }: { onReport?: () => void }) {
  const [ov, setOv] = useState<Overview | null>(null);
  const [items, setItems] = useState<PackageItem[]>([]);
  const [total, setTotal] = useState(0);
  const [filter, setFilter] = useState<Filter>('all');
  const [kind, setKind] = useState<Kind>('all');
  const [q, setQ] = useState('');
  const [debouncedQ, setDebouncedQ] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [toast, setToast] = useState('');
  const [activeId, setActiveId] = useState<number | null>(null);
  const [deletingId, setDeletingId] = useState<number | null>(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQ(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(''), 3200);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    Promise.all([
      api.overview(),
      api.packages({ state: filter, kind, q: debouncedQ, page_size: 100 }),
    ])
      .then(([o, list]) => {
        if (cancelled) return;
        setOv(o);
        setItems(list.items);
        setTotal(list.total);
      })
      .catch((e) => {
        if (!cancelled) setError(e instanceof Error ? e.message : '加载失败');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => { cancelled = true; };
  }, [filter, kind, debouncedQ, tick]);

  const active = useMemo(() => items.find((i) => i.id === activeId) ?? null, [items, activeId]);
  const reload = () => setTick((t) => t + 1);

  async function removeItem(p: PackageItem) {
    const label = p.order_type === '虚拟卡券' ? '卡券' : '包裹';
    if (!window.confirm(`删除${label} ${p.waybill || p.order_no || p.item_name || p.id}？轨迹历史会一并清除。`)) return;
    setDeletingId(p.id);
    try {
      await api.deletePackage(p.id);
      if (activeId === p.id) setActiveId(null);
      setToast(`已删除${label}`);
      reload();
    } catch (e) {
      setToast(e instanceof Error ? e.message : '删除失败');
    } finally {
      setDeletingId(null);
    }
  }
  const num = (k: Exclude<Filter, 'all'>) => ov?.summary[k] ?? 0;
  const kindNum = (k: Kind) => (k === 'physical' ? ov?.summary.physical ?? 0 : k === 'card' ? ov?.summary.card ?? 0 : 0);

  function pickKind(k: Kind) {
    setKind(k);
    // 卡券不参与物流状态筛选，切到卡券时回到「全部卡券」
    if (k === 'card') setFilter('all');
  }

  async function onExport() {
    try {
      const blob = await api.exportPackages();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `快递清单_${new Date().toISOString().slice(0, 10)}.xlsx`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setToast(e instanceof Error ? e.message : '导出失败');
    }
  }

  return (
    <div className="page">
      {/* 概览：包裹（总包裹 / 待签收）+ 卡券（总卡券 / 待发放卡券），点数字可快速筛选 */}
      <section className="hero">
        <div className="hero-top">
          <div className="hero-group">
            <div className="hero-group-title">包裹</div>
            <div className="hero-group-body">
              <button type="button" className="hero-stat" onClick={() => { setKind('physical'); setFilter('all'); }}>
                <span className="hero-label">总包裹</span>
                <span className="hero-num">{ov?.summary.physical ?? 0}</span>
              </button>
              <button type="button" className="hero-stat" onClick={() => { setKind('physical'); setFilter('delivering'); }}>
                <span className="hero-label">待签收</span>
                <span className="hero-num">{num('delivering')}</span>
              </button>
            </div>
          </div>
          <div className="hero-group">
            <div className="hero-group-title">卡券</div>
            <div className="hero-group-body">
              <button type="button" className="hero-stat" onClick={() => pickKind('card')}>
                <span className="hero-label">总卡券</span>
                <span className="hero-num">{ov?.summary.card ?? 0}</span>
              </button>
              <button type="button" className="hero-stat" onClick={() => { setKind('card'); setFilter('pending'); }}>
                <span className="hero-label">待发放卡券</span>
                <span className="hero-num">{ov?.summary.card_pending ?? 0}</span>
              </button>
            </div>
          </div>
        </div>
        <div className="hero-meta">
          <Icon name="clock" size={14} />
          最近更新 {fmtFull(ov?.last_updated)} · 轨迹记录 {ov?.events ?? 0} 条
        </div>
      </section>

      <section className="toolbar card">
        <div className="pills kind-pills" role="tablist" aria-label="类型筛选">
          {KINDS.map((k) => (
            <button key={k.key} className={kind === k.key ? 'on' : ''} onClick={() => pickKind(k.key)}>
              {k.label}
              {k.key !== 'all' && ov ? <span className="pill-num">{kindNum(k.key)}</span> : null}
            </button>
          ))}
        </div>

        <div className="pills">
          {(kind === 'card' ? CARD_FILTERS : FILTERS).map((f) => (
            <button key={f.key} className={filter === f.key ? 'on' : ''} onClick={() => setFilter(f.key)}>
              {f.label}
              {f.key === 'all' && ov
                ? <span className="pill-num">{kind === 'card' ? ov.summary.card : kind === 'physical' ? ov.summary.physical : ov.summary.total}</span>
                : (f.key !== 'all' && kind !== 'card' && ov ? <span className="pill-num">{ov.summary[f.key]}</span> : null)}
            </button>
          ))}
        </div>

        <div className="search-wrap">
          <Icon name="search" size={18} className="search-ico" />
          <input
            className="search" type="search" enterKeyHint="search"
            placeholder="搜索单号 / 快递公司 / 平台 / 商品"
            value={q} onChange={(e) => setQ(e.target.value)}
          />
          {q && (
            <button type="button" className="search-clear" aria-label="清空搜索" onClick={() => setQ('')}>
              <Icon name="close" size={14} />
            </button>
          )}
        </div>

        <div className="toolbar-btns">
          {onReport && (
            <button className="btn primary" onClick={onReport}>
              <Icon name="upload" size={17} />上报快递
            </button>
          )}
          <button className="btn ghost" onClick={onExport}>
            <Icon name="download" size={17} />导出 Excel
          </button>
        </div>

        <div className="filter-hint">
          {kind === 'card'
            ? '虚拟卡券仅显示近 2 天的记录'
            : '默认不显示已签收的实物，点「已签收」可查看；虚拟卡券仅显示近 2 天'}
        </div>
      </section>

      {error && <div className="banner error"><Icon name="alert" size={17} /><span>{error}</span></div>}
      {toast && <div className="toast">{toast}</div>}

      <section className="list-card">
        {loading && items.length === 0 ? (
          <div className="pkgs">
            {[0, 1, 2].map((i) => (
              <div className="pkg sk-card" key={i}>
                <div className="sk sk-chip" />
                <div className="sk-lines">
                  <div className="sk sk-l1" />
                  <div className="sk sk-l2" />
                  <div className="sk sk-l3" />
                </div>
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <EmptyState hasQuery={Boolean(debouncedQ) || filter !== 'all' || kind !== 'all'} onReport={onReport} />
        ) : (
          <div className="pkgs">
            {items.map((p) => {
              const isCard = p.order_type === '虚拟卡券';
              return (
                <div
                  key={p.id}
                  className="pkg"
                  role="button"
                  tabIndex={0}
                  onClick={() => setActiveId(p.id)}
                  onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); setActiveId(p.id); } }}
                >
                  <div className="pkg-left">
                    <div className="pkg-title">
                      <span className={`chip ${chipClass(p)}`}>{statusLabel(p)}</span>
                      <span className="company">{companyLabel(p)}</span>
                      {p.waybill && <span className="waybill">{p.waybill}</span>}
                    </div>
                    {p.item_name && <div className="pkg-item">{p.item_name}</div>}
                    <div className="pkg-ctx">
                      {isCard
                        ? [p.card_brand, p.card_face_value, p.card_validity && `有效期至 ${p.card_validity}`].filter(Boolean).join(' · ') || '虚拟卡券'
                        : (p.latest_context || '暂无轨迹')}
                    </div>
                    <div className="pkg-meta">
                      {!isCard && <span className="m-time"><Icon name="clock" size={13} />{fmtTime(p.latest_time)}</span>}
                      {p.pickup_code && <span className="pickup"><Icon name="pin" size={13} />{isCard ? '提货号' : '取件码'} {p.pickup_code}</span>}
                      {p.eta && <span>{p.eta}</span>}
                      {p.order_no && <span>订单号 {p.order_no}</span>}
                      {p.order_status && <span>{p.order_status}</span>}
                      {p.source_app && <span className="tag-platform">{p.source_app}</span>}
                      <span className="src">{SOURCE_LABEL[p.source] ?? p.source}</span>
                    </div>
                  </div>
                  <button
                    type="button"
                    className="pkg-del"
                    aria-label="删除"
                    title="删除"
                    disabled={deletingId === p.id}
                    onClick={(e) => { e.stopPropagation(); removeItem(p); }}
                  >
                    <Icon name="trash" size={16} />
                  </button>
                  <span className="pkg-arrow"><Icon name="chevron" size={18} /></span>
                </div>
              );
            })}
          </div>
        )}
        {total > items.length && <div className="list-foot">共 {total} 条，当前显示前 {items.length} 条</div>}
      </section>

      {active && (
        <DetailDrawer
          pkg={active}
          onClose={() => setActiveId(null)}
          onChanged={reload}
          onToast={setToast}
        />
      )}
    </div>
  );
}

function EmptyState({ hasQuery, onReport }: { hasQuery: boolean; onReport?: () => void }) {
  return (
    <div className="empty">
      <div className="empty-icon"><Icon name="box" size={28} /></div>
      <div className="empty-title">{hasQuery ? '没有符合条件的包裹' : '还没有包裹'}</div>
      <div className="empty-sub">
        {hasQuery ? '换个筛选条件或关键词试试。' : '去「上报快递」填一条，自动入库并补全物流轨迹。'}
      </div>
      {!hasQuery && onReport && (
        <button className="btn primary" onClick={onReport}>
          <Icon name="upload" size={17} />上报快递
        </button>
      )}
    </div>
  );
}

function KV({ k, v, span }: { k: string; v: ReactNode; span?: boolean }) {
  return (
    <div className={span ? 'kv span-2' : 'kv'}>
      <span>{k}</span>
      <b>{v}</b>
    </div>
  );
}

function DetailDrawer({
  pkg, onClose, onChanged, onToast,
}: {
  pkg: PackageItem;
  onClose: () => void;
  onChanged: () => void;
  onToast: (s: string) => void;
}) {
  const [events, setEvents] = useState<TrackEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(pkg.note);
  const [error, setError] = useState('');
  const copyVal = (text: string, label: string) => (
    <span className="copy-val">
      <span>{text}</span>
      <button
        type="button"
        className="link small"
        onClick={async () => onToast((await copyText(text)) ? `${label}已复制` : '复制失败')}
      >
        <Icon name="copy" size={13} />{label}
      </button>
    </span>
  );

  useEffect(() => {
    setNote(pkg.note);
  }, [pkg.id, pkg.note]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError('');
    api.events(pkg.id)
      .then((ev) => { if (!cancelled) setEvents(ev); })
      .catch((e) => { if (!cancelled) setError(e instanceof Error ? e.message : '轨迹加载失败'); })
      .finally(() => { if (!cancelled) setLoading(false); });
    return () => { cancelled = true; };
  }, [pkg.id, pkg.updated_at]);

  async function refresh() {
    setBusy(true);
    try {
      await api.refreshPackage(pkg.id);
      onToast('已刷新物流');
      onChanged();
    } catch (e) {
      onToast(e instanceof Error ? e.message : '刷新失败');
    } finally {
      setBusy(false);
    }
  }

  async function saveNote() {
    try {
      await api.updateNote(pkg.id, note);
      onToast('备注已保存');
      onChanged();
    } catch (e) {
      onToast(e instanceof Error ? e.message : '保存失败');
    }
  }

  async function remove() {
    if (!window.confirm(`删除${isCard ? '卡券' : '包裹'} ${pkg.waybill || pkg.order_no || pkg.item_name}？轨迹历史会一并清除。`)) return;
    try {
      await api.deletePackage(pkg.id);
      onToast('已删除');
      onClose();
      onChanged();
    } catch (e) {
      onToast(e instanceof Error ? e.message : '删除失败');
    }
  }

  const isCard = pkg.order_type === '虚拟卡券';

  return (
    <div className="drawer-mask" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-label="包裹详情" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-grip" />
        <div className="drawer-head">
          <div className="dh-left">
            <div className="drawer-company">
              {companyLabel(pkg)}
              <span className={`chip ${chipClass(pkg)}`}>{statusLabel(pkg)}</span>
            </div>
            <div className="drawer-waybill">
              {pkg.waybill || `订单 ${pkg.order_no}`}
              {pkg.waybill && (
                <button
                  className="link small"
                  onClick={async () => onToast((await copyText(pkg.waybill)) ? '单号已复制' : '复制失败')}
                >
                  <Icon name="copy" size={14} />复制
                </button>
              )}
            </div>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭"><Icon name="close" size={20} /></button>
        </div>

        <div className="drawer-body">
          {(pkg.source_app || pkg.source_account || pkg.platform || pkg.item_name || pkg.order_no || pkg.order_status
            || pkg.order_time || pkg.cost || pkg.ship_time
            || pkg.receiver_name || pkg.receiver_phone || pkg.receiver_address
            || pkg.card_brand || pkg.card_no) && (
            <div className="d-sec">
              <div className="sec-h">上报信息</div>
              <div className="detail-grid">
                {pkg.source_app && <KV k="来源 App" v={pkg.source_app} />}
                {pkg.source_account && <KV k="App 账号" v={pkg.source_account} />}
                {pkg.platform && <KV k="平台 / 频道" v={pkg.platform} />}
                {pkg.order_type && <KV k="订单类型" v={pkg.order_type} />}
                {pkg.item_name && <KV k="商品" v={pkg.item_name} span />}
                {pkg.order_no && <KV k="订单编号" v={pkg.order_no} />}
                {pkg.order_status && <KV k="订单状态" v={pkg.order_status} />}
                {pkg.cost && <KV k="消耗 / 金额" v={pkg.cost} />}
                {pkg.order_time && <KV k="下单时间" v={pkg.order_time} />}
                {pkg.ship_time && <KV k="发货时间" v={pkg.ship_time} />}
                {pkg.receiver_name && <KV k="收货人" v={pkg.receiver_name} />}
                {pkg.receiver_phone && <KV k="收货电话" v={pkg.receiver_phone} />}
                {pkg.receiver_address && <KV k="收货地址" v={pkg.receiver_address} span />}
                {pkg.card_brand && <KV k="卡券品牌" v={pkg.card_brand} />}
                {pkg.card_face_value && <KV k="面值" v={pkg.card_face_value} />}
                {pkg.card_no && <KV k="卡号" v={copyVal(pkg.card_no, '复制卡号')} />}
                {pkg.card_pin && <KV k="卡密" v={copyVal(pkg.card_pin, '复制卡密')} />}
                {pkg.card_validity && <KV k="有效期" v={pkg.card_validity} />}
                {(pkg.card_no || pkg.card_pin) && (
                  <div className="kv span-2 card-copy-all">
                    <button
                      type="button"
                      className="btn small"
                      onClick={async () => {
                        const text = [pkg.card_no, pkg.card_pin].filter(Boolean).join('\n');
                        onToast((await copyText(text)) ? '卡号卡密已复制（换行分隔）' : '复制失败');
                      }}
                    >
                      <Icon name="copy" size={14} />一键复制卡号卡密
                    </button>
                  </div>
                )}
                {pkg.device_id && <KV k="上报设备" v={pkg.device_id} />}
              </div>
            </div>
          )}

          <div className="d-sec">
            <div className="sec-h">包裹信息</div>
            <div className="detail-grid">
              <KV k="状态" v={<span className={`chip ${chipClass(pkg)}`}>{statusLabel(pkg)}</span>} />
              {(pkg.pickup_code || !isCard) && (
                <KV k={isCard ? '提货号' : '取件码'} v={pkg.pickup_code || '—'} />
              )}
              {!isCard && <KV k="预计到货" v={pkg.eta || '—'} />}
              <KV k="来源" v={SOURCE_LABEL[pkg.source] ?? pkg.source} />
              <KV k="首次入库" v={fmtFull(pkg.first_seen_at)} />
              <KV k="最近更新" v={fmtFull(pkg.updated_at)} />
            </div>
          </div>

          <div className="d-sec">
            <div className="sec-h">备注</div>
            <div className="note-row">
              <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="加个备注，比如：给妈妈的" maxLength={255} />
              <button className="btn small" onClick={saveNote}>保存</button>
            </div>
          </div>

          {!isCard && (
            <div className="d-sec">
              <div className="sec-h">物流轨迹</div>
              {loading ? (
                <div className="empty small">加载中…</div>
              ) : error ? (
                <div className="banner error"><Icon name="alert" size={17} /><span>{error}</span></div>
              ) : !pkg.waybill ? (
                <div className="empty small">
                  {statusLabel(pkg) === '待发货'
                    ? '尚未发货，发货后补报物流单号即可自动合并并查询轨迹'
                    : `订单状态：${statusLabel(pkg)}；还没有物流单号（App 上报为空或是 0000 这类占位值）。拿到真实单号后再上报会自动合并到这条并查询轨迹`}
                </div>
              ) : events.length === 0 ? (
                <div className="empty small">暂无轨迹记录</div>
              ) : (
                <ol className="timeline">
                  {events.map((ev, i) => (
                    <li key={`${ev.ev_time}-${i}`} className={i === 0 ? 'latest' : ''}>
                      <span className="dot" />
                      <div className="ev-ctx">{ev.context}</div>
                      <div className="ev-time">{ev.ev_time || fmtTime(ev.created_at)}</div>
                    </li>
                  ))}
                </ol>
              )}
            </div>
          )}
        </div>

        <div className="drawer-foot">
          {!isCard && pkg.waybill && (
            <button className="btn primary grow" onClick={refresh} disabled={busy}>
              <Icon name="refresh" size={17} />{busy ? '刷新中…' : '刷新物流'}
            </button>
          )}
          <button className="btn danger ghost" onClick={remove}>
            <Icon name="trash" size={17} />删除{isCard ? '卡券' : '包裹'}
          </button>
        </div>
      </aside>
    </div>
  );
}

export function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="关闭"><Icon name="close" size={19} /></button>
        </div>
        {children}
      </div>
    </div>
  );
}
