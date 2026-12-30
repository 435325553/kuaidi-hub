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
