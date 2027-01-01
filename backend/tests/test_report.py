# -*- coding: utf-8 -*-
"""上报接口测试：字段落库、重复上报合并、物流查询失败不阻塞。"""
import uuid

import pytest

from app.services import tracking


def _report_payload(waybill: str, **kw):
    data = {
        "waybill": waybill,
        "platform": "积分商城",
        "item_name": "金龙鱼400ml玉米胚芽油",
        "order_no": "7196",
        "order_status": "已发货",
        "order_source": "兑换订单",
        "order_time": "2026-12-27 10:44:14",
        "cost": "80000积分",
        "delivery_method": "快递",
        "ship_time": "2026-12-28 11:22:35",
        "receiver_name": "张三",
        "receiver_phone": "13800138002",
        "receiver_address": "广西壮族自治区贵港市港北区三合社区新庄街63号菜鸟驿站-9800",
    }
    data.update(kw)
    return data


def test_report_saves_fields_even_when_tracking_misses(client, new_user, monkeypatch):
    headers, _, _ = new_user()

    # 屏蔽外网查询：模拟查不到轨迹
    from app.services import tracking

    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))

    wb = "YT1234567890123"
    r = client.post("/api/packages/report", json=_report_payload(wb), headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["tracked"] is False
    pkg = body["package"]
    assert pkg["waybill"] == wb
    assert pkg["platform"] == "积分商城"
    assert pkg["item_name"] == "金龙鱼400ml玉米胚芽油"
    assert pkg["order_no"] == "7196"
    assert pkg["order_status"] == "已发货"
    assert pkg["order_source"] == "兑换订单"
    assert pkg["cost"] == "80000积分"
    assert pkg["receiver_phone"] == "13800138002"
    assert pkg["receiver_address"].endswith("菜鸟驿站-9800")
    assert pkg["source"] == "report"

    # 列表能按平台/商品/订单号搜到
    r2 = client.get("/api/packages", params={"q": "7196"}, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["total"] == 1


def test_report_upsert_merges_and_does_not_overwrite_with_empty(client, new_user, monkeypatch):
    headers, _, _ = new_user()
    from app.services import tracking

    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))

    wb = "YT" + uuid.uuid4().hex[:12].upper()
    first = client.post("/api/packages/report", json=_report_payload(wb), headers=headers)
    assert first.status_code == 200

    # 第二次只报单号 + 新状态：空字段不能把原值清掉
    second = client.post(
        "/api/packages/report",
        json={"waybill": wb, "order_status": "已签收", "note": "已到驿站"},
        headers=headers,
    )
    assert second.status_code == 200, second.text
    pkg = second.json()["package"]
    assert pkg["platform"] == "积分商城"  # 保留
    assert pkg["order_no"] == "7196"      # 保留
    assert pkg["order_status"] == "已签收"  # 覆盖
    assert pkg["note"] == "已到驿站"
    assert pkg["group"] == "done"  # 已签收 → done 分组

    # 已签收实物默认收进「已签收」，不在「全部」里显示
    assert client.get("/api/packages", headers=headers).json()["total"] == 0
    r = client.get("/api/packages", params={"state": "signed"}, headers=headers)
    assert r.json()["total"] == 1  # 同单号合并，不重复


def test_report_waybill_too_short(client, new_user):
    headers, _, _ = new_user()
    r = client.post("/api/packages/report", json={"waybill": "123"}, headers=headers)
    assert r.status_code == 422


@pytest.mark.parametrize("path", ["/api/packages/report"])
def test_report_requires_auth(client, path):
    r = client.post(path, json=_report_payload("YT1234567890123"))
    assert r.status_code == 401


