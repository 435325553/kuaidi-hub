# -*- coding: utf-8 -*-
"""快递100 微信小程序查快递通道（经 YYB 取 wx.login code，多微信账号轮询）。

链路（2026-12-30 抓包验证）：
  1. YYB  POST /wxapp/getCode {ref, app_id} -> wx.login code
  2. GET  https://sso.kuaidi100.com/xcx/silenceAuth -> openid/unionid/token/ssotoken/authtoken/logintoken
  3. POST https://www.kuaidi100.com/autonumber/autoComNum -> auto[0].comCode
  4. GET  https://p.kuaidi100.com/rss/weixin/query.do?token=<authtoken>&com=&num=&phone=<收件人后4位>
     -> status=="200" 且 data 非空才算查到；408 多为缺 phone 或单号无轨迹。

3 个微信账号（YYB ref）每次查询轮换使用，某个账号取码/登录/查询异常自动换下一个。
返回值与 tracking.resolve_waybill 的统一 payload 对齐。
"""
import re
import threading

import httpx

from ..config import settings

APP_ID = "wx6885acbedba59c14"
WX_VERSION = "1064"
UA = (
    "Mozilla/5.0 (Linux; Android 16; RMX3700 Build/BP2A.250605.015; wv) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/107.0.5304.141 "
    "Mobile Safari/537.36 XWEB/5075 MMWEBSDK/20230604 MicroMessenger/8.0.80.52(0x28005034) "
    "MiniProgramEnv/android NetType/WIFI Language/zh_CN"
)
REFERER = f"https://servicewechat.com/{APP_ID}/{WX_VERSION}/page-frame.html"

SILENCE_URL = "https://sso.kuaidi100.com/xcx/silenceAuth"
AUTO_URL = "https://www.kuaidi100.com/autonumber/autoComNum"
QUERY_URL = "https://p.kuaidi100.com/rss/weixin/query.do"

_lock = threading.Lock()
_rr_index = 0

# 小程序 query.do 返回的 state 码 -> 本项目 state（仅作推断兜底）
_WX_STATE_MAP = {
    0: 0, 1: 1, 2: 2, 3: 3, 4: 9, 5: 5, 6: 4, 7: 2,
    8: 2, 9: 9, 10: 10, 11: 2, 12: 2, 13: 2, 14: 9,
}


def accounts() -> list[str]:
    """YYB 账号 ref 列表（环境变量 KUAIDI_YYB_REFS，逗号分隔；空 = 关闭该通道）。"""
    raw = (getattr(settings, "yyb_refs", "") or "").replace("，", ",")
    return [r.strip() for r in raw.split(",") if r.strip()]


def _pick_order() -> list[str]:
    """轮询起点：每次查询换下一个微信账号，保证 3 个号均匀分摊。"""
    global _rr_index
    refs = accounts()
    if not refs:
        return []
    with _lock:
        start = _rr_index % len(refs)
        _rr_index += 1
    return refs[start:] + refs[:start]


def _server() -> str:
    return (getattr(settings, "yyb_server", "") or "http://192.168.1.100:8000").rstrip("/")


def _common(ctx: dict, visit: str) -> dict:
    return {
        "openid": ctx.get("openid", ""),
        "unionid": ctx.get("unionid", ""),
        "token": ctx.get("token", ""),
        "ssotoken": ctx.get("ssotoken") or ctx.get("token", ""),
        "logintoken": ctx.get("logintoken", ""),
        "platform": "WEIXINAPP",
        "appId": APP_ID,
        "apiversion": "28",
        "visitPath": visit,
    }


def _login(cli: httpx.Client, ref: str) -> dict:
    """YYB 取 code -> silenceAuth 换 token 全家桶。异常交给调用方换号。"""
    r = cli.post(_server() + "/wxapp/getCode", json={"ref": str(ref), "app_id": APP_ID})
    r.raise_for_status()
    j = r.json()
    if str(j.get("code")) not in ("0", "200"):
        raise RuntimeError(f"YYB 取码失败：{j.get('msg') or j}")
    code = (((j.get("data") or {}).get("result") or {}).get("code") or "").strip()
    if not code:
        raise RuntimeError("YYB 未返回 code")
    params = {
        "code": code, "anonymousCode": "", "openid": "", "unionid": "",
        "token": "", "ssotoken": "", "logintoken": "",
        "platform": "WEIXINAPP", "appId": APP_ID, "apiversion": "28",
        "visitPath": "pages/index/index",
    }
    r = cli.get(SILENCE_URL, params=params, headers={"User-Agent": UA, "Referer": REFERER})
    r.raise_for_status()
    data = (r.json() or {}).get("data") or {}
    if not data.get("authtoken") or not data.get("openid"):
        raise RuntimeError("silenceAuth 登录失败")
    return data


def _auto_company(cli: httpx.Client, ctx: dict, num: str) -> str:
    form = {"text": num}
    form.update(_common(ctx, "pages/index/index"))
    r = cli.post(AUTO_URL, data=form, headers={"User-Agent": UA, "Referer": REFERER})
    r.raise_for_status()
    auto = (r.json() or {}).get("auto") or []
    return str((auto[0] or {}).get("comCode") or "") if auto else ""


