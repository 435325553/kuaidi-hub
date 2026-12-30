# 快递管家 · 上报接口

> 本地地址：`http://127.0.0.1:8010`　NAS 地址：`http://192.168.1.100:8099`
> 鉴权：**单密码登录**（由 `KUAIDI_AUTH_PASSWORD` 设置，登录后可在顶栏「修改密码」里改）。网页端输密码进；上报脚本**不用登录**，请求头带 `X-Api-Key: <上报 Key>`（在网页「上报 Key」标签页生成，`kd_` 开头）即可；也可用登录返回的 `Authorization: Bearer <token>`。

## 1. 接口

```
POST /api/packages/report
Content-Type: application/json
X-Api-Key: <上报 Key>
```

**只有一套模板、一次上报**：
- 实物已发货：填 `waybill` + 收货信息；
- **实物未发货**：不用填单号，填 `source_app` + `order_no`（`order_type=实物快递`），发货后补 `waybill` 会自动合并到同一条；
- 虚拟卡券（京东 E 卡 / 天猫超市卡等）：`waybill` 留空，填 `source_app` + `order_no` + 卡券字段（`order_type=虚拟卡券`）。
- `company_name` 可以留空（很多 App 不上报快递公司），查到轨迹后自动识别。

响应 `200`：

```json
{ "ok": true, "tracked": true, "message": "已上报并更新物流轨迹", "package": { ... } }
```

`tracked=true` 表示顺带查到了物流轨迹；`false` 只代表快递100 免费接口没命中（或虚拟卡券 / 未发货不查物流），数据已入库。
错误码：`422` 字段不合法（单号不足 6 位；**没有 `waybill` 时 `source_app` 或 `order_no` 没填**）。

## 2. 去重规则（多字段联合判断）

| 场景 | 去重键 | 说明 |
|---|---|---|
| 实物已发货 | `快递公司 + 物流单号`（内部 `公司\|单号`，公司未知时 `?\|单号`） | **同单号不同快递公司各存一条**，不会误合并；同公司同单号重复上报 = 合并更新 |
| 实物未发货（无单号） | `PEND:来源App\|订单编号` | 先占位；发货后补单号自动升级为 `公司\|单号`（或 `?\|单号`）并合并到同一条 |
| 虚拟卡券 | `CARD:来源App\|订单编号` | 不同 App 的兑换单号重复不会互相覆盖；同 App 同订单号重复上报合并（只补卡密也能更新） |

补充规则：

- **传了 `company_name`**：按「公司 + 单号」精确匹配；库里同单号但公司未知的记录（`?|单号`）或未发货占位会被认领并补上公司。
- **没传 `company_name`**（App 不上报快递公司）：先按 `order_no + 单号` 认领、再按同单号唯一记录认领，否则新建 `?|单号`；同单号重复上报仍会合并，已存在多公司同单号时不乱并；查到快递公司后自动规整为「公司 + 单号」。
- **未发货 → 发货**：后一次带 `waybill` 上报会认领同 `source_app + order_no` 的占位记录，不会多出一条。
- 合并时**空字段不覆盖已有值**，新信息补进去。

## 3. 字段表（实物 / 卡券共用一套）

