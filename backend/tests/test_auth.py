# -*- coding: utf-8 -*-
from datetime import datetime, timezone, timedelta


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_register_login_me(client):
    email = "auth_flow@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!2026", "username": "阿黄"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["email"] == email
    assert body["user"]["username"] == "阿黄"
    assert "password" not in str(body)

    # 重复注册
    r2 = client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!2026"})
    assert r2.status_code == 409

    # 弱密码被拒
    r3 = client.post("/api/auth/register", json={"email": "weak@example.com", "password": "123"})
    assert r3.status_code == 422

    # 带 token 访问 /me
    h = {"Authorization": f"Bearer {body['access_token']}"}
    assert client.get("/api/auth/me", headers=h).json()["email"] == email
    # 无 token / 伪造 token
    assert client.get("/api/auth/me").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer abc.def.ghi"}).status_code == 401

    # 登录错误密码
    assert client.post("/api/auth/login", json={"email": email, "password": "WrongPass!1"}).status_code == 401
    # 邮箱大小写不敏感
    r4 = client.post("/api/auth/login", json={"email": email.upper(), "password": "Passw0rd!2026"})
    assert r4.status_code == 200


def test_refresh_rotation_and_logout(client):
    r = client.post("/api/auth/register", json={"email": "rotate@example.com", "password": "Passw0rd!2026"})
    refresh1 = r.json()["refresh_token"]

    r2 = client.post("/api/auth/refresh", json={"refresh_token": refresh1})
    assert r2.status_code == 200
    refresh2 = r2.json()["refresh_token"]
    assert refresh2 != refresh1

    # 旧刷新令牌一次性，重放必须失败
    assert client.post("/api/auth/refresh", json={"refresh_token": refresh1}).status_code == 401

    # 登出后刷新令牌作废
    assert client.post("/api/auth/logout", json={"refresh_token": refresh2}).status_code == 200
    assert client.post("/api/auth/refresh", json={"refresh_token": refresh2}).status_code == 401
    # 伪造刷新令牌
    assert client.post("/api/auth/refresh", json={"refresh_token": "x" * 40}).status_code == 401


def test_change_password_revokes_sessions(client):
    r = client.post("/api/auth/register", json={"email": "pwd@example.com", "password": "Passw0rd!2026"})
    access, refresh = r.json()["access_token"], r.json()["refresh_token"]
    h = {"Authorization": f"Bearer {access}"}

    assert client.post("/api/auth/password", headers=h, json={
        "old_password": "wrong", "new_password": "NewPassw0rd!2026"}).status_code == 400
    ok = client.post("/api/auth/password", headers=h, json={
        "old_password": "Passw0rd!2026", "new_password": "NewPassw0rd!2026"})
    assert ok.status_code == 200
    # 旧刷新令牌全部失效
    assert client.post("/api/auth/refresh", json={"refresh_token": refresh}).status_code == 401
    # 新密码可登录
    assert client.post("/api/auth/login", json={"email": "pwd@example.com", "password": "NewPassw0rd!2026"}).status_code == 200


def test_login_throttle(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "login_max_failures", 3)
    email = "throttle@example.com"
    client.post("/api/auth/register", json={"email": email, "password": "Passw0rd!2026"})
    for _ in range(3):
        assert client.post("/api/auth/login", json={"email": email, "password": "bad-password"}).status_code == 401
    r = client.post("/api/auth/login", json={"email": email, "password": "Passw0rd!2026"})
    assert r.status_code == 429