def parse_wxapp(obj: dict, com: str = "") -> dict | None:
    """解析小程序 query.do 的 JSON 为统一 payload。"""
    from . import tracking  # 延迟导入，避免循环依赖

    if not isinstance(obj, dict):
        return None
    if str(obj.get("status")) != "200":
        return None
    rows = obj.get("data") or []
    events: list[dict] = []
    for it in rows:
        if not isinstance(it, dict):
            continue
        ctx = (it.get("context") or "").strip()
        if not ctx:
            continue
        t = (it.get("time") or it.get("ftime") or "").strip()
        events.append({"context": ctx, "time": t})
    if not events:
        return None
    # 接口本身按时间倒序返回；这里统一按时间字符串倒序，保证 events[0] 是最新节点
    if all(e["time"] for e in events):
        events.sort(key=lambda e: e["time"], reverse=True)
    if tracking._looks_fake("\n".join(e["context"] for e in events)):
        return None

    latest = events[0]
    alltext = "\n".join(e["context"] for e in events[:6])
    m = tracking.PICKUP_RE.search(alltext)
    pickup = m.group(2) if m else ""
    state = tracking.infer_state(latest["context"], pickup)
    # ischeck=1 在部分快递公司会把「驿站/快递柜代收」也算签收：
    # 明确是待取件/待签收时不能用 ischeck 覆盖成已签收
    if (
        state not in (3, 9, 10, 5)
        and str(obj.get("ischeck", "")) in ("1", "True", "true")
        and not any(k in latest["context"] for k in tracking._PICKUP_WORDS + tracking._PENDING_SIGN_WORDS)
    ):
        state = 3  # 已签收
    if state == 0:
        st = str((rows[0] or {}).get("status") or "")
        for k, v in tracking._STATUS_STATE.items():
            if k in st:
                state = v
                break
        else:
            try:
                state = _WX_STATE_MAP.get(int(str(obj.get("state", "")).strip()), 0)
            except ValueError:
                state = 0

    company_code = (com or obj.get("com") or "").strip()
    return {
        "state": state,
        "status_text": tracking.STATE_TEXT.get(state, "在途"),
        "latest_context": latest["context"],
        "latest_time": latest["time"],
        "pickup_code": pickup,
        "eta": tracking.eta_hint(state, latest["context"]),
        "company_code": company_code,
        "company_name": tracking.COM_NAMES.get(company_code, ""),
        "events": events,
        "provider": "wxapp",
    }


def query(waybill: str, phone_tail: str = "", company_code: str = "") -> tuple[bool, dict]:
    """用 YYB 微信账号轮流查快递。

    返回 (ok, payload)。失败时 payload 里：
      final=True  确定查不到（如 408），上层不必再回落其它查询源
      fallback=True 通道不可用/账号全失败，上层可回落个人版 Key / stdio
    """
    refs = _pick_order()
    if not refs:
        return False, {"error": "未配置 YYB 微信账号", "fallback": True}
    num = (waybill or "").strip().upper()
    tail = re.sub(r"\D", "", phone_tail or "")[-4:]
    last_err = ""
    timeout = max(float(getattr(settings, "kuaidi100_timeout", 15) or 15), 30.0)

    # 每次查询最多尝试 2 个账号，避免全部不可用时拖太久
    with httpx.Client(timeout=timeout, trust_env=False, follow_redirects=True) as cli:
        for ref in refs[:2]:
            try:
                ctx = _login(cli, ref)
                com = (company_code or "").strip() or _auto_company(cli, ctx, num)
                if not com:
                    last_err = "快递公司识别失败"
                    continue
                params = _common(ctx, "pages/mapQuery/index")
                params["token"] = ctx["authtoken"]  # query 里的 token 必须是 authtoken
                params["com"] = com
                params["num"] = num
                params["authtoken"] = ctx["authtoken"]
                if tail:
                    params["phone"] = tail
                r = cli.get(QUERY_URL, params=params, headers={"User-Agent": UA, "Referer": REFERER})
                r.raise_for_status()
                obj = r.json()
            except Exception as e:  # noqa: BLE001 - 单账号异常自动换号
                last_err = f"{type(e).__name__}: {e}"[:160]
                continue

            status = str(obj.get("status") or "")
            if status == "200":
                payload = parse_wxapp(obj, com)
                if payload:
                    return True, payload
                last_err = "轨迹为空"
                continue
            if status == "408":
                msg = "查询无结果：中通/顺丰等加密单号需要填收件人手机后四位；也可能是单号暂无轨迹"
                return False, {"error": msg, "final": True}
            last_err = str(obj.get("message") or f"查询失败（status={status}）")[:120]
            # 其余情况（token 失效、账号异常等）换下一个微信账号重试

    return False, {"error": last_err or "YYB 微信通道查询失败", "fallback": True}