| 字段 | 必填 | 长度 | 说明 |
|---|---|---|---|
| `source_app` | 无单号必填 | 64 | **来源 App 名称**，如 `柴米油盐百科`、`淘宝`、`京东`；没有 `waybill` 时参与去重 |
| `source_package` | 可选 | 128 | 来源 App 包名，如 `com.bjb.chaimiyouyanbaike` |
| `source_account` | 建议 | 128 | **来源 App 的账号**（手机号 / 昵称 / 用户名），用于区分同一 App 下的不同账号 |
| `order_type` | 可选 | 16 | `实物快递` / `虚拟卡券`；不传自动判断（有 `waybill`=实物；无且带卡券字段=卡券；否则=实物未发货） |
| `waybill` | 已发货必填 | 40 | 物流单号（≥6 位，自动转大写）；未发货 / 虚拟卡券留空 |
| `order_no` | 无单号必填 | 64 | 订单/兑换单号；没有 `waybill` 时必须填（去重键的一半） |
| `company_name` | 可选 | 64 | 快递公司，如 `圆通速递`；**很多 App 不上报可留空**，查到轨迹自动识别；传了参与去重 |
| `item_name` | 建议 | 128 | 商品名，如 `金龙鱼400ml玉米胚芽油`、`京东E卡100元` |
| `order_status` | 建议 | 32 | `待发货/已发货/运输中/已签收/已完成/已发放/已取消` |
| `platform` | 可选 | 32 | 平台/频道，如 `积分商城` |
| `order_source` | 可选 | 32 | 订单来源，如 `兑换订单` |
| `order_time` | 建议 | 32 | 下单时间 `2026-12-27 10:44:14` |
| `cost` | 建议 | 64 | 消耗/金额文本，如 `80000积分`、`¥59.9` |
| `amount_fen` | 可选 | int | 金额（分），如 `10000` = 100 元 |
| `delivery_method` | 可选 | 32 | `快递` / `电子卡券` / `自提` |
| `ship_time` | 可选 | 32 | 发货时间 |
| `receiver_name` / `receiver_phone` / `receiver_address` | 实物建议 | 64/32/255 | 收货信息（电话自动取后四位给顺丰校验） |
| `card_brand` / `card_face_value` / `card_no` / `card_pin` / `card_validity` | 卡券用 | 64/32/128/128/32 | 卡券品牌、面值、卡号、卡密、有效期 |
| `device_id` | 建议 | 64 | 上报设备标识（多台手机区分来源） |
| `report_time` | 可选 | 32 | 客户端上报时间 |
| `note` | 可选 | 255 | 备注 |

## 4. 统一模板（实物快递示例，卡券把 `waybill` 置空并填 `card_*`）

```json
{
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
}
```

虚拟卡券：同一份模板里 `waybill` 留空、`order_type` 写 `虚拟卡券`、`source_app` + `order_no` 必填，并填 `card_brand` / `card_face_value` / `card_no` / `card_pin` / `card_validity`、`amount_fen`。入库即归「已完成」，不查物流。

未发货实物：同一份模板里 `waybill` 留空、`order_type` 写 `实物快递`、`source_app` + `order_no` 必填，`order_status=待发货`：

```json
{
  "source_app": "柴米油盐百科",
  "order_type": "实物快递",
  "item_name": "金龙鱼400ml玉米胚芽油",
  "order_no": "7196",
  "order_status": "待发货",
  "waybill": "",
  "device_id": "5869d6cc"
}
```

发货后补一次带 `waybill` 的上报（`company_name` 可留空），会认领这条并升级去重键，不会重复。

## 5. 调用示例（脚本用 X-Api-Key = 网页生成的上报 Key，免登录）

```bash
# 实物已发货
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","order_type":"实物快递","waybill":"YT1234567890123","company_name":"圆通速递","platform":"积分商城","item_name":"金龙鱼400ml玉米胚芽油","order_no":"7196","order_status":"已发货","cost":"80000积分","receiver_phone":"13800138002"}'

# 实物未发货（不填单号，先占位）
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","order_type":"实物快递","item_name":"金龙鱼400ml玉米胚芽油","order_no":"7196","order_status":"待发货","waybill":""}'

# 发货后补单号（App 不上报快递公司也可以，自动识别）
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","order_type":"实物快递","waybill":"YT1234567890123","item_name":"金龙鱼400ml玉米胚芽油","order_no":"7196","order_status":"已发货"}'

# 虚拟卡券（同一接口，waybill 留空）
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","order_type":"虚拟卡券","item_name":"京东E卡100元","order_no":"8321","order_status":"已发放","cost":"100000积分","card_brand":"京东E卡","card_face_value":"100元","card_no":"JD20261230001","card_pin":"PIN1234","amount_fen":10000,"device_id":"5869d6cc"}'

# 同单号不同快递公司（两条独立记录，不会互相覆盖）
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","waybill":"1234567890123","company_name":"圆通速递","item_name":"A"}'
curl -s -X POST http://192.168.1.100:8099/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_替换成你在网页生成的上报Key' \
  -d '{"source_app":"柴米油盐百科","waybill":"1234567890123","company_name":"中通快递","item_name":"B"}'
```