def test_report_virtual_card_and_source_app(client, new_user):
    """虚拟卡券（京东E卡）：无运单号、按订单号去重、带来源 App，重复上报合并。"""
    headers, _, _ = new_user()
    payload = {
        "source_app": "柴米油盐百科",
        "source_package": "com.bjb.chaimiyouyanbaike",
        "order_type": "虚拟卡券",
        "platform": "积分商城",
        "item_name": "京东E卡100元",
        "order_no": "8321",
        "order_status": "已发放",
        "order_source": "兑换订单",
        "order_time": "2026-12-30 10:12:33",
        "cost": "100000积分",
        "delivery_method": "电子卡券",
        "card_brand": "京东E卡",
        "card_face_value": "100元",
        "card_no": "JD20261230001",
        "card_pin": "PIN1234",
        "card_validity": "2027-12-30",
        "amount_fen": 10000,
        "device_id": "5869d6cc",
        "report_time": "2026-12-30 15:20:00",
    }
    r = client.post("/api/packages/report", json=payload, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["tracked"] is False
    pkg = body["package"]
    assert pkg["waybill"] == ""
    assert pkg["order_type"] == "虚拟卡券"
    assert pkg["source_app"] == "柴米油盐百科"
    assert pkg["source_package"] == "com.bjb.chaimiyouyanbaike"
    assert pkg["card_brand"] == "京东E卡"
    assert pkg["card_no"] == "JD20261230001"
    assert pkg["amount_fen"] == 10000
    assert pkg["group"] == "done"
    assert pkg["device_id"] == "5869d6cc"

    # 同一订单号再报一次：合并而不是新增；卡密可更新
    payload["card_pin"] = "PIN9999"
    r2 = client.post("/api/packages/report", json=payload, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["package"]["id"] == pkg["id"]
    assert r2.json()["package"]["card_pin"] == "PIN9999"

    # 搜索能按来源 App / 卡券品牌命中
    assert client.get("/api/packages", params={"q": "柴米"}, headers=headers).json()["total"] == 1
    assert client.get("/api/packages", params={"q": "京东E卡"}, headers=headers).json()["total"] == 1
    # 虚拟卡券不能刷新物流
    assert client.post(f"/api/packages/{pkg['id']}/refresh", headers=headers).status_code == 422


def test_report_virtual_card_requires_order_no(client, new_user):
    headers, _, _ = new_user()
    r = client.post(
        "/api/packages/report",
        json={"order_type": "虚拟卡券", "item_name": "京东E卡100元"},
        headers=headers,
    )
    assert r.status_code == 422


def test_report_same_waybill_different_company_not_merged(client, new_user, monkeypatch):
    """同单号不同快递公司 = 不同包裹（公司+单号联合去重）；同公司同单号才合并。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递",
        "waybill": "1234567890123", "item_name": "商品A", "order_no": "9001",
        "order_status": "已发货", "receiver_phone": "13800138002",
    }
    p1 = client.post("/api/packages/report", json={**base, "company_name": "圆通速递"}, headers=headers).json()["package"]
    assert p1["company_name"] == "圆通速递"

    # 同公司同单号再报：合并更新
    r2 = client.post(
        "/api/packages/report", json={**base, "company_name": "圆通速递", "note": "第二次"}, headers=headers
    ).json()["package"]
    assert r2["id"] == p1["id"] and r2["note"] == "第二次"

    # 同单号不同公司：新建，不覆盖圆通那条
    p3 = client.post("/api/packages/report", json={**base, "company_name": "中通快递"}, headers=headers).json()["package"]
    assert p3["id"] != p1["id"]
    assert p3["company_name"] == "中通快递"
    assert client.get("/api/packages", headers=headers).json()["total"] == 2

    # 再报中通：合并
    r4 = client.post(
        "/api/packages/report", json={**base, "company_name": "中通快递", "item_name": "商品B"}, headers=headers
    ).json()["package"]
    assert r4["id"] == p3["id"] and r4["item_name"] == "商品B"
    assert client.get("/api/packages", headers=headers).json()["total"] == 2


def test_report_unknown_company_does_not_mismerge(client, new_user, monkeypatch):
    """不传公司名时：同单号唯一一条才合并；已有多家公司同单号时不乱并，新建一条。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {"source_app": "柴米油盐百科", "waybill": "7777888899999", "item_name": "X"}
    a = client.post("/api/packages/report", json={**base, "order_no": "5001", "company_name": "顺丰速运"}, headers=headers).json()["package"]
    b = client.post("/api/packages/report", json={**base, "order_no": "5002", "company_name": "韵达快递"}, headers=headers).json()["package"]
    assert a["id"] != b["id"]

    c = client.post("/api/packages/report", json={**base, "order_no": "5003"}, headers=headers).json()["package"]
    assert c["id"] not in (a["id"], b["id"])
    assert client.get("/api/packages", headers=headers).json()["total"] == 3


def test_report_unknown_company_rekey_after_track_merges(client, new_user, monkeypatch):
    """先无公司上报（?|单号），查到快递公司后规整为公司|单号，后续带公司上报命中原记录。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    payload = {"waybill": "8888999900001", "order_no": "6001", "source_app": "柴米油盐百科"}
    p1 = client.post("/api/packages/report", json=payload, headers=headers).json()["package"]

    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (True, {
        "company_code": "yuantong", "company_name": "圆通速递", "state": 0, "status_text": "运输中",
        "latest_context": "已揽收", "latest_time": "2026-12-30 10:00:00",
        "pickup_code": "", "eta": "", "events": [],
    }))
    r2 = client.post("/api/packages/report", json=payload, headers=headers).json()
    assert r2["tracked"] is True
    assert r2["package"]["id"] == p1["id"]
    assert r2["package"]["company_name"] == "圆通速递"

    r3 = client.post(
        "/api/packages/report", json={**payload, "company_name": "圆通速递"}, headers=headers
    ).json()
    assert r3["package"]["id"] == p1["id"]
    assert client.get("/api/packages", headers=headers).json()["total"] == 1


def test_report_unified_template_card_and_physical(client, new_user, monkeypatch):
    """统一模板：同一份字段结构，实物填 waybill+收货，卡券 waybill 留空填卡券字段。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    card = {
        "source_app": "柴米油盐百科", "order_type": "虚拟卡券", "waybill": "",
        "item_name": "京东E卡100元", "order_no": "9301", "order_status": "已发放",
        "card_brand": "京东E卡", "card_face_value": "100元", "card_no": "JD9301",
        "card_pin": "PIN9301", "card_validity": "2027-12-30", "amount_fen": 10000,
        "device_id": "5869d6cc",
    }
    rc = client.post("/api/packages/report", json=card, headers=headers).json()
    assert rc["tracked"] is False and rc["package"]["group"] == "done"
    assert rc["package"]["card_no"] == "JD9301"

    # 卡券重复上报按订单号合并
    rc2 = client.post("/api/packages/report", json={**card, "card_pin": "PIN9999"}, headers=headers).json()
    assert rc2["package"]["id"] == rc["package"]["id"]
    assert rc2["package"]["card_pin"] == "PIN9999"

    # 统一模板里实物字段同样一次传完（含空卡券字段）
    physical = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "waybill": "YT1234567890123",
        "company_name": "圆通速递", "item_name": "金龙鱼400ml玉米胚芽油", "order_no": "9302",
        "order_status": "已发货", "order_source": "兑换订单", "order_time": "2026-12-27 10:44:14",
        "cost": "80000积分", "delivery_method": "快递", "ship_time": "2026-12-28 11:22:35",
        "receiver_name": "张三", "receiver_phone": "13800138002", "receiver_address": "示例城市",
        "amount_fen": 0, "card_brand": "", "card_face_value": "", "card_no": "", "card_pin": "",
        "card_validity": "", "device_id": "5869d6cc", "report_time": "2026-12-30 15:20:00",
    }
    rp = client.post("/api/packages/report", json=physical, headers=headers).json()
    assert rp["package"]["waybill"] == "YT1234567890123"
    assert rp["package"]["receiver_name"] == "张三"
    assert client.get("/api/packages", headers=headers).json()["total"] == 2


def test_report_company_alias_same_company(client, new_user, monkeypatch):
    """「圆通」和「圆通速递」归一成同一家公司，去重命中同一条。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    p1 = client.post(
        "/api/packages/report", json={"waybill": "5555666677778", "company_name": "圆通", "order_no": "7001"},
        headers=headers,
    ).json()["package"]
    assert p1["company_name"] == "圆通速递"
    p2 = client.post(
        "/api/packages/report", json={"waybill": "5555666677778", "company_name": "圆通速递", "order_no": "7001"},
        headers=headers,
    ).json()["package"]
    assert p2["id"] == p1["id"]
    assert client.get("/api/packages", headers=headers).json()["total"] == 1


def test_report_user_company_not_overridden_by_tracking(client, new_user, monkeypatch):
    """用户明确填了快递公司时，快递100 自动识别结果不覆盖，避免去重键漂移。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (True, {
        "company_code": "yuantong", "company_name": "圆通速递", "state": 0, "status_text": "运输中",
        "latest_context": "已揽收", "latest_time": "2026-12-30 10:00:00",
        "pickup_code": "", "eta": "", "events": [],
    }))
    p = client.post(
        "/api/packages/report", json={"waybill": "1111222233334", "company_name": "中通快递"},
        headers=headers,
    ).json()["package"]
    assert p["company_name"] == "中通快递"
    assert p["status_text"] == "运输中"


