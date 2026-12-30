import { useState } from 'react';
import Icon from './icons';
import { copyText } from './util';

const JSON_TEMPLATE = `{
  "source_app": "柴米油盐百科",
  "source_package": "com.bjb.chaimiyouyanbaike",
  "source_account": "13800138000",
  "order_type": "实物快递",
  "platform": "积分商城",
  "item_name": "金龙鱼400ml玉米胚芽油",
  "order_no": "7196",
  "order_status": "已发货",
  "order_source": "兑换订单",
  "order_time": "2026-12-27 10:44:14",
  "cost": "80000积分",
  "delivery_method": "快递",
  "ship_time": "2026-12-28 11:22:35",
  "waybill": "YT1234567890123",
  "company_name": "",
  "receiver_name": "张三",
  "receiver_phone": "13800138002",
  "receiver_address": "广西壮族自治区贵港市港北区三合社区新庄街63号菜鸟驿站-9800",
  "amount_fen": 0,
  "card_brand": "",
  "card_face_value": "",
  "card_no": "",
  "card_pin": "",
  "card_validity": "",
  "device_id": "5869d6cc",
  "report_time": "2026-12-30 15:20:00"
}`;

const NO_WAYBILL_TEMPLATE = `{
  "source_app": "柴米油盐百科",
  "source_package": "com.bjb.chaimiyouyanbaike",
  "source_account": "13800138000",
  "order_type": "实物快递",
  "item_name": "金龙鱼400ml玉米胚芽油",
  "order_no": "7196",
  "order_status": "待发货",
  "waybill": "",
  "company_name": "",
  "device_id": "5869d6cc"
}
// 未发货实物：waybill 留空、order_type=实物快递（发货后补 waybill 自动合并）
// 虚拟卡券：waybill 留空、order_type=虚拟卡券，再填 card_brand / card_no / card_pin 等`;

const CURL_TEMPLATE = `curl -X POST "<当前站点>/api/packages/report" \\
  -H "Content-Type: application/json" \\
  -H "X-Api-Key: <访问密码>" \\
  -d '{"source_app":"柴米油盐百科","order_no":"8321","order_type":"虚拟卡券","item_name":"京东E卡100元","card_brand":"京东E卡","card_face_value":"100元"}'

# 说明：X-Api-Key 填在网页「上报 Key」标签页生成的上报 Key（kd_ 开头）
# 网页登录后也可改用请求头 Authorization: Bearer <登录返回的 token>
# 返回 401 = 上报 Key 无效或已删除；返回 422 = 字段不合法（看 detail）`;

const API_FIELDS: [string, string, string][] = [
  ['source_app', '必填*', '来源 App 名称，如 柴米油盐百科 / 淘宝 / 京东；没有单号时必填，参与去重'],
  ['source_package', '可选', '来源 App 包名，如 com.bjb.chaimiyouyanbaike'],
  ['source_account', '建议', '来源 App 的账号（手机号 / 昵称 / 用户名），用于区分同一 App 下的不同账号'],
  ['order_type', '建议', '实物快递 / 虚拟卡券；不传自动判断（有 waybill = 实物；无 waybill 且有卡券字段 = 卡券；否则 = 实物未发货）'],
  ['waybill', '已发货必填', '物流单号（≥6 位，自动转大写）；未发货 / 虚拟卡券留空'],
  ['order_no', '无单号必填', '订单/兑换单号；没有 waybill 时必须填（去重键的一半）'],
  ['company_name', '可选', '快递公司，如 圆通速递；很多 App 不上报可留空，查到轨迹自动识别；传了参与去重'],
  ['item_name', '建议', '商品名，如 金龙鱼400ml玉米胚芽油 / 京东E卡100元'],
  ['order_status', '建议', '待发货 / 已发货 / 运输中 / 已签收 / 已发放 / 已取消'],
  ['platform', '可选', '平台 / 频道，如 积分商城'],
  ['order_source', '可选', '订单来源，如 兑换订单'],
  ['cost', '建议', '消耗 / 金额文本，如 80000积分 或 ¥59.9'],
  ['amount_fen', '可选', '金额（分），10000 = 100 元'],
  ['delivery_method', '可选', '配送方式：快递 / 电子卡券 / 自提'],
  ['order_time / ship_time', '建议', '下单时间、发货时间'],
  ['receiver_name / receiver_phone / receiver_address', '实物建议', '收货信息；电话自动取后四位给顺丰校验'],
  ['card_brand / card_face_value', '卡券建议', '卡券品牌、面值，如 京东E卡 / 100元'],
  ['card_no / card_pin / card_validity', '卡券可选', '卡号、卡密、有效期'],
  ['device_id', '建议', '上报设备标识，多台手机区分来源'],
  ['note / report_time', '可选', '备注、客户端上报时间'],
];

function CodeBlock({ title, code }: { title: string; code: string }) {
  const [copied, setCopied] = useState(false);
  async function copy() {
    if (await copyText(code)) {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    }
  }
  return (
    <div className="api-block">
      <div className="api-block-head">
        <span>{title}</span>
        <button type="button" className="btn small ghost" onClick={copy}>
          <Icon name={copied ? 'check' : 'copy'} size={14} />{copied ? '已复制' : '复制'}
        </button>
      </div>
      <pre className="api-code">{code}</pre>
    </div>
  );
}

