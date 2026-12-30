# -*- coding: utf-8 -*-
"""虚拟卡券状态跟随真实订单状态：待发货不再被硬写成「已发放」。"""
from app.services import tracking


def test_card_status_follows_order_status():
    assert tracking.card_status("待发货") == "待发货"
    assert tracking.card_status("已取消") == "已取消"
    assert tracking.card_status("待激活") == "待激活"
    assert tracking.card_status("已完成") == "已发放"
    assert tracking.card_status("已签收") == "已发放"
    assert tracking.card_status("已发货") == "已发放"
    assert tracking.card_status("已发放") == "已发放"
    assert tracking.card_status("", "", has_credential=True) == "已发放"
    assert tracking.card_status("", "") == "待发货"


def test_report_card_pending_matches_order_status(client, new_user):
    headers, _, _ = new_user()
    payload = {
        "source_app": "柴米油盐百科", "order_type": "虚拟卡券", "item_name": "京东E卡10元面值",
        "order_no": "8508", "order_status": "待发货", "card_brand": "京东E卡", "card_face_value": "10元",
    }
    p1 = client.post("/api/packages/report", json=payload, headers=headers).json()["package"]
    assert p1["status_text"] == "待发货" and p1["order_status"] == "待发货"
    assert p1["group"] == "moving"
    # 第二次补了卡密 → 已发放
    p2 = client.post("/api/packages/report", json={**payload, "card_pin": "PIN-0001"}, headers=headers).json()["package"]
    assert p2["id"] == p1["id"]
    assert p2["status_text"] == "已发放" and p2["order_status"] == "已发放"
    assert p2["group"] == "done"


def test_report_card_done_maps_to_issued(client, new_user):
    headers, _, _ = new_user()
    r = client.post("/api/packages/report", json={
        "source_app": "柴米油盐百科", "order_type": "虚拟卡券", "order_no": "8509",
        "order_status": "已完成", "item_name": "京东E卡20元面值",
    }, headers=headers)
    p = r.json()["package"]
    assert p["status_text"] == "已发放" and p["order_status"] == "已发放"