def test_report_card_dedupe_by_source_app_and_order_no(client, new_user):
    """虚拟卡券按「来源 App + 订单编号」去重：不同 App 同订单号不合并，同 App 同订单号合并。"""
    headers, _, _ = new_user()
    card = {
        "source_app": "柴米油盐百科", "order_type": "虚拟卡券", "waybill": "",
        "item_name": "京东E卡100元", "order_no": "A100", "order_status": "已发放",
        "card_brand": "京东E卡", "card_face_value": "100元", "card_no": "JD-A100",
    }
    r1 = client.post("/api/packages/report", json=card, headers=headers).json()["package"]
    # 同 App 同订单号：合并
    r2 = client.post("/api/packages/report", json={**card, "card_pin": "PIN1"}, headers=headers).json()["package"]
    assert r2["id"] == r1["id"] and r2["card_pin"] == "PIN1"

    # 另一个 App 的兑换单号恰好也是 A100：独立一条
    r3 = client.post(
        "/api/packages/report", json={**card, "source_app": "淘宝", "item_name": "天猫超市卡50元"},
        headers=headers,
    ).json()["package"]
    assert r3["id"] != r1["id"]
    assert client.get("/api/packages", headers=headers).json()["total"] == 2


def test_report_pending_physical_without_waybill(client, new_user, monkeypatch):
    """实物快递还没发货：没有单号也能上报，按 来源App+订单编号 占位，重复上报合并。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    payload = {
        "source_app": "柴米油盐百科", "source_package": "com.bjb.chaimiyouyanbaike",
        "order_type": "实物快递", "waybill": "", "platform": "积分商城",
        "item_name": "金龙鱼400ml玉米胚芽油", "order_no": "P7001",
        "order_status": "待发货", "order_source": "兑换订单", "cost": "80000积分",
        "delivery_method": "快递", "receiver_name": "张三", "receiver_phone": "13800138002",
        "receiver_address": "示例城市", "device_id": "5869d6cc",
    }
    r = client.post("/api/packages/report", json=payload, headers=headers).json()
    p = r["package"]
    assert r["tracked"] is False
    assert "未发货" in r["message"]
    assert p["waybill"] == "" and p["order_type"] == "实物快递"
    assert p["status_text"] == "待发货"
    assert p["group"] == "moving"

    # 未发货不能刷新物流
    rr = client.post(f"/api/packages/{p['id']}/refresh", headers=headers)
    assert rr.status_code == 422 and "未发货" in rr.json()["detail"]

    # 重复上报同一条：合并
    r2 = client.post("/api/packages/report", json={**payload, "note": "催发货"}, headers=headers).json()["package"]
    assert r2["id"] == p["id"] and r2["note"] == "催发货"
    assert client.get("/api/packages", headers=headers).json()["total"] == 1

    # 同 App 另一个订单：独立一条
    r3 = client.post(
        "/api/packages/report", json={**payload, "order_no": "P7002", "item_name": "大米"},
        headers=headers,
    ).json()["package"]
    assert r3["id"] != p["id"]
    assert client.get("/api/packages", headers=headers).json()["total"] == 2


def test_report_pending_then_shipped_merges(client, new_user, monkeypatch):
    """未发货占位后补单号（App 不上报快递公司 / 上报公司两种）：合并到同一条并升级去重键。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "waybill": "",
        "item_name": "金龙鱼400ml玉米胚芽油", "order_no": "S8001", "order_status": "待发货",
    }
    p1 = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert p1["waybill"] == ""

    # 发货了，App 不上报快递公司：只补单号
    shipped = {**base, "waybill": "YT8800000000001", "order_status": "已发货"}
    r2 = client.post("/api/packages/report", json=shipped, headers=headers).json()
    p2 = r2["package"]
    assert p2["id"] == p1["id"], "应合并到未发货那条，而不是新建"
    assert p2["waybill"] == "YT8800000000001"
    assert p2["status_text"] == "已发货"
    assert client.get("/api/packages", headers=headers).json()["total"] == 1

    # 之后查到快递公司（带公司名上报）：同一条，去重键升级为公司|单号
    r3 = client.post(
        "/api/packages/report", json={**shipped, "company_name": "圆通速递"}, headers=headers
    ).json()["package"]
    assert r3["id"] == p1["id"]
    assert r3["company_name"] == "圆通速递"
    assert client.get("/api/packages", headers=headers).json()["total"] == 1

    import sqlite3, os
    db_path = os.environ["KUAIDI_DATABASE_URL"].replace("sqlite:///", "")
    row = sqlite3.connect(db_path).execute("select dedupe_key from packages where id=?", (p1["id"],)).fetchone()
    assert row[0] == "yuantong|YT8800000000001", row


