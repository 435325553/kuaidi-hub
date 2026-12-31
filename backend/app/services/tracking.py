# -*- coding: utf-8 -*-
"""
物流查询核心（从旧版 core.py 抽离，去除全局状态）。
- 单号识别 / 承运商前缀推断
- 查询源（按优先级）：
  1. 快递100 个人版 API（p.kuaidi100.com/skill/api/trackShipment，X-API-Key 头，100 次/天，网页「查询设置」填写）
  2. 快递100 stdio 公开接口（api.kuaidi100.com/stdio/queryTrace，免 key 每日少量额度 / 开放平台 Key 正式额度）
- 状态推断 / 取件码 / 预计到货
"""
import re
import time

import httpx

from ..config import settings
from . import wxapp_track

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

COM_NAMES = {
    "shunfeng": "顺丰速运", "yuantong": "圆通速递", "zhongtong": "中通快递",
    "yunda": "韵达快递", "shentong": "申通快递", "jtexpress": "极兔速递",
    "jd": "京东物流", "ems": "EMS", "youzhengguonei": "邮政快递包裹",
    "debangwuliu": "德邦快递", "huitongkuaidi": "百世快递", "zhaijisong": "宅急送",
    "tiantian": "天天快递", "quanfengkuaidi": "全峰快递", "youshuwuliu": "优速快递",
    "fengwang": "丰网速运", "suning": "苏宁物流", "danniao": "丹鸟",
    "cainiao": "菜鸟速递", "zhongyouwuliu": "中邮物流", "wanxiangwuliu": "万象物流",
}

COMPANY_BY_PREFIX = [
    (r"^SF[0-9]{12,15}$", "shunfeng"),
    (r"^YT[0-9]{10,16}$", "yuantong"),
    (r"^(75|76|78|68|73)[0-9]{10,13}$", "zhongtong"),
    (r"^(43|46)[0-9]{11,13}$", "yunda"),
    (r"^(77|88|66)[0-9]{10,14}$", "shentong"),
    (r"^JT[0-9]{10,16}$", "jtexpress"),
    (r"^JD[0-9A-Z]{10,18}$", "jd"),
    (r"^E[0-9A-Z]{10,16}$", "ems"),
    (r"^DP[0-9A-Z]{10,16}$", "debangwuliu"),
    (r"^[0-9]{12,14}$", "youzhengguonei"),
]

WAYBILL_RE = re.compile(r"[A-Za-z]{2,4}[0-9]{9,16}|[0-9]{10,16}")
KNOWN_PREFIX = (
    "SF", "YT", "YTO", "JT", "JD", "DP", "EMS", "E", "YD", "STO", "ZTO",
    "DBL", "CN", "UC", "TS", "ZJS", "QF", "TT", "YZ", "SU", "FW", "DN",
)
NOISE_PREFIX = ("TB", "PM", "ORD", "2024", "2025", "2026", "2019", "2020")

# 状态码：0 待揽收 1 已揽收 2 运输中 3 已签收 4 退回中 5 待签收（派送中） 8 清关中 9 已拒签 10 待取件
STATE_TEXT = {
    0: "待揽收", 1: "已揽收", 2: "运输中", 3: "已签收", 4: "退回中",
    5: "待签收", 8: "清关中", 9: "已拒签", 10: "待取件",
}
GROUP_MOVING = {0, 1, 2, 4, 5, 8}
GROUP_PICKUP = {10}
GROUP_DONE = {3, 9}
GROUP_SIGNED = {3}
GROUP_REJECTED = {9}
GROUP_DELIVERING = {5}
GROUP_TRANSIT = {0, 1, 2, 4, 8}
# 「已完成 / 已送达 / 已收货 / 派送中」这类笼统或内部状态统一规整成用户看得懂的状态
_SIGNED_WORDS = ("已完成", "已送达", "已收货", "已签收", "已签收完毕")
_DELIVERING_WORDS = ("派送中", "派件中", "正在派送", "派件", "待签收")
# 待取件/驿站代收相关文案：优先于「签收」判断，避免「到驿站待签收」被误判成已签收
_PICKUP_WORDS = (
    "取件码", "取货码", "提货码", "到驿站", "已到站", "驿站", "代收点",
    "快递柜", "丰巢", "自提柜", "自提", "暂存", "投柜", "待取",
)
# 明确已取走/本人签收的文案
_PICKED_WORDS = ("已领取", "已取件", "取件成功", "已取走")
# 明确还没签收的文案
_PENDING_SIGN_WORDS = ("待签收", "等待签收", "待您签收", "未签收")
# 明确已经签收的文案（含驿站名里带出的「(已签收签收人凭取货码签收)」这类）
_EXPLICIT_SIGNED_WORDS = ("已签收", "签收成功", "签收人凭", "本人签收", "已代签收")
# 收货地址里出现这些词，说明是驿站/代收点/快递柜，货可能还在等取
PICKUP_ADDR_WORDS = ("驿站", "菜鸟驿站", "快递柜", "丰巢", "代收点", "自提", "自提柜", "云柜", "菜鸟")


