# -*- coding: utf-8 -*-
"""tracking 解析层测试：stdio Markdown 解析 + 伪造数据拦截。"""
from app.services import tracking

SAMPLE = """- 📦️**快递公司**： 圆通速递
- ℹ️**快递单号**： YT1234567890123
- 📧️**物流状态**： 派件
- 🚚**起点->目的地**： 河北保定市莲池区五尧乡 -> 示例城市

**物流轨迹**

|时间|状态|详情|
|--|--|--|
|2026-12-30 15:02:14|派件|【示例城市】的快递员（13800138003）正在为您派件|
|2026-12-30 14:44:43|在途|您的快件已经到达【示例城市】|
|2026-12-30 09:11:50|干线|您的快件离开【柳州转运中心】，已发往【示例城市】|
|2026-12-28 17:52:41|揽收|您的快件在【河北省保定市莲池区五尧】已揽收，揽收人: 张怡怡|

- 📩**提示**： 您正在使用快递100MCP每日免费调用次数
"""

FAKE = """- 📦️**快递公司**： 圆通速递
- 📧️**物流状态**： 派件
|时间|状态|详情|
|--|--|--|
|2026-12-30 02:02:39|派件|快件已由【科技园营业点】揽收，揽收员：小周 000-0000-0001|
"""


def test_parse_stdio_real_payload():
    p = tracking._parse_stdio(SAMPLE)
    assert p is not None
    assert p["company_name"] == "圆通速递" and p["company_code"] == "yuantong"
    assert p["latest_time"] == "2026-12-30 15:02:14"
    assert "快递员" in p["latest_context"]
    assert p["state"] == 5 and p["status_text"] == "待签收"
    assert len(p["events"]) == 4
    assert p["events"][-1]["time"] == "2026-12-28 17:52:41"


def test_fake_traces_rejected():
    """网页免 key 接口返回的伪造轨迹必须被拦截，不能入库。"""
    assert tracking._looks_fake(FAKE) is True
    assert tracking._looks_fake(SAMPLE) is False
    assert tracking._parse_stdio(FAKE) is None


USER_SAMPLE = {
    "status": 200,
    "message": "ok",
    "data": {
        "com": "yuantong",
        "nu": "YT1234567890123",
        "state": "5",
        "data": [
            {"time": "2026-12-30 15:02:14", "context": "【示例城市】的快递员（13800138003）正在为您派件"},
            {"time": "2026-12-30 14:44:43", "context": "您的快件已经到达【示例城市】"},
            {"time": "2026-12-28 17:52:41", "context": "您的快件在【河北省保定市莲池区五尧】已揽收"},
        ],
    },
}


def test_parse_user_api_payload():
    """快递100 个人版 trackShipment JSON 解析。"""
    p = tracking._parse_user_api(USER_SAMPLE)
    assert p is not None
    assert p["company_name"] == "圆通速递" and p["company_code"] == "yuantong"
    assert p["state"] == 5 and p["status_text"] == "待签收"
    assert p["latest_time"] == "2026-12-30 15:02:14"
    assert "快递员" in p["latest_context"]
    assert len(p["events"]) == 3
    assert tracking._parse_user_api({"status": 200, "data": {"data": []}}) is None
    assert tracking._parse_user_api({"status": 401, "message": "key invalid"}) is None
