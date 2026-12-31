# -*- coding: utf-8 -*-
from datetime import datetime, timezone

from .schemas import PackageOut
from .services.tracking import card_status, is_card_issued, no_waybill_status, normalize_status, state_group


def to_package_out(p) -> PackageOut:
    is_card = (p.order_type or "") == "虚拟卡券"
    status = (p.status_text or "").strip()
    order_status = (p.order_status or "").strip()
    if is_card:
        # 卡券状态跟随订单真实状态：待发货就是待发货，已兑换/已完成/有卡密才是已发放
        has_cred = bool((p.card_no or "").strip() or (p.card_pin or "").strip())
        status_text = card_status(order_status, status, has_cred)
        order_status = status_text
        if status_text in ("已取消", "已过期"):
            group = "rejected"
        elif is_card_issued(status_text):
            group = "done"
        else:
            group = "moving"
    elif not (p.waybill or "").strip():
        # 没有物流单号：App 写的「已完成」只代表订单流程走完，不代表已签收。
        # 按收货地址/发货时间/订单状态推断真实物流阶段，订单状态也只显示这个推断结果
        status_text, st = no_waybill_status(order_status, p.receiver_address or "",
                                            p.ship_time or "", status)
        order_status = status_text
        group = "done" if st == 3 else ("rejected" if st == 9 else "moving")
    else:
        # 物流件统一成真实状态：已完成 → 已签收，派送 → 待签收
        status_text = normalize_status(status, p.state)
        # 订单状态同样归一，避免列表里又出现「已完成」
        order_status = normalize_status(order_status) if order_status else ""
        # 订单状态不能和物流状态打架：
        # 1) 实际还在待取件/待签收，订单状态却显示已签收 → 跟随物流状态；
        # 2) 还没有真实签收（state 不在已签收组），订单状态不能显示「已签收」→ 跟随物流状态
        if (p.state in (5, 10) or p.state not in (3,)) and status_text and order_status == "已签收":
            order_status = status_text
        group = state_group(p.state, p.pickup_code or "")
    # 没有物流单号时不展示快递公司：公司名多为 App 瞎填/占位（如 0000 对应的“顺丰速运”），属假信息
    show_company = is_card or bool((p.waybill or "").strip())
    return PackageOut(
        id=p.id,
        waybill=p.waybill,
        company_code=(p.company_code or "") if show_company else "",
        company_name=(p.company_name or "") if show_company else "",
        state=p.state,
        status_text=status_text,
        group=group,
        latest_context=p.latest_context or "",
        latest_time=p.latest_time or "",
        pickup_code=p.pickup_code or "",
        eta=p.eta or "",
        source=p.source or "",
        note=p.note or "",
        account_id=p.account_id,
        platform=p.platform or "",
        item_name=p.item_name or "",
        order_no=p.order_no or "",
        order_status=order_status,
        order_source=p.order_source or "",
        order_time=p.order_time or "",
        cost=p.cost or "",
        delivery_method=p.delivery_method or "",
        ship_time=p.ship_time or "",
        receiver_name=p.receiver_name or "",
        receiver_phone=p.receiver_phone or "",
        receiver_address=p.receiver_address or "",
        source_app=p.source_app or "",
        source_package=p.source_package or "",
        source_account=p.source_account or "",
        order_type=p.order_type or "",
        device_id=p.device_id or "",
        report_time=p.report_time or "",
        amount_fen=p.amount_fen or 0,
        card_brand=p.card_brand or "",
        card_face_value=p.card_face_value or "",
        card_no=p.card_no or "",
        card_pin=p.card_pin or "",
        card_validity=p.card_validity or "",
        first_seen_at=p.first_seen_at,
        updated_at=p.updated_at,
        last_tracked_at=p.last_tracked_at,
    )


def iso_utc(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc).isoformat()
