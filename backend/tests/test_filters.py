# -*- coding: utf-8 -*-
"""列表筛选口径：默认隐藏已签收实物、卡券仅近 2 天、类型区分实物与卡券。"""
from datetime import timedelta

from app.database import SessionLocal
from app.models import Package, utcnow
from app.services import tracking


def _track(state: int, text: str, code: str, name: str):
    return {
        "state": state, "status_text": text, "latest_context": text,
        "latest_time": "2026-12-30 10:00:00", "pickup_code": "", "eta": "",
        "company_code": code, "company_name": name, "events": [],
    }


def test_default_all_hides_signed_and_old_cards(client, new_user, monkeypatch):
    headers, _, _ = new_user()

    def fake_resolve(wb, tail="", company_code=""):
        if wb == "YT0000000000001":  # 已签收
            return True, _track(3, "已签收", "yuantong", "圆通速递")
        return True, _track(2, "运输中", "yuantong", "圆通速递")

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)

    def report(payload):
        r = client.post("/api/packages/report", json=payload, headers=headers)
        assert r.status_code == 200, r.text
        return r.json()["package"]

    signed = report({"source_app": "A", "order_no": "P1", "waybill": "YT0000000000001", "item_name": "已签收件"})
    moving = report({"source_app": "A", "order_no": "P2", "waybill": "YT0000000000002", "item_name": "在途件"})
    card_new = report({"source_app": "A", "order_type": "虚拟卡券", "order_no": "C1",
                       "item_name": "新卡券", "order_status": "待发货"})
    card_old = report({"source_app": "A", "order_type": "虚拟卡券", "order_no": "C2",
                       "item_name": "旧卡券", "order_status": "已发放"})

    # 把已签收实物和旧卡券的入库时间改成 3 天前
    old = utcnow() - timedelta(days=3)
    with SessionLocal() as db:
        for p in db.query(Package).filter(Package.id.in_([signed["id"], card_old["id"]])).all():
            p.first_seen_at = old
        db.commit()

    def names(**params):
        r = client.get("/api/packages", params={"page_size": 100, **params}, headers=headers)
        assert r.status_code == 200, r.text
        return {i["item_name"] for i in r.json()["items"]}

    # 默认「全部」：不显示已签收实物，旧卡券也不显示
    assert names(state="all") == {"在途件", "新卡券"}
    # 单选「已签收」：仍能看到已签收实物（含 3 天前的）
    assert names(state="signed") == {"已签收件"}
    # 类型筛选：实物 / 卡券分开
    assert names(state="all", kind="physical") == {"在途件"}
    assert names(state="all", kind="card") == {"新卡券"}
    # 兼容旧参数 state=card
    assert names(state="card") == {"新卡券"}
    # 卡券细分：待发放 / 已发放
    assert names(state="pending", kind="card") == {"新卡券"}
    assert names(state="signed", kind="card") == set()
    # 旧卡券即使切到已发放也不显示（超出 2 天窗口）
    assert "旧卡券" not in names(state="signed", kind="card")

    # 概览：包裹与卡券分开计数，卡券只算近 2 天
    ov = client.get("/api/overview", headers=headers).json()["summary"]
    assert ov["total"] == 4
    assert ov["physical"] == 2
    assert ov["card"] == 1
    assert ov["signed"] == 1
    assert ov["moving"] == 1


def test_shipped_but_no_waybill_not_counted_as_pending(client, new_user):
    """无单号但已发货（如 App 把运单号填成 0000）：不能算进「待发货」，应归到「运输中」。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "order_no": "8135",
        "item_name": "金龙食用油", "order_status": "已完成", "waybill": "0000",
        "ship_time": "2026-12-31 10:13:49",
        "receiver_address": "广东省深圳市南山区科技园1栋101",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] == "已发货"

    def items(state):
        r = client.get("/api/packages", params={"state": state, "page_size": 100}, headers=headers)
        return {i["order_no"] for i in r.json()["items"]}

    assert "8135" in items("moving")     # 已发货 → 运输中
    assert "8135" not in items("pending")  # 不在待发货
    assert "8135" in items("all")        # 默认全部能看到

    ov = client.get("/api/overview", headers=headers).json()["summary"]
    assert ov["pending"] == 0 and ov["moving"] == 1


def test_real_pending_still_counted(client, new_user):
    """真正未发货（无单号、无发货时间）：显示待发货，算进「待发货」。"""
    headers, _, _ = new_user()
    base = {"source_app": "A", "order_type": "实物快递", "order_no": "P9", "item_name": "x", "order_status": "待发货"}
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] == "待发货"
    def items(state):
        return {i["order_no"] for i in client.get("/api/packages", params={"state": state}, headers=headers).json()["items"]}
    assert "P9" in items("pending")
    assert "P9" not in items("moving")


def test_card_pending_summary_matches_filter(client, new_user):
    """概览「待发放卡券」与卡券待发放筛选口径一致。"""
    headers, _, _ = new_user()
    client.post("/api/packages/report", json={
        "source_app": "A", "order_type": "虚拟卡券", "order_no": "C1",
        "item_name": "京东E卡10元", "order_status": "待发货",
    }, headers=headers)
    client.post("/api/packages/report", json={
        "source_app": "A", "order_type": "虚拟卡券", "order_no": "C2",
        "item_name": "京东E卡20元", "order_status": "已发放",
        "card_no": "ZT1", "card_pin": "PIN1",
    }, headers=headers)
    ov = client.get("/api/overview", headers=headers).json()["summary"]
    assert ov["card"] == 2 and ov["card_pending"] == 1
    items = client.get("/api/packages", params={"kind": "card", "state": "pending"}, headers=headers).json()["items"]
    assert [i["order_no"] for i in items] == ["C1"]
