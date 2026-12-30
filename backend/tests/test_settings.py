# -*- coding: utf-8 -*-
"""查询设置：个人版 Key 保存/清除、provider 切换。"""
from app.config import settings
from app.database import SessionLocal
from app.models import AppSetting


def test_tracking_settings_save_and_clear(client, new_user, monkeypatch):
    headers, _, _ = new_user()
    monkeypatch.setattr(settings, "kuaidi100_user_key", "")
    monkeypatch.setattr(settings, "kuaidi100_key", "")

    g = client.get("/api/settings/tracking", headers=headers).json()
    assert g["provider"] == "free" and g["user_key_set"] is False
    assert g["track_ttl_min"] >= 1

    r = client.put("/api/settings/tracking", json={"user_key": "uk-1234567890abcdef"}, headers=headers)
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "user" and data["user_key_set"] is True
    assert data["user_key_mask"] == "uk-1****cdef"
    assert "1234567890" not in str(data)  # 不返回明文

    # 清除
    r2 = client.put("/api/settings/tracking", json={"user_key": ""}, headers=headers)
    assert r2.json()["provider"] == "free"

    # 清理库里测试写入的行
    with SessionLocal() as db:
        for k in ("kuaidi100_user_key", "kuaidi100_key"):
            row = db.get(AppSetting, k)
            if row is not None:
                db.delete(row)
        db.commit()
