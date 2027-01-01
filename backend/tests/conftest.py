# -*- coding: utf-8 -*-
"""测试环境：独立临时 SQLite，注入固定 JWT 密钥，任何测试都不会碰真实 data/。"""
import os
import pathlib
import shutil
import tempfile

_TMP = tempfile.mkdtemp(prefix="kuaidi_test_")
os.environ["KUAIDI_DATA_DIR"] = _TMP
os.environ["KUAIDI_DATABASE_URL"] = "sqlite:///" + (pathlib.Path(_TMP) / "test.db").as_posix()
os.environ["KUAIDI_JWT_SECRET"] = "unit-test-secret-" + "x" * 32
# 测试环境保留多用户+登录校验，用来覆盖鉴权与越权隔离
os.environ["KUAIDI_SINGLE_USER"] = "0"
# 测试不访问真实 YYB / 快递100：暴露到 wxapp_track 的 YYB 通道关闭
os.environ["KUAIDI_YYB_REFS"] = ""
# 单元测试不启动容器内的常驻定时查询循环
os.environ["KUAIDI_AUTO_TRACK_ENABLED"] = "0"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def _cleanup():
    yield
    shutil.rmtree(_TMP, ignore_errors=True)


_seen_emails: set[str] = set()


@pytest.fixture()
def new_user(client):
    """注册一个全新用户，返回 (headers, tokens)。每次调用邮箱唯一。"""
    import uuid

    def _make(password: str = "Passw0rd!2026"):
        email = f"u{uuid.uuid4().hex[:10]}@example.com"
        r = client.post("/api/auth/register", json={"email": email, "password": password})
        assert r.status_code == 201, r.text
        data = r.json()
        return {"Authorization": f"Bearer {data['access_token']}"}, data, email

    return _make
