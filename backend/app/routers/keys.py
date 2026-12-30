# -*- coding: utf-8 -*-
"""上报 Key 管理：网页登录后生成 / 查看 / 删除 API Key（明文只在生成时返回一次）。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import ApiKey, User
from ..schemas import ApiKeyCreateIn, ApiKeyCreateOut, ApiKeyOut
from ..security import new_api_key

router = APIRouter(prefix="/api/keys", tags=["keys"])


@router.get("", response_model=list[ApiKeyOut])
def list_keys(_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(ApiKey).order_by(ApiKey.id.desc())).all()
    return [ApiKeyOut.model_validate(r) for r in rows]


@router.post("", response_model=ApiKeyCreateOut)
def create_key(
    body: ApiKeyCreateIn,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    raw, prefix, digest = new_api_key()
    row = ApiKey(name=(body.name or "").strip()[:64] or "上报 Key", key_prefix=prefix, key_hash=digest)
    db.add(row)
    db.commit()
    db.refresh(row)
    out = ApiKeyCreateOut(
        id=row.id, name=row.name, key_prefix=row.key_prefix,
        created_at=row.created_at, last_used_at=row.last_used_at,
        key=raw,  # 明文只在这里返回一次
    )
    return out


@router.delete("/{key_id}")
def delete_key(key_id: int, _user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    row = db.get(ApiKey, key_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Key 不存在")
    db.delete(row)
    db.commit()
    return {"ok": True}
