# 快递管家（kuaidi-hub）

把分散在各平台兑换记录、短信、卡券里的快递/订单汇总到一个列表：上报 → 自动识别快递公司 → 拉取物流轨迹 → 永久留存，并支持虚拟卡券与实物包裹统一管理。

**技术栈**：React 18 + TypeScript + Vite 前端 / FastAPI + SQLAlchemy 2.0 后端 / SQLite（WAL）/ 单端口托管 / Docker 部署 / Android WebView 壳。

---

## 功能特性

- **单密码登录**：设置 `KUAIDI_AUTH_PASSWORD` 即开启，网页输入密码进入（30 天免登）；顶栏可修改密码（bcrypt 存库）。不设置则进入免登录单用户模式。
- **上报 Key**：在网页「上报 Key」页生成 `kd_` 开头的 Key（库里只存 SHA-256，明文仅展示一次），供脚本通过请求头 `X-Api-Key` 免登录上报。
- **统一上报接口** `POST /api/packages/report`：实物包裹与虚拟卡券同一套模板、一次上报；未发货可先占位（`source_app` + `order_no`），有单号后补报自动合并。
- **多字段去重**：按 `公司|单号`、`?|单号`（无公司时查轨迹后识别公司再合并）、`PEND:app|order_no`（未发货占位）、`CARD:app|order_no`（卡券）联合判断，避免同一单重复入库。
- **物流查询多通道**：YYB 微信小程序通道（可选，走微信小程序「快递100」的查询接口，需对应微信号已注册/打开过该小程序）→ 快递100 个人版 Key → 快递100 开放平台 Key → 公开免 Key 接口，按顺序回落；同一单号 30 分钟内重复查询走本地缓存；已签收/拒签不重复查。最小示例见 [`docs/查快递_最小示例.py`](docs/查快递_最小示例.py)。
- **状态口径统一**：待揽收 / 已揽收 / 运输中 / 待签收（派件中）/ 待取件 / 已签收 / 已拒签 / 清关中 / 退回中；卡券为待发货 / 已发放 / 已使用 / 已过期 / 已取消。不再出现笼统的「已完成」。
- **列表筛选**：
  - 类型筛选：全部 / 实物包裹 / 虚拟卡券；
  - 「全部」默认不展示已签收的实物，单选「已签收」仍可查看；
  - 虚拟卡券默认只展示最近 2 天；
  - 状态筛选：在途 / 待取件 / 已签收 / 已拒签等，搜索、分页。
- **概览统计**：包裹与卡券分开计数（概览卡片可点击切换类型）。
- **其他**：轨迹时间线详情、备注、删除、文本批量识别导入、刷新物流、导出 Excel（清单 + 轨迹）、查询设置页（配置/测试查询通道）。

---

## 目录结构

```
kuaidi-hub/
├── backend/
│   ├── app/
│   │   ├── main.py            # FastAPI 入口 + SPA 静态托管
│   │   ├── config.py          # 环境变量配置
│   │   ├── database.py        # SQLAlchemy 引擎（SQLite WAL）
│   │   ├── models.py          # 数据表模型
│   │   ├── schemas.py         # Pydantic 出入参
│   │   ├── security.py        # 密码 / JWT / 上报 Key
│   │   ├── serializers.py     # 输出与状态口径
│   │   ├── routers/           # auth / packages / keys / settings / stats / accounts
│   │   └── services/
│   │       ├── tracking.py    # 单号识别、查询源路由、状态归一
│   │       ├── wxapp_track.py # YYB 微信小程序查询通道（可选）
│   │       └── packages.py    # 落库与轨迹去重
│   ├── tests/                 # pytest 测试
│   └── requirements.txt
├── frontend/                  # React 18 + TS + Vite
├── android-app/               # Android WebView 壳工程（可选）
├── docs/API-上报.md            # 上报接口完整文档
├── scripts/                   # 移动端巡检 / NAS 部署辅助脚本
├── Dockerfile · docker-compose.yml · .env.example
```

---

## 本地运行

