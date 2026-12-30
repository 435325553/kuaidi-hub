# -*- coding: utf-8 -*-
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import ApiKey, User, utcnow
from .security import TokenError, decode_access_token, hash_api_key

_bearer = HTTPBearer(auto_error=False)

LOCAL_USER_EMAIL = "local@kuaidi.hub"


def _unauthorized(detail: str = "未登录或登录已过期") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_local_user(db: Session) -> User:
    """单用户模式的本机账号：不存在就创建，所有数据都挂在它名下。"""
    user = db.scalar(select(User).where(User.email == LOCAL_USER_EMAIL))
    if user is None:
        user = User(email=LOCAL_USER_EMAIL, username="本机", password_hash="!", is_active=True)
        db.add(user)
        db.commit()
        db.refresh(user)
    return user


def _user_by_api_key(db: Session, raw: str) -> User | None:
    """按网页生成的上报 Key 找用户；无效返回 None。顺带记录最后使用时间（1 分钟内不重复写库）。"""
    row = db.scalar(select(ApiKey).where(ApiKey.key_hash == hash_api_key(raw)))
    if row is None:
        return None
    now = utcnow()
    if row.last_used_at is None or (now - row.last_used_at).total_seconds() > 60:
        row.last_used_at = now
        db.commit()
    return get_local_user(db)


def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
    api_key: str | None = Header(default=None, alias="X-Api-Key"),
) -> User:
    # 单密码登录模式：网页带 Bearer token；上报脚本带 X-Api-Key（网页「上报 Key」页生成）
    if settings.password_login:
        if api_key:
            user = _user_by_api_key(db, api_key)
            if user is not None:
                return user
            if cred is None or not cred.credentials:
                raise _unauthorized("上报 Key 无效或已删除")
        if cred is None or not cred.credentials:
            raise _unauthorized()
        try:
            payload = decode_access_token(cred.credentials)
        except TokenError as e:
            raise _unauthorized(str(e)) from e
        user = db.get(User, int(payload["sub"]))
        if not user or not user.is_active:
            raise _unauthorized()
        return user
    if settings.single_user:
        return get_local_user(db)
    if cred is None or not cred.credentials:
        raise _unauthorized()
    try:
        payload = decode_access_token(cred.credentials)
    except TokenError as e:
        raise _unauthorized(str(e)) from e
    user = db.get(User, int(payload["sub"]))
    if not user or not user.is_active:
        raise _unauthorized()
    return user
