# -*- coding: utf-8 -*-
import pytest

from app.services import tracking


def _fake_payload(wb: str):
    if wb == "SF1234567890123":
        ctx = "已签收，签收人：本人"
        return {
            "state": 3, "status_text": "已签收", "latest_context": ctx,
            "latest_time": "2026-12-30 10:00:00", "pickup_code": "", "eta": "已签收",
            "company_code": "shunfeng", "company_name": "顺丰速运",
            "events": [{"context": "已揽收", "time": "2026-12-29 08:00:00"},
                       {"context": ctx, "time": "2026-12-30 10:00:00"}],
        }
    if wb == "YT9876543210123":
        return {
            "state": 10, "status_text": "待取件", "latest_context": "快件已到驿站，取件码 3-2-1024",
            "latest_time": "2026-12-30 09:00:00", "pickup_code": "3-2-1024", "eta": "已到驿站",
            "company_code": "yuantong", "company_name": "圆通速递",
            "events": [{"context": "快件已到驿站，取件码 3-2-1024", "time": "2026-12-30 09:00:00"}],
        }
    return None


@pytest.fixture()
def fake_tracking(monkeypatch):
    def fake_resolve(waybill, phone_tail="", company_code=""):
        p = _fake_payload(waybill)
        return (True, p) if p else (False, {"error": "查无结果"})

    monkeypatch.setattr(tracking, "resolve_waybill", fake_resolve)
    return monkeypatch


def test_extract_waybills():
    text = ("【菜鸟驿站】您的顺丰包裹 SF1234567890123 已到站，取件码 3-2-1024。"
            "订单号 TB202612301234567890 不是运单。圆通 YT9876543210123 运输中。")
    wbs = tracking.extract_waybills(text)
    assert "SF1234567890123" in wbs
    assert "YT9876543210123" in wbs
    assert all(not w.startswith("TB") for w in wbs)
    assert len(wbs) == len(set(wbs))


def test_state_group_and_infer():
    assert tracking.infer_state("已签收") == 3
    assert tracking.infer_state("快件已到驿站，取件码 1-2-3", "1-2-3") == 10
    assert tracking.infer_state("正在派送") == 5
    assert tracking.state_group(10) == "pickup"
    assert tracking.state_group(3) == "done"
    assert tracking.state_group(2) == "moving"


def test_track_import_and_isolation(client, new_user, fake_tracking):
    h_a, _, _ = new_user()
    h_b, _, _ = new_user()

    # 单号查询：不存在的单号 → 422
    assert client.post("/api/packages/track", headers=h_a, json={"waybill": "SF0000000000000"}).status_code == 422

    # 单号查询：成功落库
    r = client.post("/api/packages/track", headers=h_a, json={"waybill": "sf1234567890123"})
    assert r.status_code == 200, r.text
    pkg = r.json()
    assert pkg["waybill"] == "SF1234567890123"
    assert pkg["status_text"] == "已签收" and pkg["group"] == "done"
    assert pkg["company_name"] == "顺丰速运"

    # 批量导入：1 个有效 + 1 个无效，且不重复计数
    text = "包裹 SF1234567890123 和 YT9876543210123 还有无效的 SF9999999999999"
    imp = client.post("/api/packages/import", headers=h_a, json={"text": text}).json()
    assert imp["found"] == 3 and imp["added"] == 1 and imp["updated"] == 1 and imp["invalid"] == 1

    # 默认「全部」不显示已签收实物，只剩待取件那条
    lst = client.get("/api/packages", headers=h_a).json()
    assert lst["total"] == 1

    # 单选已签收仍能看到已签收实物
    signed = client.get("/api/packages", headers=h_a, params={"state": "signed"}).json()
    assert signed["total"] == 1 and signed["items"][0]["waybill"] == "SF1234567890123"

    pickup = client.get("/api/packages", headers=h_a, params={"state": "pickup"}).json()
    assert pickup["total"] == 1 and pickup["items"][0]["pickup_code"] == "3-2-1024"

    q = client.get("/api/packages", headers=h_a, params={"q": "顺丰", "state": "signed"}).json()
    assert q["total"] == 1

    # 轨迹历史：同一条轨迹重复同步不会重复入库
    sf_id = pkg["id"]
    ev1 = client.get(f"/api/packages/{sf_id}/events", headers=h_a).json()
    assert len(ev1) == 2
    client.post(f"/api/packages/{sf_id}/refresh", headers=h_a)
    ev2 = client.get(f"/api/packages/{sf_id}/events", headers=h_a).json()
    assert len(ev2) == 2

    # 多用户隔离：B 看不到也改不了 A 的包裹
    assert client.get(f"/api/packages/{sf_id}", headers=h_b).status_code == 404
    assert client.delete(f"/api/packages/{sf_id}", headers=h_b).status_code == 404
    assert client.post(f"/api/packages/{sf_id}/refresh", headers=h_b).status_code == 404
    assert client.get(f"/api/packages/{sf_id}/events", headers=h_b).status_code == 404
    assert client.get("/api/packages", headers=h_b).json()["total"] == 0

    # 备注修改
    r = client.patch(f"/api/packages/{sf_id}", headers=h_a, json={"note": "给妈妈的"})
    assert r.status_code == 200 and r.json()["note"] == "给妈妈的"

    # 统计
    ov = client.get("/api/overview", headers=h_a).json()["summary"]
    assert ov == {"total": 2, "physical": 2, "pending": 0, "moving": 0, "delivering": 0,
                  "pickup": 1, "signed": 1, "rejected": 0, "card": 0, "card_pending": 0}

    # 导出 xlsx
    exp = client.get("/api/packages/export", headers=h_a)
    assert exp.status_code == 200 and exp.content[:2] == b"PK"

    # 删除
    assert client.delete(f"/api/packages/{sf_id}", headers=h_a).status_code == 200
    assert client.get("/api/packages", headers=h_a).json()["total"] == 1


def test_accounts_and_sources(client, new_user, fake_tracking):
    h, _, _ = new_user()
    src = client.get("/api/sources", headers=h).json()["items"]
    platforms = {s["platform"]: s for s in src}
    assert platforms["manual"]["maturity"] == "ready"
    assert platforms["taobao"]["maturity"] == "planned"

    # 未登录不能访问
    assert client.get("/api/sources").status_code == 401
    assert client.get("/api/accounts").status_code == 401

    # 添加账号
    r = client.post("/api/accounts", headers=h, json={"platform": "taobao", "phone": "13800138004"})
    assert r.status_code == 201
    aid = r.json()["id"]
    assert client.post("/api/accounts", headers=h, json={"platform": "nope"}).status_code == 400

    # 未接入的平台同步 → 400 + 状态标记 error
    sync = client.post(f"/api/accounts/{aid}/sync", headers=h)
    assert sync.status_code == 400 and "尚未接入" in sync.json()["detail"]
    acc = client.get("/api/accounts", headers=h).json()[0]
    assert acc["status"] == "error"

    # 手动导入的包裹挂到该账号下，解绑账号后包裹仍保留
    pkg = client.post("/api/packages/track", headers=h, json={
        "waybill": "SF1234567890123", "account_id": aid}).json()
    assert pkg["account_id"] == aid
    assert client.delete(f"/api/accounts/{aid}", headers=h).status_code == 200
    kept = client.get(f"/api/packages/{pkg['id']}", headers=h).json()
    assert kept["waybill"] == "SF1234567890123" and kept["account_id"] is None
