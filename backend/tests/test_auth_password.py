# -*- coding: utf-8 -*-
"""单密码登录模式：密码登录拿 token / 上报 Key 生成与校验 / 未登录拦截 / 改密 / 失败限流。"""
import pytest

from app.config import settings
from app.database import SessionLocal
from app.models import ApiKey, AppSetting
from app.routers import auth as auth_router

PWD = "kuaidi-test-888"


@pytest.fixture()
def pwd_mode(monkeypatch):
    monkeypatch.setattr(settings, "auth_password", PWD)
    monkeypatch.setattr(settings, "single_user", True)
    monkeypatch.setattr(settings, "password_override_hash", None)
    auth_router._failures.clear()
    yield
    auth_router._failures.clear()


def _login(client, pwd=PWD):
    r = client.post("/api/auth/login-password", json={"password": pwd})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_config_reports_password_login(client, monkeypatch):
    monkeypatch.setattr(settings, "auth_password", "")
    monkeypatch.setattr(settings, "password_override_hash", None)
    assert client.get("/api/auth/config").json() == {"password_login": False, "single_user": False}


def test_password_login_flow(client, pwd_mode):
    cfg = client.get("/api/auth/config").json()
    assert cfg["password_login"] is True

    # 未登录：业务接口 401
    assert client.get("/api/packages").status_code == 401

    # 错密码 401，且不返回 token
    r = client.post("/api/auth/login-password", json={"password": "wrong-password"})
    assert r.status_code == 401
    assert "access_token" not in r.json()

    # 对密码：拿到长期 token
    r = client.post("/api/auth/login-password", json={"password": PWD})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] >= 86400  # 默认 30 天
    assert data["user"]["email"] == "local@kuaidi.hub"
    headers = {"Authorization": f"Bearer {data['access_token']}"}

    # 带 token 访问正常
    assert client.get("/api/auth/me", headers=headers).json()["username"] == "本机"
    assert client.get("/api/packages", headers=headers).status_code == 200


def test_api_key_generated_in_web(client, pwd_mode):
    headers = _login(client)

    # 访问密码不能当上报 Key 用
    assert client.get("/api/packages", headers={"X-Api-Key": PWD}).status_code == 401

    # 网页生成 Key
    r = client.post("/api/keys", json={"name": "柴米助手"}, headers=headers)
    assert r.status_code == 200, r.text
    created = r.json()
    raw = created["key"]
    assert raw.startswith("kd_") and len(raw) > 40
    assert created["key_prefix"] == raw[:11]
    assert created["name"] == "柴米助手"

    # 列表不返回明文
    lst = client.get("/api/keys", headers=headers).json()
    assert any(k["id"] == created["id"] and "key" not in k for k in lst)

    # 用 Key 上报（不用登录）
    payload = {
        "source_app": "单密码测试App", "order_no": "PWD-0001", "order_type": "虚拟卡券",
        "item_name": "京东E卡100元", "card_brand": "京东E卡", "card_face_value": "100元",
    }
    r = client.post("/api/packages/report", json=payload, headers={"X-Api-Key": raw})
    assert r.status_code == 200, r.text
    assert r.json()["package"]["order_no"] == "PWD-0001"
    assert client.get("/api/packages", headers={"X-Api-Key": raw}).json()["total"] >= 1

    # 错误 Key 一律 401
    assert client.get("/api/packages", headers={"X-Api-Key": "kd_invalid"}).status_code == 401
    assert client.post("/api/packages/report", json=payload, headers={"X-Api-Key": "kd_invalid"}).status_code == 401

    # 删除 Key 后立即失效
    assert client.delete(f"/api/keys/{created['id']}", headers=headers).status_code == 200
    assert client.get("/api/packages", headers={"X-Api-Key": raw}).status_code == 401


def test_change_password(client, pwd_mode):
    headers = _login(client)

    # 原密码不对 / 新密码太短 都拒绝
    r = client.post("/api/auth/change-password", json={"old_password": "bad", "new_password": "newpass123"}, headers=headers)
    assert r.status_code == 400
    r = client.post("/api/auth/change-password", json={"old_password": PWD, "new_password": "123"}, headers=headers)
    assert r.status_code == 422

    # 正常改密
    r = client.post("/api/auth/change-password", json={"old_password": PWD, "new_password": "newpass123"}, headers=headers)
    assert r.status_code == 200, r.text

    # 旧密码失效，新密码可登录
    assert client.post("/api/auth/login-password", json={"password": PWD}).status_code == 401
    assert client.post("/api/auth/login-password", json={"password": "newpass123"}).status_code == 200

    # 清理：删掉库里改过的密码，恢复初始状态
    with SessionLocal() as db:
        row = db.get(AppSetting, "access_password_hash")
        if row:
            db.delete(row)
            db.commit()


def test_password_login_rate_limit(client, pwd_mode):
    for _ in range(settings.login_max_failures):
        assert client.post("/api/auth/login-password", json={"password": "nope"}).status_code == 401
    r = client.post("/api/auth/login-password", json={"password": "nope"})
    assert r.status_code == 429
    auth_router._failures.clear()
