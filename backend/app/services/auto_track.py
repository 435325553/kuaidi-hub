# -*- coding: utf-8 -*-
"""容器内定时查物流：每 N 小时扫一次在途有单号包裹，串行低频调用 sync_waybill。"""
from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import timedelta

from sqlalchemy import or_, select

from ..config import settings
from ..database import SessionLocal
from ..models import Package, utcnow
from .packages import sync_waybill

logger = logging.getLogger("kuaidi.auto_track")
if not logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def candidate_rows(db, now=None, ttl_min: int | None = None):
    """待刷新包裹：(user_id, pkg_id, waybill, phone_tail 原始手机号)。

    只查有单号的在途实物；已签收/拒签不查；TTL 内刚查过的跳过。
    """
    now = now or utcnow()
    ttl = settings.track_ttl_min if ttl_min is None else ttl_min
    cutoff = now - timedelta(minutes=ttl)
    stmt = (
        select(Package.user_id, Package.id, Package.waybill, Package.receiver_phone)
        .where(
            Package.order_type != "虚拟卡券",
            Package.waybill.is_not(None),
            Package.waybill != "",
            Package.state.notin_((3, 9)),
            or_(Package.last_tracked_at.is_(None), Package.last_tracked_at < cutoff),
        )
        .order_by(Package.id)
    )
    return db.execute(stmt).all()


def run_once(gap_sec: float | None = None) -> dict:
    """跑一轮定时查询；每条独立事务，串行间隔避免触发上游每分钟限频。"""
    gap = settings.auto_track_gap_sec if gap_sec is None else gap_sec
    with SessionLocal() as db:
        rows = candidate_rows(db)
    ok_n = fail_n = 0
    for idx, (user_id, pid, wb, _phone) in enumerate(rows):
        if idx and gap > 0:
            time.sleep(gap)
        try:
            with SessionLocal() as db:
                pkg = db.get(Package, pid)
                if not pkg or pkg.user_id != user_id or not (pkg.waybill or "").strip():
                    continue
                tail = re.sub(r"\D", "", pkg.receiver_phone or "")[-4:]
                ok, _, err = sync_waybill(
                    db, user_id, pkg.waybill, tail, pkg.account_id, source="auto", pkg=pkg
                )
                if ok:
                    ok_n += 1
                else:
                    fail_n += 1
                    logger.info("auto_track miss %s: %s", pkg.waybill, err)
        except Exception:
            fail_n += 1
            logger.exception("auto_track error %s", wb)
    logger.info("auto_track round: candidates=%d ok=%d failed=%d", len(rows), ok_n, fail_n)
    return {"checked": len(rows), "ok": ok_n, "failed": fail_n}


async def auto_track_loop() -> None:
    """常驻后台循环：启动后延时跑首轮，之后每 auto_track_interval_hours 小时一轮。"""
    await asyncio.sleep(settings.auto_track_start_delay_sec)
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            logger.exception("auto_track round crashed")
        await asyncio.sleep(settings.auto_track_interval_hours * 3600)
