# -*- coding: utf-8 -*-
"""取件来源账号管理 + 数据源目录 + 手动同步。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Package, PlatformAccount, User, utcnow
from ..schemas import AccountIn, AccountOut
from ..services import packages as pkg_svc
from ..services.adapters import catalog, get_adapter
from ..services.adapters.base import AdapterError

router = APIRouter(prefix="/api", tags=["accounts"])


@router.get("/sources")
def list_sources(user: User = Depends(get_current_user)):
    """数据源目录：前端据此渲染「可绑定来源」，maturity 标明成熟度。"""
    return {"items": catalog()}


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(PlatformAccount).where(PlatformAccount.user_id == user.id).order_by(PlatformAccount.id)
    ).all()
    return [AccountOut.model_validate(r) for r in rows]


@router.post("/accounts", response_model=AccountOut, status_code=201)
def add_account(body: AccountIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    adapter = get_adapter(body.platform)
    if not adapter:
        raise HTTPException(status_code=400, detail="不支持的来源平台")
    acc = PlatformAccount(
        user_id=user.id, platform=body.platform,
        alias=(body.alias or body.phone or adapter.label).strip(),
        phone=body.phone.strip(), status="new",
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return AccountOut.model_validate(acc)


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """软解绑：删账号，已抓到的包裹保留（account_id 置空），历史不丢。"""
    acc = db.get(PlatformAccount, account_id)
    if not acc or acc.user_id != user.id:
        raise HTTPException(status_code=404, detail="账号不存在")
    db.execute(
        Package.__table__.update()
        .where(Package.user_id == user.id, Package.account_id == account_id)
        .values(account_id=None)
    )
    db.delete(acc)
    db.commit()
    return {"ok": True}


@router.post("/accounts/{account_id}/sync")
def sync_account(account_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = db.get(PlatformAccount, account_id)
    if not acc or acc.user_id != user.id:
        raise HTTPException(status_code=404, detail="账号不存在")
    adapter = get_adapter(acc.platform)
    if not adapter:
        raise HTTPException(status_code=400, detail="不支持的来源平台")
    try:
        parcels = adapter.sync(acc)
    except AdapterError as e:
        acc.status = "error"
        acc.message = str(e)[:250]
        db.commit()
        raise HTTPException(status_code=400, detail=str(e)) from e

    added = updated = invalid = 0
    for rp in parcels[:100]:
        ok, pkg, _err = pkg_svc.sync_waybill(
            db, user.id, rp.waybill, "", account_id=acc.id,
            source=acc.platform, note=rp.note,
        )
        if ok:
            if pkg.first_seen_at and (utcnow() - pkg.first_seen_at).total_seconds() < 3600:
                added += 1
            else:
                updated += 1
        else:
            invalid += 1
    acc.status = "online"
    acc.last_sync_at = utcnow()
    acc.message = f"识别 {len(parcels)} 个单号，新增 {added}，更新 {updated}，无效 {invalid}"
    db.commit()
    return {"ok": True, "found": len(parcels), "added": added, "updated": updated, "invalid": invalid}
