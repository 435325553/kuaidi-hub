# -*- coding: utf-8 -*-
"""查询设置：配置物流查询源 Key（快递100 个人版 / 开放平台），保存到 app_settings 立即生效。"""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import AppSetting, User
from ..schemas import TrackTestIn, TrackingSettingsIn
from ..services import tracking

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _mask(v: str) -> str:
    v = (v or "").strip()
    if not v:
        return ""
    if len(v) <= 8:
        return "****"
    return f"{v[:4]}****{v[-4:]}"


def _save(db: Session, key: str, value: str) -> None:
    row = db.get(AppSetting, key)
    if row is None:
        db.add(AppSetting(key=key, value=value))
    else:
        row.value = value


def _payload() -> dict:
    uk = (settings.kuaidi100_user_key or "").strip()
    ok = (settings.kuaidi100_key or "").strip()
    refs = [r.strip() for r in (getattr(settings, "yyb_refs", "") or "").replace("，", ",").split(",") if r.strip()]
    if refs:
        provider = "wxapp"  # 优先走 YYB 微信小程序通道（多账号轮询，免费）
    elif uk:
        provider = "user"
    elif ok:
        provider = "open"
    else:
        provider = "free"
    return {
        "provider": provider,  # wxapp=YYB微信通道 / user=个人版Key / open=开放平台Key / free=免Key公开额度
        "wxapp_enabled": bool(refs),
        "wxapp_accounts": len(refs),
        "wxapp_server": getattr(settings, "yyb_server", ""),
        "user_key_set": bool(uk),
        "user_key_mask": _mask(uk),
        "open_key_set": bool(ok),
        "open_key_mask": _mask(ok),
        "track_ttl_min": settings.track_ttl_min,
    }


@router.get("/tracking")
def get_tracking_settings(_user: User = Depends(get_current_user)):
    return _payload()


@router.put("/tracking")
def put_tracking_settings(
    body: TrackingSettingsIn,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if body.user_key is not None:
        v = body.user_key.strip()
        _save(db, "kuaidi100_user_key", v)
        settings.kuaidi100_user_key = v
    if body.open_key is not None:
        v = body.open_key.strip()
        _save(db, "kuaidi100_key", v)
        settings.kuaidi100_key = v
    db.commit()
    return _payload()


@router.post("/tracking/test")
def test_tracking(body: TrackTestIn, _user: User = Depends(get_current_user)):
    wb = body.waybill.strip().upper()
    ok, payload = tracking.resolve_waybill(wb, body.phone_tail or "")
    if not ok:
        return {"ok": False, "message": str(payload.get("error") or "查询失败")}
    return {
        "ok": True,
        "message": (
            f"查询成功：{payload.get('company_name') or '未知公司'} · "
            f"{payload.get('status_text')} · {len(payload.get('events') or [])} 条轨迹"
        ),
        "company_name": payload.get("company_name") or "",
        "status_text": payload.get("status_text") or "",
        "latest_time": payload.get("latest_time") or "",
        "latest_context": payload.get("latest_context") or "",
    }
