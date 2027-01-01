# -*- coding: utf-8 -*-
"""容器内置定时查物流：只查在途有单号实物、遵守 TTL，并回写轨迹。"""
from app.database import SessionLocal
from app.models import Package, utcnow
from app.services import auto_track, tracking


def _track(state: int, text: str):
    return {
        "state": state, "status_text": text, "latest_context": text,
        "latest_time": "2026-12-31 10:00:00", "pickup_code": "", "eta": "",
        "company_code": "yuantong", "company_name": "圆通速递", "events": [],
    }


def test_candidate_rows_only_transit_with_waybill(client, new_user, monkeypatch):
    headers, _, _ = new_user()

    def fake_resolve(wb, tail="", company_code=""):
        if wb.endswith("3"):
            return True, _track(3, "已签收")
        return True, _track(2, "运输中")

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)

    def report(payload):
        r = client.post("/api/packages/report", json=payload, headers=headers)
        assert r.status_code == 200, r.text
        return r.json()["package"]

    due = report({"source_app": "A", "order_no": "P1", "waybill": "YT0000000000001"})
    recent = report({"source_app": "A", "order_no": "P2", "waybill": "YT0000000000002"})
    report({"source_app": "A", "order_no": "P3", "waybill": "YT0000000000003"})  # 已签收
    report({"source_app": "A", "order_type": "虚拟卡券", "order_no": "C1", "item_name": "E卡", "order_status": "待发货"})
    report({"source_app": "A", "order_no": "P9", "item_name": "未发货"})

    with SessionLocal() as db:
        db.get(Package, due["id"]).last_tracked_at = None  # 模拟超过 TTL 未查
        db.get(Package, recent["id"]).last_tracked_at = utcnow()
        db.commit()
        rows = auto_track.candidate_rows(db)

    assert len(rows) == 1
    assert rows[0][1] == due["id"] and rows[0][2] == "YT0000000000001"

    # 不留「待查」候选给后续测试
    with SessionLocal() as db:
        db.get(Package, due["id"]).last_tracked_at = utcnow()
        db.commit()


def test_run_once_updates_state_and_tracked_at(client, new_user, monkeypatch):
    headers, _, _ = new_user()
    calls = []

    def fake_resolve(wb, tail="", company_code=""):
        calls.append(wb)
        return True, _track(2, "运输中") if len(calls) == 1 else _track(3, "已签收")

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)
    pid = client.post("/api/packages/report", json={
        "source_app": "A", "order_no": "P1", "waybill": "YT0000000000001",
    }, headers=headers).json()["package"]["id"]
    with SessionLocal() as db:
        db.get(Package, pid).last_tracked_at = None
        db.commit()

    res = auto_track.run_once(gap_sec=0)
    assert res == {"checked": 1, "ok": 1, "failed": 0}
    assert calls == ["YT0000000000001", "YT0000000000001"]

    with SessionLocal() as db:
        pkg = db.get(Package, pid)
        assert pkg.state == 3 and pkg.last_tracked_at is not None
