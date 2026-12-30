# -*- coding: utf-8 -*-
"""用户认证：单密码登录（默认）+ 原邮箱多用户接口保留（单用户模式下不用）。"""
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user, get_local_user
from ..models import AppSetting, RefreshToken, User, utcnow
from ..schemas import (
    ChangeAccessPasswordIn,
    LoginIn,
    LogoutIn,
    PasswordChangeIn,
    PasswordLoginIn,
    PasswordLoginOut,
    RefreshIn,
    RegisterIn,
    TokenPair,
    UserOut,
)
from ..security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_access_password,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])

# 简单的登录失败节流（内存级，够单实例内网部署用）
_fail_lock = threading.Lock()
_failures: dict[str, list[float]] = {}


def _too_many_failures(key: str) -> bool:
    now = time.time()
    with _fail_lock:
        arr = [t for t in _failures.get(key, []) if now - t < settings.login_fail_window_sec]
        _failures[key] = arr
        return len(arr) >= settings.login_max_failures


def _record_failure(key: str) -> None:
    with _fail_lock:
        _failures.setdefault(key, []).append(time.time())


def _clear_failures(key: str) -> None:
    with _fail_lock:
        _failures.pop(key, None)


def _issue_tokens(db: Session, user: User, user_agent: str = "") -> TokenPair:
    access, ttl = create_access_token(user.id)
    raw, digest, expires_at = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id, token_hash=digest, expires_at=expires_at,
            user_agent=(user_agent or "")[:255],
        )
    )
    db.commit()
    return TokenPair(
        access_token=access, refresh_token=raw, expires_in=ttl,
        user=UserOut.model_validate(user),
    )


@router.get("/config")
def auth_config():
    """前端启动时探测：要不要登录、是哪种登录。"""
    return {"password_login": settings.password_login, "single_user": settings.single_user}


@router.post("/login-password", response_model=PasswordLoginOut)
def login_password(body: PasswordLoginIn, request: Request, db: Session = Depends(get_db)):
    """单密码登录：只输访问密码，不发邮箱/注册。登录态有效期 KUAIDI_AUTH_TTL_DAYS 天。"""
    if not settings.password_login:
        raise HTTPException(status_code=400, detail="未开启密码登录")
    key = "pwd:" + (request.client.host if request.client else "unknown")
    if _too_many_failures(key):
        raise HTTPException(status_code=429, detail="尝试次数过多，请稍后再试")
    if not verify_access_password(body.password):
        _record_failure(key)
        raise HTTPException(status_code=401, detail="访问密码不正确")
    _clear_failures(key)
    user = get_local_user(db)
    token, ttl = create_access_token(user.id, ttl_sec=settings.auth_ttl_days * 86400)
    return PasswordLoginOut(access_token=token, expires_in=ttl, user=UserOut.model_validate(user))


@router.post("/change-password")
def change_access_password(
    body: ChangeAccessPasswordIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """网页修改访问密码：新密码 bcrypt 哈希写入 app_settings，优先于环境变量初始密码。"""
    if not settings.password_login:
        raise HTTPException(status_code=400, detail="当前未开启密码登录")
    if not verify_access_password(body.old_password):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if body.old_password == body.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同")
    new_hash = hash_password(body.new_password)
    row = db.get(AppSetting, "access_password_hash")
    if row is None:
        db.add(AppSetting(key="access_password_hash", value=new_hash))
    else:
        row.value = new_hash
    db.commit()
    settings.password_override_hash = new_hash
    return {"ok": True, "message": "访问密码已修改，下次登录请用新密码"}


@router.post("/register", response_model=TokenPair, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    exists = db.scalar(select(User).where(User.email == email))
    if exists:
        raise HTTPException(status_code=409, detail="该邮箱已注册")
    user = User(
        email=email,
        username=(body.username or "").strip() or email.split("@")[0],
        password_hash=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return _issue_tokens(db, user, request.headers.get("user-agent", ""))


@router.post("/login", response_model=TokenPair)
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if _too_many_failures(email):
        raise HTTPException(status_code=429, detail="尝试次数过多，请稍后再试")
    user = db.scalar(select(User).where(User.email == email))
    if not user or not verify_password(body.password, user.password_hash):
        _record_failure(email)
        raise HTTPException(status_code=401, detail="邮箱或密码不正确")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="账号已停用")
    _clear_failures(email)
    return _issue_tokens(db, user, request.headers.get("user-agent", ""))


@router.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)):
    digest = hash_refresh_token(body.refresh_token)
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == digest))
    now = utcnow()
    if not row or row.revoked_at is not None or row.expires_at <= now:
        raise HTTPException(status_code=401, detail="刷新凭证无效或已过期，请重新登录")
    user = db.get(User, row.user_id)
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="账号不可用")
    # 轮换：旧刷新令牌立即作废，防止重放
    row.revoked_at = now
    db.commit()
    return _issue_tokens(db, user, request.headers.get("user-agent", ""))


@router.post("/logout")
def logout(body: LogoutIn, db: Session = Depends(get_db)):
    if body.refresh_token:
        digest = hash_refresh_token(body.refresh_token)
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.token_hash == digest, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        db.commit()
    return {"ok": True}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return UserOut.model_validate(user)


@router.post("/password")
def change_password(
    body: PasswordChangeIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=400, detail="原密码不正确")
    if body.old_password == body.new_password:
        raise HTTPException(status_code=400, detail="新密码不能与原密码相同")
    user.password_hash = hash_password(body.new_password)
    # 改密后让所有已签发刷新令牌失效，迫使其他设备重新登录
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()
    return {"ok": True, "message": "密码已更新，请重新登录"}
