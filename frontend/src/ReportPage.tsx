import { FormEvent, useState } from 'react';
import { api } from './api';
import Icon from './icons';
import type { ReportResult } from './types';

const SOURCE_APPS = [
  '柴米油盐百科', '淘宝', '天猫', '京东', '拼多多', '抖音', '快手', '小红书',
  '微信小程序', '支付宝', '银行 App', '运营商 App', '其他',
];
const PLATFORMS = ['积分商城', '会员中心', '福利商城', '活动页'];
const STATUSES = ['待发货', '已发货', '运输中', '待签收', '已签收', '已发放', '已取消'];
const ORDER_SOURCES = ['兑换订单', '自购', '他人赠送', '活动奖品'];
const DELIVERY_METHODS = ['快递', '自提', '电子卡券'];
const CARD_BRANDS = ['京东E卡', '天猫超市卡', '天猫E卡', '话费', '视频会员', '其他'];

const EMPTY = {
  waybill: '',
  company_name: '',
  source_app: '',
  source_package: '',
  source_account: '',
  platform: '',
  item_name: '',
  order_no: '',
  order_status: '',
  order_source: '',
  cost: '',
  order_time: '',
  delivery_method: '',
  ship_time: '',
  receiver_name: '',
  receiver_phone: '',
  receiver_address: '',
  card_brand: '',
  card_face_value: '',
  card_no: '',
  card_pin: '',
  card_validity: '',
  note: '',
};

type FormState = typeof EMPTY;

/** 连续上报时保留的字段（同一来源 App / 同一个收货人不用重复填） */
const KEEP_ON_RESET: (keyof FormState)[] = [
  'source_app', 'source_package', 'source_account', 'platform',
  'receiver_name', 'receiver_phone', 'receiver_address',
];

/** 表单分组头 */
function GroupHead({ icon, title, sub }: { icon: 'doc' | 'box' | 'pin' | 'key' | 'info'; title: string; sub?: string }) {
  return (
    <div className="fg-head">
      <span className="fg-ico"><Icon name={icon} size={17} /></span>
      <div className="fg-txt">
        <h3>{title}</h3>
        {sub && <p>{sub}</p>}
      </div>
    </div>
  );
}