# 卡券本身可保留的专属状态：待发货 / 待激活 / 已使用 / 已过期 / 已取消 等原样显示
CARD_STATUS_KEEP = (
    "待发货", "待发放", "待揽收", "已揽收", "运输中", "待签收", "待取件",
    "待激活", "已取消", "已过期", "已使用", "发放中",
)


def card_status(order_status: str = "", status_text: str = "", has_credential: bool = False) -> str:
    """虚拟卡券状态：跟随订单真实状态，不再一律写成「已发放」。

    - 已取消 / 已过期 / 已使用 / 待激活：原样保留；
    - 有卡号或卡密：说明已发到手里 → 已发放；
    - 无信息：待发货；
    - 物流签收类文案（已完成 / 已签收 / 已发货 / 已兑换 / 已发放…）：归为已发放；
    - 其余（待发货 / 运输中…）：原样显示。
    """
    raw = (order_status or "").strip() or (status_text or "").strip()
    if raw in ("已取消", "已过期", "已使用", "待激活"):
        return raw
    if has_credential:
        return "已发放"
    if not raw:
        return "待发货"
    if raw in CARD_STATUS_KEEP:
        return raw
    if any(k in raw for k in ("签收", "完成", "送达", "已收货", "已发货", "已兑换", "发放", "成功")):
        return "已发放"
    return raw[:32]


def is_card_issued(status_text: str) -> bool:
    return (status_text or "").strip() in ("已发放", "已使用", "已过期")


def normalize_status(text: str, state: int = 0) -> str:
    """把状态文案规整为真实物流状态：签收 → 已签收，派送 → 待签收，空值按 state 兜底。"""
    t = (text or "").strip()
    if not t:
        return STATE_TEXT.get(state, "")
    if any(k in t for k in _SIGNED_WORDS):
        return "已签收"
    if any(k in t for k in _DELIVERING_WORDS):
        return "待签收"
    if t == "拒签":
        return "已拒签"
    return t

def no_waybill_status(order_status: str = "", receiver_address: str = "",
                      ship_time: str = "", status_text: str = "") -> tuple[str, int]:
    """无物流单号的实物：没有轨迹可佐证，绝不能凭「已完成/已送达」当成已签收。

    说明：这类 App 的「已完成」是它自己兑换订单流程走完（积分兑换完成），
    并不代表包裹已签收；收货地址是驿站也只是收件人的取件地址，不代表包裹已到驿站。
    所以只按这些线索判定：
    - 已取消 / 拒收 / 拒签：按真实结果；
    - 订单状态明确写了「已签收 / 签收人」：才认为已签收；
    - 有发货时间：已发货（在途、暂无轨迹，未签收）；
    - 其余：待发货。
    """
    os_ = (order_status or "").strip()
    st_ = (status_text or "").strip()
    if "取消" in os_:
        return "已取消", 0
    if "拒收" in os_ or "拒签" in os_ or "拒收" in st_ or "拒签" in st_:
        return "已拒签", 9
    if "已签收" in os_ or "签收人" in os_:
        return "已签收", 3
    # 注意「待发货」也含「发货」二字，必须先排除“待…”类状态
    if any(k in os_ for k in ("待发货", "待揽收", "待取", "待处理", "待出库")):
        return "待发货", 0
    if (ship_time or "").strip():
        return "已发货", 1
    if "发货" in os_ or "运输" in os_ or "派送" in os_ or "在途" in os_ or "发出" in os_:
        return "已发货", 1
    return "待发货", 0