def test_report_no_waybill_requires_app_and_order_no(client, new_user):
    """没有单号时必须同时带 来源App + 订单编号（二者是去重键）。"""
    headers, _, _ = new_user()
    r1 = client.post("/api/packages/report", json={"order_type": "实物快递", "order_no": "X1"}, headers=headers)
    assert r1.status_code == 422 and "source_app" in r1.json()["detail"]
    r2 = client.post(
        "/api/packages/report", json={"order_type": "实物快递", "source_app": "柴米油盐百科"},
        headers=headers,
    )
    assert r2.status_code == 422 and "order_no" in r2.json()["detail"]
    r3 = client.post(
        "/api/packages/report", json={"order_type": "虚拟卡券", "source_app": "柴米油盐百科", "order_no": "X1"},
        headers=headers,
    )
    assert r3.status_code == 200


def test_report_without_company_repeated_merges(client, new_user, monkeypatch):
    """App 不上报快递公司：无公司重复上报同单号合并成一条（?|单号），不会越报越多。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {"source_app": "拼多多", "waybill": "JT9900000000001", "order_no": "M9001", "item_name": "抽纸"}
    a = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    b = client.post("/api/packages/report", json={**base, "note": "第二次"}, headers=headers).json()["package"]
    assert a["id"] == b["id"] and b["note"] == "第二次"
    assert client.get("/api/packages", headers=headers).json()["total"] == 1


def test_report_source_account_saved_and_merged(client, new_user, monkeypatch):
    """来源 App 账号 source_account：入库、回显、可搜索，重复上报时空值不覆盖已有账号。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {
        "source_app": "柴米油盐百科", "source_account": "13800138000",
        "waybill": "SF1234567890123", "order_no": "7100", "item_name": "抽纸",
    }
    p1 = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert p1["source_account"] == "13800138000"
    # 搜索能按账号命中
    assert client.get("/api/packages", params={"q": "13800138000"}, headers=headers).json()["total"] == 1

    # 第二次不带账号：合并，账号保留
    p2 = client.post(
        "/api/packages/report", json={**base, "source_account": "", "note": "补备注"}, headers=headers
    ).json()["package"]
    assert p2["id"] == p1["id"] and p2["source_account"] == "13800138000"

    # 卡券同样支持来源 App 账号
    card = {
        "source_app": "柴米油盐百科", "source_account": "13800138000",
        "order_type": "虚拟卡券", "order_no": "8401", "item_name": "京东E卡100元",
        "card_brand": "京东E卡", "card_face_value": "100元",
    }
    c1 = client.post("/api/packages/report", json=card, headers=headers).json()["package"]
    assert c1["source_account"] == "13800138000"
    assert client.get("/api/packages", headers=headers).json()["total"] == 2