export default function GuidePage() {
  const origin = typeof window !== 'undefined' ? window.location.origin : '';
  const [urlCopied, setUrlCopied] = useState(false);
  const endpoint = `${origin}/api/packages/report`;

  async function copyEndpoint() {
    if (await copyText(endpoint)) {
      setUrlCopied(true);
      setTimeout(() => setUrlCopied(false), 1500);
    }
  }

  return (
    <div className="page doc-page">
      <section className="card pad page-head">
        <div className="ph-main">
          <h2 className="sec-title">接口说明 · 如何对接上报</h2>
          <p className="api-note">
            柴米助手等客户端直接 POST JSON，请求头带上 <code>X-Api-Key: 上报 Key</code> 即可，<b>不用登录</b>（上报 Key 在「上报 Key」标签页生成）；网页端登录后也可用 <code>Authorization: Bearer &lt;token&gt;</code>。
            只有一套模板、一次上报：实物已发货填 <code>waybill</code> + 收货信息；<b>实物未发货不用填单号</b>，填 <code>source_app</code> + <code>order_no</code> 即可；
            虚拟卡券把 <code>waybill</code> 留空、填 <code>source_app</code> + <code>order_no</code> + 卡券字段。快递公司可以留空。
            重复上报自动合并，空字段不覆盖已有值。
          </p>
        </div>

        <div className="api-endpoint">
          <span className="api-method">POST</span>
          <span className="api-url">{endpoint}</span>
          <button type="button" className="btn small ghost api-copy" onClick={copyEndpoint}>
            <Icon name={urlCopied ? 'check' : 'copy'} size={14} />{urlCopied ? '已复制' : '复制地址'}
          </button>
          <span className="api-note">Content-Type: application/json · X-Api-Key: 上报 Key</span>
        </div>

        <p className="api-note">
          返回 <code>{'{ "ok": true, "tracked": true, "message": "...", "package": {...} }'}</code>。
          <code>tracked</code> 表示是否顺带查到物流轨迹（卡券恒为 false，数据已入库）；字段不合法返回 <code>422</code>。
        </p>
      </section>

      <section className="card pad doc-sec">
        <h3 className="sec-title">请求示例</h3>
        <div className="api-block-wrap">
          <CodeBlock title="curl 示例（X-Api-Key 填上报 Key）" code={CURL_TEMPLATE} />
          <CodeBlock title="统一模板 · 已发货实物快递（示例；未发货 / 卡券见下方）" code={JSON_TEMPLATE} />
          <CodeBlock title="同一模板 · 未发货实物 / 虚拟卡券（waybill 留空）" code={NO_WAYBILL_TEMPLATE} />
        </div>
      </section>

      <section className="card pad doc-sec">
        <h3 className="sec-title">去重规则（多字段联合判断）</h3>
        <ul className="api-dedupe">
          <li><b>实物已发货</b>：<code>快递公司 + 物流单号</code>。同单号不同公司（如两家都叫 123456789）各存一条，不会误合并；同公司同单号重复上报 = 合并更新。</li>
          <li><b>App 不上报快递公司</b>：公司可留空，先按 <code>?|单号</code> 存；同单号重复上报合并，同单号多公司时不会乱并；查到轨迹识别到公司后自动规整成「公司 + 单号」并合并。</li>
          <li><b>实物未发货（无单号）</b>：<code>来源 App + 订单编号</code>（<code>PEND:app|订单号</code>）。发货后补 <code>waybill</code>（带不带公司都行）会自动认领这条并升级去重键，不会多出一条。</li>
          <li><b>虚拟卡券</b>：<code>来源 App + 订单编号</code>（<code>CARD:app|订单号</code>）。不同 App 的兑换单号重复不会互相覆盖。</li>
          <li><b>没有单号时</b> <code>source_app</code> 和 <code>order_no</code> 都必须传，否则返回 422。</li>
        </ul>
      </section>

      <section className="card pad doc-sec">
        <h3 className="sec-title">字段表</h3>
        <div className="table-scroll">
          <table className="api-table">
            <thead>
              <tr><th>字段</th><th>要求</th><th>说明</th></tr>
            </thead>
            <tbody>
              {API_FIELDS.map(([name, req, desc]) => (
                <tr key={name}>
                  <td><code>{name}</code></td>
                  <td className="td-req">{req}</td>
                  <td>{desc}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <p className="api-note api-foot-note">
        建议每个请求必带：<code>source_app</code>、<code>source_account</code>、<code>order_no</code>、<code>item_name</code>、<code>order_status</code>、
        <code>cost</code>、<code>device_id</code>；实物已发货再加 <code>waybill</code> 和收货信息（<code>company_name</code> 可留空），
        卡券再加卡券字段。完整文档见项目 <code>docs/API-上报.md</code>。
      </p>
    </div>
  );
}