PICKUP_RE = re.compile(r"(取件码|提货码|取货码|密码)[：: ]*([0-9A-Za-z\-—－]{2,12})")
ETA_RE = re.compile(r"(预计[^，。；\n]{0,18})")


def guess_company(code: str) -> str:
    code = (code or "").strip().upper()
    for pat, com in COMPANY_BY_PREFIX:
        if re.match(pat, code):
            return com
    return ""


def extract_waybills(text: str) -> list[str]:
    """从任意文本（短信 / 页面 / 聊天记录）提取疑似运单号，去重并过滤明显干扰。"""
    found: list[str] = []
    for m in WAYBILL_RE.findall(text or ""):
        w = m.upper()
        if not (10 <= len(w) <= 17):
            continue
        if w.startswith(NOISE_PREFIX):
            continue
        if w.isdigit():
            if not (10 <= len(w) <= 16):
                continue
        else:
            if not any(w.startswith(p) for p in KNOWN_PREFIX):
                continue
            if re.match(r"^[A-Z]{2,4}0{8,}$", w):
                continue
        if w not in found:
            found.append(w)
    return found


def infer_state(context: str, pickup_code: str = "") -> int:
    t = context or ""
    if "拒签" in t or "拒收" in t:
        return 9
    if any(k in t for k in _PICKED_WORDS):
        return 3
    pending_sign = any(k in t for k in _PENDING_SIGN_WORDS)
    pickup_hint = bool(pickup_code) or any(k in t for k in _PICKUP_WORDS)
    if not pending_sign and any(k in t for k in _EXPLICIT_SIGNED_WORDS):
        # 驿站名里带出的「(已签收签收人凭取货码签收)」= 凭取货码签收完成，直接算已签收
        return 3
    if pending_sign or pickup_hint:
        # 明确「待签收」或已到驿站/代收点/快递柜：都还没真正签收，不能算已签收
        return 10 if pickup_hint else 5
    if "签收" in t:
        return 3
    if any(k in t for k in ("派送", "派件", "正在为您派送", "快递员")):
        return 5
    if any(k in t for k in ("揽收", "已收件", "已揽件", "已发出")):
        return 1
    if any(k in t for k in ("运输", "中转", "发往", "到达", "已装车", "分拨")):
        return 2
    return 0


def state_group(state: int, pickup_code: str = "") -> str:
    if state in GROUP_DONE:
        return "done"
    if state in GROUP_PICKUP or pickup_code:
        return "pickup"
    return "moving"


def eta_hint(state: int, context: str) -> str:
    m = ETA_RE.search(context or "")
    if m:
        return m.group(1).strip()
    return {
        5: "今天送达", 10: "已到驿站，可凭取件码领取", 3: "已签收", 9: "已拒签",
        2: "预计 1-2 天", 1: "已揽收，预计 2-4 天",
    }.get(state, "")


def _client() -> httpx.Client:
    # trust_env=False：不让本机失效代理影响查询
    return httpx.Client(
        timeout=settings.kuaidi100_timeout,
        headers={"User-Agent": UA, "Referer": "https://www.kuaidi100.com/"},
        trust_env=False,
        follow_redirects=True,
    )


# 快递100 公开的 stdio 查询接口（每日免费额度，返回 Markdown）。
# 注意：老的免 key 网页接口 /query 现在返回随机伪造轨迹（"小周 000-0000-0001" 之类），
# 已废弃，不能再用；真实轨迹只能走这里或官方付费 key。
STDIO_URL = "https://api.kuaidi100.com/stdio/queryTrace"

_FIELD_RE = re.compile(r"\*\*(.+?)\*\*\s*[：:]\s*(.*)")
_ROW_RE = re.compile(r"^\|\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\s*\|\s*([^|]*?)\s*\|\s*(.+?)\s*\|\s*$")

# 网页免 key 接口伪造数据的特征（"揽收员：小周 000-0000-0001" 等），命中一律丢弃
_FAKE_MARKERS = ("000-0000-0001", "0000-0000-0001", "张江营业点", "科技园营业点")