def test_report_placeholder_waybill_still_updates_status(client, new_user, monkeypatch):
    """客户端物流信息是占位「0000」时：不阻断上报，已有记录状态能更新为已发货。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {"source_app": "柴米油盐百科", "order_type": "实物快递", "order_no": "8135", "item_name": "花生油"}
    r1 = client.post("/api/packages/report", json={**base, "order_status": "待发货"}, headers=headers)
    assert r1.status_code == 200
    pid = r1.json()["package"]["id"]
    r2 = client.post(
        "/api/packages/report",
        json={**base, "waybill": "0000", "order_status": "已发货", "ship_time": "2026-12-31 10:13:49"},
        headers=headers,
    )
    assert r2.status_code == 200, r2.text
    pkg = r2.json()["package"]
    assert pkg["id"] == pid and pkg["waybill"] == ""
    assert pkg["order_status"] == "已发货" and pkg["status_text"] == "已发货"
    assert pkg["ship_time"] == "2026-12-31 10:13:49"
    # 之后补真实单号，合并到同一条
    r3 = client.post("/api/packages/report", json={**base, "waybill": "YT8800000000001", "order_status": "已发货"}, headers=headers)
    assert r3.status_code == 200 and r3.json()["package"]["id"] == pid
    assert r3.json()["package"]["waybill"] == "YT8800000000001"


def test_report_card_repeat_updates_issued(client, new_user):
    """已有卡券重复上报：订单状态变为已发货/已发放时状态跟着更新。"""
    headers, _, _ = new_user()
    base = {"source_app": "柴米油盐百科", "order_type": "虚拟卡券", "order_no": "8989", "item_name": "京东E卡20元", "card_brand": "京东E卡"}
    r1 = client.post("/api/packages/report", json={**base, "order_status": "待发货"}, headers=headers)
    assert r1.status_code == 200 and r1.json()["package"]["status_text"] == "待发货"
    pid = r1.json()["package"]["id"]
    r2 = client.post("/api/packages/report", json={**base, "order_status": "已发货", "card_no": "JD001", "card_pin": "PIN001"}, headers=headers)
    assert r2.status_code == 200 and r2.json()["package"]["id"] == pid
    assert r2.json()["package"]["status_text"] == "已发放"
    assert r2.json()["package"]["order_status"] == "已发放"


def test_pending_waybill_completed_not_marked_signed_when_station(client, new_user):
    """无单号 + 订单状态「已完成」+ 收货地址是驿站：不能显示已签收，应显示待取件。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "order_no": "8135",
        "item_name": "金龙食用油", "order_status": "已完成", "waybill": "0000",
        "ship_time": "2026-12-31 10:13:49",
        "receiver_address": "广西壮族自治区贵港市港北区 三合社区新庄街63号菜鸟驿站7450-天梦",
    }
    r = client.post("/api/packages/report", json=base, headers=headers)
    assert r.status_code == 200, r.text
    pkg = r.json()["package"]
    assert pkg["waybill"] == ""
    assert pkg["status_text"] == "已发货" and pkg["group"] == "moving"
    assert pkg["order_status"] == "已发货"  # 地址是驿站但没轨迹，按发货时间显示已发货，不显示已完成/已签收