```bash
# 后端（Python 3.11+）
cd backend
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt   # Linux/macOS 用 .venv/bin/python
.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# 前端（Node 20+）
cd frontend
npm install
npm run dev          # http://localhost:5173，/api 代理到 8000
```

生产模式（单端口）：先 `npm run build`，后端自动托管 `frontend/dist`，访问 `http://127.0.0.1:8000/`。
接口文档：`http://127.0.0.1:8000/docs`。

```bash
# 测试（使用独立临时库，不影响 data/）
cd backend && .venv/Scripts/python.exe -m pytest -q
```

## Docker 部署

```bash
cp .env.example .env      # 至少修改 KUAIDI_JWT_SECRET；需要登录再填 KUAIDI_AUTH_PASSWORD
docker compose up -d --build     # 默认映射 8099:8000
```

数据持久化在 `./backend/data`（SQLite `kuaidi.db`，同时保存 `app_settings` 里的密码哈希与查询设置）。

## 环境变量

全部配置通过环境变量注入，见 [`.env.example`](.env.example)。常用项：

| 变量 | 说明 |
|---|---|
| `KUAIDI_JWT_SECRET` | JWT 签名密钥（必填） |
| `KUAIDI_SINGLE_USER` | `1` 免登录单用户模式（默认），`0` 启用邮箱注册/登录 |
| `KUAIDI_AUTH_PASSWORD` | 非空则开启单密码登录（初始密码）；网页改密后以库内哈希为准 |
| `KUAIDI100_KEY` / `KUAIDI100_USER_KEY` | 快递100 开放平台 / 个人版 API Key（可选） |
| `KUAIDI_TRACK_TTL_MIN` | 同一单号重复查询缓存时间（默认 30 分钟） |
| `KUAIDI_YYB_SERVER` / `KUAIDI_YYB_REFS` | YYB 微信查询通道地址与微信账号 ref 列表（留空 = 关闭）。每个 ref 对应一个已登录且**已注册/打开过微信小程序「快递100」**的微信号 |
| `KUAIDI_DATA_DIR` / `KUAIDI_DATABASE_URL` | 数据目录与数据库连接串 |

## 上报接口

完整字段、去重规则与 curl 示例见 [`docs/API-上报.md`](docs/API-上报.md)。最简示例：

```bash
curl -s -X POST http://127.0.0.1:8000/api/packages/report \
  -H 'Content-Type: application/json' \
  -H 'X-Api-Key: kd_你的上报Key' \
  -d '{"source_app":"示例App","order_type":"实物快递","waybill":"YT1234567890123","item_name":"示例商品","order_no":"1001","order_status":"已发货"}'
```

## YYB 微信小程序查询通道（可选）

该通道借用微信小程序「快递100」（`wx6885acbedba59c14`）的查询接口，不消耗快递100 开放平台额度：

1. 准备一个 YYB 服务（提供 `/wxapp/getCode {ref, app_id}` 等接口），并在其中登录微信号；
2. **对应的微信号必须已注册/打开过「快递100」小程序**（至少进入过一次，否则 `silenceAuth` 换 token 会失败）；
3. 配置环境变量 `KUAIDI_YYB_SERVER=http://<YYB地址>`、`KUAIDI_YYB_REFS=<ref1>,<ref2>`（多个账号轮询），不配置则自动跳过该通道、回落到 Key / 公开接口。

最小可运行示例（单号查询、手机后四位、按 ref 选微信号）见 [`docs/查快递_最小示例.py`](docs/查快递_最小示例.py)：

```bash
set YYB_SERVER=http://<YYB地址>
python docs/查快递_最小示例.py 1234567890123 8170 1
```

## Android 客户端

`android-app/` 为可选 WebView 壳，加载部署好的网页端，详见 [`android-app/README.md`](android-app/README.md)。

---

## 说明

- 仓库中所有示例域名、IP、手机号、单号、密码均为占位或测试数据，不代表真实环境。
- 物流查询依赖第三方物流数据服务，请自行按需申请 Key 并遵守对应服务条款。