export default function ReportPage({ onGoList }: { onGoList?: () => void }) {
  const [form, setForm] = useState<FormState>({ ...EMPTY });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [result, setResult] = useState<ReportResult | null>(null);

  function set<K extends keyof FormState>(key: K, value: FormState[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError('');
    setResult(null);
    const wb = form.waybill.trim().toUpperCase();
    if (wb && wb.length < 6) {
      setError('物流单号至少 6 位');
      return;
    }
    if (!wb) {
      if (!form.source_app.trim()) {
        setError('没有物流单号时，必须填「来源 App」（卡券 / 未发货订单按 来源 App + 订单编号 去重）');
        return;
      }
      if (!form.order_no.trim()) {
        setError('没有物流单号时，必须填「订单编号」（卡券 / 未发货订单按 来源 App + 订单编号 去重）');
        return;
      }
    }
    // 有单号 = 实物快递；无单号且填了卡券字段 = 虚拟卡券；无单号也没填卡券 = 实物快递（未发货）
    const hasCardFields = [
      form.card_brand, form.card_face_value, form.card_no, form.card_pin, form.card_validity,
    ].some((v) => v.trim());
    const orderType = wb ? '实物快递' : (hasCardFields ? '虚拟卡券' : '实物快递');
    setBusy(true);
    try {
      const r = await api.report({
        ...form,
        waybill: wb,
        order_type: orderType,
      });
      setResult(r);
      setForm((f) => {
        const next: FormState = { ...EMPTY };
        KEEP_ON_RESET.forEach((k) => {
          next[k] = f[k];
        });
        return next;
      });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } catch (err) {
      setError(err instanceof Error ? err.message : '上报失败，请重试');
    } finally {
      setBusy(false);
    }
  }

  function resetAll() {
    setForm({ ...EMPTY });
    setResult(null);
    setError('');
  }

  return (
    <div className="page">
      <section className="card pad page-head">
        <div className="ph-main">
          <h2 className="sec-title">上报快递</h2>
          <p className="hint">
            一个表单、一次上报：实物快递已发货填物流单号 + 收货信息；<b>还没发货不用填单号</b>，填「来源 App + 订单编号」即可占位，
            发货后补上单号会自动合并到同一条；虚拟卡券不填单号，填「来源 App + 订单编号 + 卡券信息」。
            快递公司可以留空（很多 App 不上报），查到轨迹后自动识别补全。
          </p>
          <div className="rule-strip">
            <span>有单号 = 实物已发货</span>
            <span>无单号 + 卡券信息 = 虚拟卡券</span>
            <span>无单号 + 无卡券 = 实物未发货</span>
          </div>
        </div>
        {onGoList && (
          <button type="button" className="btn ghost ph-link" onClick={onGoList}>
            查看快递列表<Icon name="chevron" size={15} />
          </button>
        )}
      </section>

      {result && (
        <div className={`banner ${result.tracked ? 'success' : 'warn'}`}>
          <Icon name={result.tracked ? 'check' : 'alert'} size={18} />
          <div className="banner-main">
            <b>{result.tracked ? '上报成功' : '已上报'}</b>
            <span>
              {result.message} · {result.package.waybill
                ? `单号 ${result.package.waybill}`
                : `订单 ${result.package.order_no}`}
              {result.package.company_name ? `（${result.package.company_name}）` : ''}
            </span>
          </div>
          {onGoList && (
            <button type="button" className="btn small ghost banner-go" onClick={onGoList}>
              去列表<Icon name="chevron" size={14} />
            </button>
          )}
        </div>
      )}

      <form className="report-form" onSubmit={submit}>
        <section className="fgroup card">
          <GroupHead icon="doc" title="订单信息" />
          <div className="form-grid">
            <label className="field">
              <span className="lb">来源 App <span className="req">*</span></span>
              <input
                list="dl-apps" value={form.source_app} placeholder="如 柴米油盐百科"
                onChange={(e) => set('source_app', e.target.value)} maxLength={64}
              />
            </label>
            <label className="field">
              <span className="lb">App 账号（可选）</span>
              <input
                value={form.source_account} placeholder="如 13800138000 / 昵称"
                onChange={(e) => set('source_account', e.target.value)} maxLength={128}
              />
            </label>
            <label className="field">
              <span className="lb">平台 / 频道（可选）</span>
              <input
                list="dl-platforms" value={form.platform} placeholder="如 积分商城"
                onChange={(e) => set('platform', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">商品名称</span>
              <input
                value={form.item_name} placeholder="如 金龙鱼400ml玉米胚芽油 / 京东E卡100元"
                onChange={(e) => set('item_name', e.target.value)} maxLength={128}
              />
            </label>
            <label className="field">
              <span className="lb">订单编号（无单号时必填）</span>
              <input
                value={form.order_no} placeholder="如 7196 / 8321" inputMode="text"
                onChange={(e) => set('order_no', e.target.value)} maxLength={64}
              />
            </label>
            <label className="field">
              <span className="lb">订单状态</span>
              <input
                list="dl-statuses" value={form.order_status} placeholder="如 已发货 / 已发放"
                onChange={(e) => set('order_status', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">订单来源</span>
              <input
                list="dl-order-sources" value={form.order_source} placeholder="如 兑换订单"
                onChange={(e) => set('order_source', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">消耗 / 金额</span>
              <input
                value={form.cost} placeholder="如 80000积分 或 ¥59.9"
                onChange={(e) => set('cost', e.target.value)} maxLength={64}
              />
            </label>
            <label className="field">
              <span className="lb">下单时间</span>
              <input
                value={form.order_time} placeholder="2026-12-27 10:44:14"
                onChange={(e) => set('order_time', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">配送方式</span>
              <input
                list="dl-delivery" value={form.delivery_method} placeholder="如 快递 / 电子卡券"
                onChange={(e) => set('delivery_method', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">发货时间</span>
              <input
                value={form.ship_time} placeholder="2026-12-28 11:22:35"
                onChange={(e) => set('ship_time', e.target.value)} maxLength={32}
              />
            </label>
          </div>
        </section>

        <section className="fgroup card">
          <GroupHead icon="box" title="物流信息" sub="实物快递已发货填；未发货 / 虚拟卡券留空" />
          <div className="form-grid">
            <label className="field">
              <span className="lb">物流单号（未发货留空）</span>
              <input
                value={form.waybill} placeholder="如 YT1234567890123" autoCapitalize="characters"
                onChange={(e) => set('waybill', e.target.value.toUpperCase())} maxLength={40}
              />
            </label>
            <label className="field">
              <span className="lb">快递公司（可留空，查到轨迹自动识别）</span>
              <input
                value={form.company_name} placeholder="如 圆通速递"
                onChange={(e) => set('company_name', e.target.value)} maxLength={64}
              />
            </label>
          </div>
        </section>

        <section className="fgroup card">
          <GroupHead icon="pin" title="收货信息" sub="实物快递填" />
          <div className="form-grid">
            <label className="field">
              <span className="lb">收货人</span>
              <input
                value={form.receiver_name} placeholder="如 张三"
                onChange={(e) => set('receiver_name', e.target.value)} maxLength={64}
              />
            </label>
            <label className="field">
              <span className="lb">收货电话</span>
              <input
                value={form.receiver_phone} placeholder="如 13800138002" maxLength={32}
                onChange={(e) => set('receiver_phone', e.target.value)} inputMode="tel"
              />
            </label>
            <label className="field span-2">
              <span className="lb">收货地址</span>
              <input
                value={form.receiver_address} placeholder="省 / 市 / 区 / 街道 / 驿站"
                onChange={(e) => set('receiver_address', e.target.value)} maxLength={255}
              />
            </label>
          </div>
        </section>

        <section className="fgroup card">
          <GroupHead icon="key" title="卡券信息" sub="虚拟卡券填，实物快递留空" />
          <div className="form-grid">
            <label className="field">
              <span className="lb">卡券品牌</span>
              <input
                list="dl-brands" value={form.card_brand} placeholder="如 京东E卡"
                onChange={(e) => set('card_brand', e.target.value)} maxLength={64}
              />
            </label>
            <label className="field">
              <span className="lb">面值</span>
              <input
                value={form.card_face_value} placeholder="如 100元"
                onChange={(e) => set('card_face_value', e.target.value)} maxLength={32}
              />
            </label>
            <label className="field">
              <span className="lb">卡号</span>
              <input
                value={form.card_no} placeholder="如 JD20261230001"
                onChange={(e) => set('card_no', e.target.value)} maxLength={128}
              />
            </label>
            <label className="field">
              <span className="lb">卡密</span>
              <input
                value={form.card_pin} placeholder="如 PIN1234"
                onChange={(e) => set('card_pin', e.target.value)} maxLength={128}
              />
            </label>
            <label className="field">
              <span className="lb">有效期</span>
              <input
                value={form.card_validity} placeholder="如 2027-12-30"
                onChange={(e) => set('card_validity', e.target.value)} maxLength={32}
              />
            </label>
          </div>
        </section>

        <section className="fgroup card">
          <GroupHead icon="info" title="备注" />
          <div className="form-grid">
            <label className="field span-2">
              <span className="lb">备注（可选）</span>
              <input
                value={form.note} placeholder="如：给妈妈的、放驿站"
                onChange={(e) => set('note', e.target.value)} maxLength={255}
              />
            </label>
          </div>
        </section>

        {error && <div className="form-error"><Icon name="alert" size={16} /><span>{error}</span></div>}

        <div className="report-actions">
          <button type="button" className="btn ghost" onClick={resetAll} disabled={busy}>清空</button>
          <button className="btn primary" disabled={busy}>
            <Icon name="upload" size={17} />{busy ? '上报中…' : '上报（自动识别实物 / 卡券）'}
          </button>
        </div>

        <datalist id="dl-apps">{SOURCE_APPS.map((v) => <option key={v} value={v} />)}</datalist>
        <datalist id="dl-platforms">{PLATFORMS.map((v) => <option key={v} value={v} />)}</datalist>
        <datalist id="dl-statuses">{STATUSES.map((v) => <option key={v} value={v} />)}</datalist>
        <datalist id="dl-order-sources">{ORDER_SOURCES.map((v) => <option key={v} value={v} />)}</datalist>
        <datalist id="dl-delivery">{DELIVERY_METHODS.map((v) => <option key={v} value={v} />)}</datalist>
        <datalist id="dl-brands">{CARD_BRANDS.map((v) => <option key={v} value={v} />)}</datalist>
      </form>
    </div>
  );
}