# 顺序敏感：先匹配待取件/待签收/拒签，最后才是「签收」，避免「待签收」被「签收」截胡
_STATUS_STATE = {
    "拒签": 9, "拒收": 9,
    "待取件": 10, "投柜或驿站": 10, "驿站": 10, "投柜": 10, "代收点": 10,
    "待签收": 5,
    "已签收": 3, "投柜或站签收": 3, "签收": 3,
    "派件": 5, "派送": 5,
    "揽收": 1, "已揽收": 1, "已收件": 1,
    "干线": 2, "在途": 2, "运输": 2, "中转": 2,
}


def _looks_fake(text: str) -> bool:
    return any(m in (text or "") for m in _FAKE_MARKERS)


def _parse_stdio(md: str) -> dict | None:
    """解析 stdio/queryTrace 返回的 Markdown 为统一 payload。"""
    company_name = status_label = ""
    rows: list[tuple[str, str, str]] = []
    for raw in (md or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _ROW_RE.match(line)
        if m:
            rows.append((m.group(1), m.group(2), m.group(3)))
            continue
        fm = _FIELD_RE.search(line.lstrip("- ").strip())
        if fm:
            k, v = fm.group(1).strip(), fm.group(2).strip()
            if "快递公司" in k:
                company_name = v
            elif "物流状态" in k:
                status_label = v
    if not rows:
        return None
    events = [{"context": ctx, "time": t} for t, _st, ctx in rows]
    if _looks_fake("\n".join(e["context"] for e in events)):
        return None
    latest_time, latest_status, latest_ctx = rows[0]
    alltext = "\n".join(e["context"] for e in events[:6])
    m = PICKUP_RE.search(alltext)
    pickup = m.group(2) if m else ""
    state = infer_state(latest_ctx, pickup)
    if state == 0:
        for k, v in _STATUS_STATE.items():
            if k in (latest_status or ""):
                state = v
                break
        else:
            state = _STATUS_STATE.get(status_label, 0)
    code = ""
    for c, n in COM_NAMES.items():
        if n == company_name:
            code = c
            break
    return {
        "state": state,
        "status_text": STATE_TEXT.get(state, "在途"),
        "latest_context": latest_ctx,
        "latest_time": latest_time,
        "pickup_code": pickup,
        "eta": eta_hint(state, latest_ctx),
        "company_code": code,
        "company_name": company_name or COM_NAMES.get(code, ""),
        "events": events,
    }


def _query_stdio(waybill: str, phone_tail: str = "") -> tuple[bool, dict]:
    key = (settings.kuaidi100_key or "").strip() or "null"
    tail = re.sub(r"\D", "", phone_tail or "")[-4:]
    params = {"key": key, "kuaidiNum": waybill}
    if tail:
        params["phone"] = tail
    try:
        with _client() as cli:
            r = cli.get(STDIO_URL, params=params)
            text = r.text
    except Exception as e:  # 网络异常交给上层重试/报错
        return False, {"error": f"查询失败: {e}"}
    if _looks_fake(text):
        return False, {"error": "数据源返回伪造轨迹，已丢弃"}
    payload = _parse_stdio(text)
    if payload:
        return True, payload
    # 没有解析出轨迹行：把接口返回的错误/额度提示透出
    msg = "暂无轨迹"
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("|"):
            msg = s[:120]
            break
    return False, {"error": msg}


# 快递100 个人版 API（微信小程序「快递100」→ 我的 → API KEY 申请，100 次/天，每分钟 10 次）
USER_API_URL = "https://p.kuaidi100.com/skill/api/trackShipment"

# 个人版 state（快递100 标准码）-> 本项目 state
_USER_STATE_MAP = {
    0: 2, 1: 1, 2: 2, 3: 3, 4: 9, 5: 5, 6: 4, 7: 2,
    8: 2, 9: 9, 10: 10, 11: 2, 12: 2, 13: 2, 14: 9,
}


def _parse_user_api(d: dict) -> dict | None:
    """解析个人版 trackShipment 返回的 JSON 为统一 payload。"""
    if not isinstance(d, dict):
        return None
    data = d.get("data") or {}
    rows = data.get("data") or []
    events: list[dict] = []
    for r in rows:
        ctx = (r.get("context") or "").strip()
        if ctx:
            events.append({"context": ctx, "time": r.get("time") or ""})
    if not events:
        return None
    if _looks_fake("\n".join(e["context"] for e in events)):
        return None
    com = (data.get("com") or "").strip()
    latest = events[0]
    alltext = "\n".join(e["context"] for e in events[:6])
    m = PICKUP_RE.search(alltext)
    pickup = m.group(2) if m else ""
    state = infer_state(latest["context"], pickup)
    if state == 0:
        try:
            state = _USER_STATE_MAP.get(int(str(data.get("state", "")).strip()), 0)
        except ValueError:
            state = 0
    return {
        "state": state,
        "status_text": STATE_TEXT.get(state, "在途"),
        "latest_context": latest["context"],
        "latest_time": latest["time"],
        "pickup_code": pickup,
        "eta": eta_hint(state, latest["context"]),
        "company_code": com,
        "company_name": COM_NAMES.get(com, ""),
        "events": events,
    }


def _query_user_api(waybill: str, company_code: str = "") -> tuple[bool, dict]:
    key = (settings.kuaidi100_user_key or "").strip()
    if not key:
        return False, {"error": "未配置个人版 Key"}
    form = {"orderNum": waybill}
    if company_code:
        form["com"] = company_code
    try:
        with _client() as cli:
            r = cli.post(USER_API_URL, data=form, headers={"X-API-Key": key})
    except Exception as e:
        return False, {"error": f"查询失败: {e}"}
    if r.status_code == 401:
        return False, {"error": "个人版 Key 无效或已过期，请到「查询设置」重新填写"}
    if r.status_code == 429:
        return False, {"error": "个人版 Key 额度已用完（100 次/天，每分钟 10 次），请稍后再试或更换 Key"}
    try:
        d = r.json()
    except Exception:
        return False, {"error": f"返回异常（HTTP {r.status_code}）"}
    if d.get("status") != 200:
        return False, {"error": d.get("message") or f"查询失败（{d.get('status')}）"}
    payload = _parse_user_api(d)
    if payload:
        return True, payload
    return False, {"error": "暂无轨迹"}


# 只有这些关键字代表网络/临时异常，值得重试一次；其余（暂无轨迹/额度/Key 无效/伪造）重试无意义
_RETRYABLE_HINTS = ("查询失败", "超时", "timeout", "timed out", "连接", "Connection", "网络", "暂时")


def _is_retryable(err: str) -> bool:
    e = err or ""
    return any(k in e for k in _RETRYABLE_HINTS)


def resolve_waybill(waybill: str, phone_tail: str = "", company_code: str = "") -> tuple[bool, dict]:
    """查物流轨迹（按优先级）：
    1. YYB 微信小程序通道（3 个微信账号轮询，免费）
    2. 快递100 个人版 Key（100 次/天）
    3. 快递100 stdio 公开接口
    """
    yyb_err = ""
    if (getattr(settings, "yyb_refs", "") or "").strip():
        ok, payload = wxapp_track.query(waybill, phone_tail, company_code)
        if ok:
            return True, payload
        if payload.get("final"):
            return False, payload  # 408 等确定性无结果，不浪费其它额度
        yyb_err = str(payload.get("error") or "")

    if (settings.kuaidi100_user_key or "").strip():
        ok, payload = _query_user_api(waybill, company_code)
        if ok:
            return True, payload
        err = str(payload.get("error") or "")
        # 只有网络/临时异常才重试一次；额度用完、Key 失效、「暂无轨迹」这类结果确定，重试纯属白耗额度
        if _is_retryable(err):
            ok2, payload2 = _query_user_api(waybill, company_code)
            if ok2:
                return True, payload2
            if yyb_err and not payload2.get("error"):
                payload2["error"] = yyb_err
            return False, payload2
        if yyb_err and not err:
            payload["error"] = yyb_err
        return False, payload
    last_err: dict = {"error": "暂无轨迹"}
    for attempt in range(2):
        ok, payload = _query_stdio(waybill, phone_tail)
        if ok:
            return True, payload
        last_err = payload
        # 非临时错误（暂无轨迹 / 额度 / 伪造数据）不重试，省免费额度
        if attempt == 0 and _is_retryable(str(payload.get("error") or "")):
            time.sleep(0.5)
            continue
        break
    if yyb_err and not last_err.get("error"):
        last_err["error"] = yyb_err
    return False, last_err
