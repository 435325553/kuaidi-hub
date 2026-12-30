#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""快递100 查快递 · 最小可运行示例（只演示「怎么查」，不含签到/领奖）

说明：本示例走的是微信小程序「快递100」的查询接口（appid wx6885acbedba59c14），
需要先有一个已注册/打开过「快递100」小程序的微信号，并通过 YYB 服务用该微信号取 wx.login code。
YYB 里的每个 ref 对应一个已登录的微信号，因此该微信号必须已注册/使用过「快递100」小程序，否则 silenceAuth 会失败。

用法：
  python 查快递_最小示例.py 1234567890123 8170      # 单号 + 收件人手机后4位
  python 查快递_最小示例.py 1234567890123 8170 1    # 第3个参数是 YYB 账号 ref（对应一个已登录且开通过快递100小程序的微信号）
  python 查快递_最小示例.py YT1234567890123         # 不需要手机号时省略
环境变量：YYB_SERVER（必填，如 http://192.168.1.100:8000）
"""
import json
import os
import sys

import requests

APP_ID = "wx6885acbedba59c14"
UA = ("Mozilla/5.0 (Linux; Android 16; RMX3700 Build/BP2A.250605.015; wv) "
      "AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/107.0.5304.141 "
      "Mobile Safari/537.36 XWEB/5075 MMWEBSDK/20230604 MicroMessenger/8.0.80.52(0x28005034) "
      "MiniProgramEnv/android NetType/WIFI Language/zh_CN")
REFERER = "https://servicewechat.com/wx6885acbedba59c14/1064/page-frame.html"

S = requests.Session()
S.trust_env = False  # 不走系统代理


def login(ref):
    """YYB 取 wx.login code -> silenceAuth 换 token 全家桶。"""
    yyb = os.getenv("YYB_SERVER", "").rstrip("/")
    if not yyb:
        raise RuntimeError("请先设置环境变量 YYB_SERVER（YYB 服务地址）")
    r = S.post(yyb + "/wxapp/getCode", json={"ref": str(ref), "app_id": APP_ID}, timeout=20)
    code = r.json()["data"]["result"]["code"]

    params = {
        "code": code, "anonymousCode": "", "openid": "", "unionid": "",
        "token": "", "ssotoken": "", "logintoken": "",
        "platform": "WEIXINAPP", "appId": APP_ID, "apiversion": "28",
        "visitPath": "pages/index/index",
    }
    r = S.get("https://sso.kuaidi100.com/xcx/silenceAuth", params=params,
              headers={"User-Agent": UA, "Referer": REFERER}, timeout=20)
    return r.json()["data"]


def common(ctx, visit):
    """小程序通用附加参数（openid/unionid/token/ssotoken/logintoken + 固定项）。"""
    return {
        "openid": ctx["openid"], "unionid": ctx["unionid"],
        "token": ctx["token"], "ssotoken": ctx.get("ssotoken") or ctx["token"],
        "logintoken": ctx.get("logintoken", ""),
        "platform": "WEIXINAPP", "appId": APP_ID, "apiversion": "28", "visitPath": visit,
    }


def query(num, phone="", ref="1"):
    ctx = login(ref)

    # 1) 自动识别快递公司
    form = {"text": num}
    form.update(common(ctx, "pages/index/index"))
    r = S.post("https://www.kuaidi100.com/autonumber/autoComNum", data=form,
               headers={"User-Agent": UA, "Referer": REFERER}, timeout=20)
    auto = r.json().get("auto") or []
    if not auto:
        raise RuntimeError("公司识别失败: " + r.text[:200])
    com = auto[0]["comCode"]

    # 2) 查轨迹：query 里的 token 必须是 authtoken；需要手机号时加 phone=后4位
    params = common(ctx, "pages/mapQuery/index")
    params["token"] = ctx["authtoken"]   # ← 关键：覆盖成 authtoken，不是 XC6C30... 那个 token
    params["com"] = com
    params["num"] = num.upper()
    params["authtoken"] = ctx["authtoken"]
    if phone:
        params["phone"] = phone
    r = S.get("https://p.kuaidi100.com/rss/weixin/query.do", params=params,
              headers={"User-Agent": UA, "Referer": REFERER}, timeout=20)
    return com, r.json()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    num = sys.argv[1]
    phone = sys.argv[2] if len(sys.argv) > 2 else ""
    ref = sys.argv[3] if len(sys.argv) > 3 else "1"
    com, obj = query(num, phone, ref)
    data = obj.get("data") or []
    print("com=%s status=%s ischeck=%s message=%s 轨迹数=%d" %
          (com, obj.get("status"), obj.get("ischeck"), obj.get("message"), len(data)))
    if data:
        print("最新节点:", data[0].get("time"), data[0].get("status"), data[0].get("context", "")[:60])
    else:
        print("无轨迹（408 表示需要收件人手机后4位 phone 参数）")
