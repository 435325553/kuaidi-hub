# -*- coding: utf-8 -*-
"""YYB 微信小程序查快递通道：解析、账号轮询、解析优先级、状态文案归一。"""
import pytest

from app.config import settings
from app.services import tracking, wxapp_track


def _sample(status="200", ischeck="0", state=5, ctx="您好，快件已到达[菜鸟驿站](示例店)，请及时取件，取件码 5-2-1024", st="投柜或驿站"):
    return {
        "status": status, "message": "ok", "ischeck": ischeck, "com": "yuantong",
        "nu": "YT1234567890123", "state": state,
        "data": [
            {"time": "2026-12-30 18:27:37", "context": ctx, "status": st},
            {"time": "2026-12-28 17:52:41", "context": "您的快件在【河北省保定市】已揽收", "status": "揽收"},
        ],
    }


def test_parse_wxapp_pickup_state():
    p = wxapp_track.parse_wxapp(_sample(), "yuantong")
    assert p is not None
    assert p["state"] == 10 and p["status_text"] == "待取件"
    assert p["pickup_code"] == "5-2-1024"
    assert p["company_code"] == "yuantong" and p["company_name"] == "圆通速递"
    assert len(p["events"]) == 2 and p["events"][0]["time"] == "2026-12-30 18:27:37"
    assert p["provider"] == "wxapp"


def test_parse_wxapp_signed():
    p = wxapp_track.parse_wxapp(_sample(ischeck="1", ctx="您的快件已签收，签收人：本人", st="投柜或站签收"), "yuantong")
    assert p is not None and p["state"] == 3 and p["status_text"] == "已签收"


def test_parse_wxapp_408_or_empty():
    assert wxapp_track.parse_wxapp({"status": "408", "message": "查询无结果", "data": []}) is None
    assert wxapp_track.parse_wxapp({**_sample(), "data": []}) is None


def test_accounts_round_robin(monkeypatch):
    monkeypatch.setattr(settings, "yyb_refs", "9,5,2")
    wxapp_track._rr_index = 0
    assert wxapp_track._pick_order()[0] == "9"
    assert wxapp_track._pick_order()[0] == "5"
    assert wxapp_track._pick_order()[0] == "2"
    assert wxapp_track._pick_order()[0] == "9"


def test_resolve_prefers_wxapp(monkeypatch):
    """YYB 通道成功时直接返回，不再消耗个人版 Key / stdio。"""
    monkeypatch.setattr(settings, "yyb_refs", "9,5,2")
    monkeypatch.setattr(settings, "kuaidi100_user_key", "uk-test")
    calls = {"key": 0}

    def fake_wx(waybill, phone_tail="", company_code=""):
        return True, {"state": 5, "status_text": "待签收", "latest_context": "派送中",
                      "latest_time": "2026-12-30 15:00:00", "pickup_code": "", "eta": "",
                      "company_code": "yuantong", "company_name": "圆通速递", "events": []}

    def fake_user(*a, **k):
        calls["key"] += 1
        return False, {"error": "should not be called"}

    monkeypatch.setattr(wxapp_track, "query", fake_wx)
    monkeypatch.setattr(tracking, "_query_user_api", fake_user)
    ok, p = tracking.resolve_waybill("YT1234567890123", "8170")
    assert ok and p["status_text"] == "待签收" and calls["key"] == 0


def test_resolve_wxapp_final_does_not_fallback(monkeypatch):
    """408（如缺手机后四位）是确定性无结果，不回落消耗其它额度。"""
    monkeypatch.setattr(settings, "yyb_refs", "9,5,2")
    monkeypatch.setattr(settings, "kuaidi100_user_key", "uk-test")
    called = {"key": 0}

    def fake_wx(*a, **k):
        return False, {"error": "查询无结果", "final": True}

    def fake_user(*a, **k):
        called["key"] += 1
        return True, {"state": 3}

    monkeypatch.setattr(wxapp_track, "query", fake_wx)
    monkeypatch.setattr(tracking, "_query_user_api", fake_user)
    ok, p = tracking.resolve_waybill("79223593174623")
    assert not ok and "查询无结果" in p["error"] and called["key"] == 0


def test_normalize_status():
    assert tracking.normalize_status("已完成") == "已签收"
    assert tracking.normalize_status("已送达") == "已签收"
    assert tracking.normalize_status("派送中") == "待签收"
    assert tracking.normalize_status("拒签") == "已拒签"
    assert tracking.normalize_status("已发货") == "已发货"
    assert tracking.normalize_status("", 3) == "已签收"
    assert tracking.normalize_status("", 5) == "待签收"
    assert tracking.STATE_TEXT[5] == "待签收" and tracking.STATE_TEXT[9] == "已拒签"


def test_parse_wxapp_station_not_signed_even_if_ischeck():
    """驿站代收/待签收：即使 ischeck=1 也不能显示已签收。"""
    ctx = "【代收点】您的快件已投递，收件人凭取件码在【XX驿站】领取"
    p = wxapp_track.parse_wxapp(_sample(ischeck="1", state=3, ctx=ctx, st="签收"), "yunda")
    assert p is not None and p["state"] == 10 and p["status_text"] == "待取件"
    p2 = wxapp_track.parse_wxapp(_sample(ischeck="1", state=3, ctx="快件已到达XX驿站，待签收", st="签收"), "yunda")
    assert p2 is not None and p2["state"] == 10 and p2["status_text"] == "待取件"


def test_infer_state_prefers_pickup_over_signed_word():
    assert tracking.infer_state("您的快件已到达驿站，待签收") == 10
    assert tracking.infer_state("快件已到达网点，等待签收") == 5
    assert tracking.infer_state("快件已领取，收件人在菜鸟驿站取件") == 3
    assert tracking.infer_state("您的快件已签收，签收人：本人") == 3


def test_station_name_with_signed_parenthetical_is_signed():
    """驿站名带出「(已签收签收人凭取货码签收)」= 已凭码签收，不能还显示待取件。"""
    ctx = "【代收点】您的快件已投递，收件人凭取件码在【XX社区63号店(已签收签收人凭取货码签收)】领取"
    assert tracking.infer_state(ctx) == 3
    p = wxapp_track.parse_wxapp(_sample(ischeck="1", state=3, ctx=ctx, st="签收"), "yunda")
    assert p is not None and p["state"] == 3 and p["status_text"] == "已签收"
    assert tracking.infer_state("已到驿站，可凭取件码领取") == 10