def test_pending_no_waybill_shipped_not_station_is_shipped(client, new_user):
    """无单号 + 已发货 + 普通地址：显示已发货（在途），不是已签收。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "A", "order_type": "实物快递", "order_no": "9001", "item_name": "x",
        "order_status": "已完成", "waybill": "0000", "ship_time": "2026-12-31 10:00:00",
        "receiver_address": "广东省深圳市南山区科技园1栋101",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] == "已发货" and pkg["group"] == "moving"
    assert pkg["order_status"] == "已发货"


def test_pending_order_status_explicit_signed_kept(client, new_user):
    """订单状态明确写「已签收」时，无单号也认可已签收。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "A", "order_type": "实物快递", "order_no": "9002", "item_name": "x",
        "order_status": "已签收", "waybill": "0000", "ship_time": "2026-12-31 10:00:00",
        "receiver_address": "广东省深圳市南山区科技园1栋101",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] == "已签收" and pkg["group"] == "done"


def test_placeholder_waybill_clears_fake_company(client, new_user):
    """单号是占位 0000 时，App 带的顺丰速运等公司名是假的，不能展示。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "order_no": "7001",
        "item_name": "x", "order_status": "已完成", "waybill": "0000",
        "company_name": "顺丰速运", "ship_time": "2026-12-31 10:00:00",
        "receiver_address": "广东省深圳市南山区科技园1栋101",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["waybill"] == ""
    assert pkg["company_name"] == "" and pkg["company_code"] == ""
    assert pkg["status_text"] == "已发货"


def test_has_waybill_but_track_fails_not_marked_signed(client, new_user, monkeypatch):
    """有单号但查询失败、App 订单状态是已完成：不能直接标已签收。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {
        "source_app": "柴米油盐百科", "order_type": "实物快递", "order_no": "6001",
        "waybill": "YT8800000000009", "order_status": "已完成", "item_name": "x",
        "ship_time": "2026-12-31 10:00:00", "receiver_phone": "13800138000",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] != "已签收"
    assert pkg["group"] == "moving"  # 不应进入已签收（done）
    # 默认全部里能看到它（没被当已签收隐藏）
    names = {i["waybill"] for i in client.get("/api/packages", params={"state": "all"}, headers=headers).json()["items"]}
    assert "YT8800000000009" in names


