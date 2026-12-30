# -*- coding: utf-8 -*-
"""省额度节流：重复上报 / 刷新在 TTL 内不再调上游；已签收不再查；force 可强制刷新。"""
import pytest

from app.services import tracking


def _payload(state=5):
    return {
        "state": state,
        "status_text": tracking.STATE_TEXT.get(state, "在途"),
        "latest_context": "【示例城市】正在为您派件",
        "latest_time": "2026-12-30 15:02:14",
        "pickup_code": "",
        "eta": "今天送达",
        "company_code": "yuantong",
        "company_name": "圆通速递",
        "events": [{"context": "【示例城市】正在为您派件", "time": "2026-12-30 15:02:14"}],
    }


@pytest.fixture()
def counter(monkeypatch):
    calls = {"n": 0}

    def fake_resolve(waybill, phone_tail="", company_code=""):
        calls["n"] += 1
        return True, _payload()

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)
    return calls


def test_report_repeat_does_not_requery_within_ttl(client, new_user, counter):
    headers, _, _ = new_user()
    body = {"waybill": "YT9900000000001", "source_app": "节流测试", "company_name": "圆通速递", "item_name": "测试件"}
    r1 = client.post("/api/packages/report", json=body, headers=headers)
    assert r1.status_code == 200, r1.text
    assert r1.json()["tracked"] is True
    assert counter["n"] == 1
    pkg_id = r1.json()["package"]["id"]

    # 30 分钟内重复上报同一单号：不再调上游
    r2 = client.post("/api/packages/report", json=body, headers=headers)
    assert r2.status_code == 200
    assert counter["n"] == 1
    assert "未重复消耗额度" in r2.json()["message"]
    assert r2.json()["package"]["id"] == pkg_id

    # 刷新：TTL 内走缓存
    r3 = client.post(f"/api/packages/{pkg_id}/refresh", headers=headers)
    assert r3.status_code == 200
    assert counter["n"] == 1

    # force=true 强制刷新才真正查询
    r4 = client.post(f"/api/packages/{pkg_id}/refresh?force=true", headers=headers)
    assert r4.status_code == 200
    assert counter["n"] == 2

    # force_track=true 上报强制查询
    r5 = client.post("/api/packages/report", json={**body, "force_track": True}, headers=headers)
    assert r5.status_code == 200
    assert counter["n"] == 3


def test_signed_package_not_requeried(client, new_user, monkeypatch):
    calls = {"n": 0}

    def fake_resolve(waybill, phone_tail="", company_code=""):
        calls["n"] += 1
        return True, _payload(state=3)  # 已签收

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)
    headers, _, _ = new_user()
    r = client.post(
        "/api/packages/report",
        json={"waybill": "YT9900000000002", "source_app": "签收测试", "company_name": "圆通速递"},
        headers=headers,
    )
    assert r.status_code == 200
    assert calls["n"] == 1
    pkg_id = r.json()["package"]["id"]
    assert r.json()["package"]["state"] == 3

    # 已签收：刷新不查
    r2 = client.post(f"/api/packages/{pkg_id}/refresh", headers=headers)
    assert r2.status_code == 200
    assert calls["n"] == 1

    # 重复上报已签收单号：不查
    r3 = client.post(
        "/api/packages/report",
        json={"waybill": "YT9900000000002", "source_app": "签收测试", "company_name": "圆通速递"},
        headers=headers,
    )
    assert r3.status_code == 200
    assert calls["n"] == 1
    assert "已签收" in r3.json()["message"]
