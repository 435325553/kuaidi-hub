# -*- coding: utf-8 -*-
from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import and_, false, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Package, PlatformAccount, TrackEvent, User, utcnow
from ..services import tracking

router = APIRouter(prefix="/api", tags=["stats"])

CARD_CT = "虚拟卡券"
SIGNED_OR_REJECTED = tracking.GROUP_SIGNED | tracking.GROUP_REJECTED
# 虚拟卡券只在列表里保留近 N 天（默认 2 天），避免越积越多
CARD_VISIBLE_DAYS = 2
CARD_PENDING_TEXT = ("待发货", "待发放", "待激活", "运输中", "待签收", "待揽收", "已揽收", "待取件")
CARD_ISSUED_TEXT = ("已发放", "已使用", "已过期")


def card_visible_cutoff():
    return utcnow() - timedelta(days=CARD_VISIBLE_DAYS)


def card_visible_cond():
    """卡券可见条件：近 2 天内入库。"""
    return Package.first_seen_at >= card_visible_cutoff()


def card_state_cond(state: str):
    """卡券类型下的细分状态：待发放 / 已发放；其它物流状态对卡券无意义返回 false()。"""
    text = func.coalesce(Package.status_text, "")
    no_cred = and_(func.coalesce(Package.card_no, "") == "", func.coalesce(Package.card_pin, "") == "")
    pending = and_(no_cred, text.in_(CARD_PENDING_TEXT))
    issued = or_(~no_cred, ~text.in_(CARD_PENDING_TEXT))
    if state == "pending":
        return pending
    if state == "signed":
        return issued
    if state in ("all", "card"):
        return None
    return false()


def status_filters():
    """各状态分组条件（概览统计与列表筛选共用，保证口径一致）。

    关键点：待发货 / 运输中 等不能只看「有没有物流单号」。现在存在「已发货但没单号」的实物
    （如 App 把运单号填成占位 0000），它们是一条已发货记录，不能被算进「待发货」，
    所以要结合 state 判断：
      - 待发货：无单号 且 state=0（真正还没发货）；
      - 运输中：state 属于在途分组，且排除「无单号 + state=0」的真待发货。
    """
    physical = Package.order_type != CARD_CT
    # 真正未发货：无单号且状态还是 0（待揽收/待发货）
    truly_pending = and_(Package.waybill == "", Package.state == 0)
    return {
        "card": Package.order_type == CARD_CT,
        "pending": and_(physical, truly_pending),
        "moving": and_(physical, Package.state.in_(tracking.GROUP_TRANSIT), ~truly_pending),
        "delivering": and_(physical, Package.state.in_(tracking.GROUP_DELIVERING)),
        "pickup": and_(physical,
                       or_(Package.state.in_(tracking.GROUP_PICKUP),
                           and_(Package.pickup_code != "", Package.state.notin_(SIGNED_OR_REJECTED)))),
        "signed": and_(physical, Package.state.in_(tracking.GROUP_SIGNED)),
        "rejected": and_(physical, Package.state.in_(tracking.GROUP_REJECTED)),
        "done": and_(physical, Package.state.in_(tracking.GROUP_DONE)),
    }


@router.get("/overview")
def overview(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    uid = user.id
    conds = status_filters()

    def count(cond=None):
        stmt = select(func.count()).select_from(Package).where(Package.user_id == uid)
        if cond is not None:
            stmt = stmt.where(cond)
        return db.scalar(stmt) or 0

    total = count()
    accounts = db.scalar(
        select(func.count()).select_from(PlatformAccount).where(PlatformAccount.user_id == uid)
    ) or 0
    events = db.scalar(
        select(func.count()).select_from(TrackEvent).where(TrackEvent.user_id == uid)
    ) or 0
    latest = db.scalar(
        select(func.max(Package.updated_at)).where(Package.user_id == uid)
    )
    return {
        "summary": {
            "total": total,
            "physical": count(Package.order_type != CARD_CT),
            "pending": count(conds["pending"]),
            "moving": count(conds["moving"]),
            "delivering": count(conds["delivering"]),
            "pickup": count(conds["pickup"]),
            "signed": count(conds["signed"]),
            "rejected": count(conds["rejected"]),
            # 卡券只统计近 2 天，与列表口径一致
            "card": count(and_(Package.order_type == CARD_CT, card_visible_cond())),
            "card_pending": count(and_(Package.order_type == CARD_CT, card_visible_cond(),
                                       card_state_cond("pending"))),
        },
        "accounts": accounts,
        "events": events,
        "last_updated": latest.isoformat() + "Z" if latest else None,
    }