def test_order_status_not_signed_when_not_actually_signed(client, new_user, monkeypatch):
    """查询失败 + App 订单状态已完成：展示的订单状态也不能是已签收，要和物流状态一致。"""
    headers, _, _ = new_user()
    monkeypatch.setattr(tracking, "resolve_waybill", lambda wb, tail="", company_code="": (False, {"error": "查无结果"}))
    base = {
        "source_app": "A", "order_type": "实物快递", "order_no": "6002",
        "waybill": "YT8800000000011", "order_status": "已完成", "item_name": "x",
        "ship_time": "2026-12-31 10:00:00",
    }
    pkg = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert pkg["status_text"] != "已签收"
    assert pkg["order_status"] != "已签收"
    assert pkg["order_status"] == pkg["status_text"]


def test_card_pickup_code_report(client, new_user):
    """门店自提卡券：提货号通过 pickup_code 上报并按订单号合并更新，空字段不覆盖。"""
    headers, _, _ = new_user()
    base = {
        "source_app": "柴米油盐百科", "order_type": "虚拟卡券", "order_no": "8508",
        "item_name": "京东E卡10元面值", "order_status": "已完成",
        "card_brand": "京东E卡", "card_face_value": "10元",
        "delivery_method": "门店自提",
    }
    r1 = client.post("/api/packages/report", json={**base, "pickup_code": "ZT20261231141735325",
                                                   "note": "4788-2141-E794-93D6"}, headers=headers).json()["package"]
    assert r1["pickup_code"] == "ZT20261231141735325"
    assert r1["note"] == "4788-2141-E794-93D6"
    r2 = client.post("/api/packages/report", json=base, headers=headers).json()["package"]
    assert r2["id"] == r1["id"]
    assert r2["pickup_code"] == "ZT20261231141735325"