## 6. 字段来源映射（柴米助手兑换记录 `ExchangeRecordItem`）

| 上报字段 | 官方接口字段 |
|---|---|
| `order_no` | `exchange_no`（兑换单号；无单号时是去重键） |
| `item_name` | `product_name` |
| `order_status` | `status_name` |
| `order_time` | `created_at` |
| `cost` | `amount_credits` + `"积分"` |
| `order_type` / `delivery_method` | `product_type` / `exchange_type_name`（实物 or 卡券） |
| `card_no` / `card_pin` / `card_validity` | 若在 `description` / `product_from` 文本里则解析出来 |
| `waybill` | 兑换详情里的物流单号；**未发货时为空，别硬填**，直接留空上报即可 |

**建议必带**：`source_app`、`source_account`、`order_no`、`item_name`、`order_status`、`cost`、`device_id`；
实物已发货再加 `waybill` + 收货信息（`company_name` 可留空）；卡券再加 `card_brand`、`card_face_value`、`card_no`、`card_pin`。

## 7. 查询额度与节流（省额度）

快递100 免 Key 公开额度每天很少，已内置以下省额度规则：

| 规则 | 说明 |
|---|---|
| 重复上报不重复查 | 同一单号 30 分钟内（`KUAIDI_TRACK_TTL_MIN`）再次上报，直接用已有轨迹；要强制查传 `"force_track": true` |
| 已签收 / 拒签不再查 | 上报或页面刷新都不会再调上游；确需复查 `POST /api/packages/{id}/refresh?force=true` |
| 刷新走缓存 | 30 分钟内刷新直接返回本地结果 |
| 失败也计窗口 | 查询失败后 30 分钟内不反复重试，且失败不覆盖已有轨迹 |
| 卡券 / 未发货不查 | 无单号记录不触发物流查询 |

**推荐配置「快递100 个人版 Key」**（网页「查询设置」标签页填写，保存即生效，不用重启）：

1. 微信搜索「快递100」小程序 → 我的 → **API KEY** → 申请
2. 把 Key 粘到网页「查询设置」→ 保存
3. 免费额度 **100 次/天、每分钟 10 次**，个人可办

查询源优先级：
1. **YYB 微信通道**（需在环境变量配置 `KUAIDI_YYB_SERVER` 与 `KUAIDI_YYB_REFS`，留空即关闭）：走的是微信小程序「快递100」（appid `wx6885acbedba59c14`）的查询接口，通过 YYB 用指定微信号取 wx.login code → 快递100 小程序 `silenceAuth` → `p.kuaidi100.com/rss/weixin/query.do`，多个微信账号轮询，免费。**前提：YYB 中每个 ref 对应的微信号必须已注册/打开过「快递100」小程序**，否则 `silenceAuth` 失败；加密单号（中通/顺丰）需收件人手机后 4 位（上报带 `receiver_phone` 或 `phone_tail` 自动带上）。YYB 不可用时自动回落下级。最小可运行示例见 [`docs/查快递_最小示例.py`](查快递_最小示例.py)。
2. 个人版 Key（`p.kuaidi100.com/skill/api/trackShipment`，`X-API-Key`）
3. 开放平台 Key（`api.kuaidi100.com/stdio/*`）→ 免 Key 公开额度

状态口径：不再显示「已完成」，统一为真实状态 —— 已签收 / 待签收（派送中）/ 待取件 / 待发货 / 运输中（待揽收·已揽收·清关中·退回中）/ 已拒签 / 已发放（卡券）。列表 `state` 筛选支持 `pending|moving|delivering|pickup|signed|rejected|card`。

列表筛选：`GET /api/packages?state=&kind=` —— `state=all`（默认）不显示已签收的实物，卡券只显示近 2 天的记录；`state=signed` 单选已签收仍能看到已签收实物；`kind=all|physical|card` 区分实物包裹与虚拟卡券（卡券下 `state=pending`=待发放、`state=signed`=已发放）。概览 `summary` 中 `physical` 为实物包裹数、`card` 为近 2 天卡券数，`total` 仍为全部记录数。
