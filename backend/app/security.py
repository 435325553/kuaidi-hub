# -*- coding: utf-8 -*-
"""认证原语：bcrypt 密码哈希 + JWT 访问令牌 + 不透明刷新令牌 + 上报 API Key。"""
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from .config import settings


class TokenError(Exception):
    pass


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: int, ttl_sec: int | None = None) -> tuple[str, int]:
    now = datetime.now(timezone.utc)
    ttl = ttl_sec if ttl_sec is not None else settings.access_ttl_min * 60
    payload = {
        "sub": str(user_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=ttl)).timestamp()),
        "jti": secrets.token_urlsafe(8),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_alg), ttl


def decode_access_token(token: str) -> dict:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_alg])
    except jwt.ExpiredSignatureError as e:
        raise TokenError("登录已过期") from e
    except jwt.InvalidTokenError as e:
        raise TokenError("无效的登录凭证") from e
    if payload.get("type") != "access" or not payload.get("sub"):
        raise TokenError("无效的登录凭证")
    return payload


def new_refresh_token() -> tuple[str, str, datetime]:
    """返回 (原始 token, sha256 摘要, 过期时间)。原始 token 只返回给客户端，库中只存摘要。"""
    raw = secrets.token_urlsafe(48)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    expires = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=settings.refresh_ttl_days)
    return raw, digest, expires


def hash_refresh_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verify_access_password(password: str) -> bool:
    """校验访问密码：网页改过密码用库里的 bcrypt 哈希，否则用环境变量里的初始密码。"""
    if settings.password_override_hash:
        return verify_password(password, settings.password_override_hash)
    expected = settings.auth_password
    return bool(expected) and hmac.compare_digest(password.encode("utf-8"), expected.encode("utf-8"))


def new_api_key() -> tuple[str, str, str]:
    """生成上报 API Key，返回 (明文 key, 展示前缀, sha256 摘要)。明文只在生成时返回一次。"""
    raw = "kd_" + secrets.token_hex(24)
    return raw, raw[:11], hashlib.sha256(raw.encode("utf-8")).hexdigest()


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()
