# -*- coding: utf-8 -*-
"""包裹相关接口：列表 / 详情 / 导入 / 单号查询 / 刷新 / 导出。所有查询强制按 user_id 隔离。"""
import io
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..deps import get_current_user
from ..models import Package, TrackEvent, User, utcnow
from ..schemas import (
    EventOut,
    ImportIn,
    ImportResult,
    PackageListOut,
    PackageOut,
    PackagePatchIn,
    ReportIn,
    ReportResult,
    TrackIn,
)
from ..serializers import to_package_out
from ..services import packages as svc
from ..services import tracking
from .stats import CARD_CT, card_state_cond, card_visible_cond, status_filters

router = APIRouter(prefix="/api/packages", tags=["packages"])


def _filtered_query(user_id: int, state: str, q: str, account_id: int | None, kind: str = "all"):
    """列表筛选。

    kind: all / physical（实物快递）/ card（虚拟卡券，仅近 2 天）。
    state:
      - all：默认视图，**不显示已签收的实物**，卡券仅近 2 天；
      - signed：单选已签收，仍能看到已签收实物（不受默认隐藏影响）；
      - 其它状态：按真实物流状态筛选（卡券不参与）；
      - 卡券类型下：all=全部卡券，pending=待发放，signed=已发放。
    """
    if state == "card":  # 兼容旧参数 ?state=card
        state, kind = "all", "card"
    stmt = select(Package).where(Package.user_id == user_id)
    conds = status_filters()
    if kind == "card":
        stmt = stmt.where(Package.order_type == CARD_CT, card_visible_cond())
        ccond = card_state_cond(state)
        if ccond is not None:
            stmt = stmt.where(ccond)
    else:
        if kind == "physical":
            stmt = stmt.where(Package.order_type != CARD_CT)
        if state == "all":
            # 卡券仅近 2 天可见；已签收实物默认收起（切到「已签收」才显示）
            stmt = stmt.where(or_(Package.order_type != CARD_CT, card_visible_cond()))
            stmt = stmt.where(or_(Package.order_type == CARD_CT, ~Package.state.in_(tracking.GROUP_SIGNED)))
        else:
            cond = conds.get(state)
            if cond is not None:
                stmt = stmt.where(cond)
    if account_id is not None:
        stmt = stmt.where(Package.account_id == account_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Package.waybill.ilike(like),
                Package.company_name.ilike(like),
                Package.latest_context.ilike(like),
                Package.note.ilike(like),
                Package.platform.ilike(like),
                Package.source_app.ilike(like),
                Package.source_account.ilike(like),
                Package.item_name.ilike(like),
                Package.order_no.ilike(like),
                Package.receiver_name.ilike(like),
                Package.receiver_phone.ilike(like),
                Package.card_brand.ilike(like),
                Package.card_no.ilike(like),
            )
        )
    return stmt


@router.get("", response_model=PackageListOut)
def list_packages(
    state: str = Query("all", pattern="^(all|pending|moving|delivering|pickup|signed|rejected|card|done)$"),
    kind: str = Query("all", pattern="^(all|physical|card)$"),
    q: str = Query("", max_length=64),
    account_id: int | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    base = _filtered_query(user.id, state, q, account_id, kind)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Package.updated_at.desc(), Package.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return PackageListOut(
        total=total, page=page, page_size=page_size,
        items=[to_package_out(r) for r in rows],
    )


@router.get("/export")
def export_packages(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Package).where(Package.user_id == user.id).order_by(Package.updated_at.desc())
    ).all()
    wb = Workbook()
    ws = wb.active
    ws.title = "快递清单"
    ws.append([
        "快递公司", "快递单号", "当前状态", "最新轨迹", "取件码", "预计到货",
        "来源 App", "App 账号", "订单类型", "平台", "商品", "订单编号", "订单状态", "订单来源",
        "下单时间", "消耗", "配送方式", "发货时间", "收货人", "收货电话", "收货地址",
        "卡券品牌", "卡券面值", "卡号", "卡密", "有效期", "金额(元)", "设备 ID",
        "上报时间", "数据来源", "备注", "首次入库", "更新时间",
    ])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="FF6A00")
        c.alignment = Alignment(horizontal="center")
    for p in rows:
        is_card = (p.order_type or "") == "虚拟卡券"
        if is_card:
            has_cred = bool((p.card_no or "").strip() or (p.card_pin or "").strip())
            p_status = tracking.card_status(p.order_status, p.status_text, has_cred)
            p_order_status = p_status
        elif not (p.waybill or "").strip():
            p_status, _ = tracking.no_waybill_status(
                p.order_status or "", p.receiver_address or "", p.ship_time or "", p.status_text or ""
            )
            p_order_status = p_status
        else:
            p_status = tracking.normalize_status(p.status_text, p.state)
            p_order_status = tracking.normalize_status(p.order_status) if (p.order_status or "").strip() else ""
        ws.append([
            p.company_name, p.waybill, p_status, (p.latest_context or "")[:200],
            p.pickup_code, p.eta,
            p.source_app, p.source_account, p.order_type, p.platform, p.item_name, p.order_no, p_order_status, p.order_source,
            p.order_time, p.cost, p.delivery_method, p.ship_time,
            p.receiver_name, p.receiver_phone, p.receiver_address,
            p.card_brand, p.card_face_value, p.card_no, p.card_pin, p.card_validity,
            round((p.amount_fen or 0) / 100, 2) if p.amount_fen else "",
            p.device_id, p.report_time,
            p.source, p.note,
            p.first_seen_at.strftime("%Y-%m-%d %H:%M:%S"),
            p.updated_at.strftime("%Y-%m-%d %H:%M:%S"),
        ])
    for i, w in enumerate(
        [14, 18, 10, 60, 12, 22, 14, 18, 10, 12, 26, 14, 10, 12, 20, 12, 12, 20, 12, 14, 40,
         12, 10, 22, 22, 12, 10, 14, 20, 10, 20, 20, 20], 1
    ):
        ws.column_dimensions[chr(64 + i) if i <= 26 else "A" + chr(64 + i - 26)].width = w

    ws2 = wb.create_sheet("轨迹历史")
    ws2.append(["快递单号", "轨迹时间", "轨迹内容", "入库时间"])
    for c in ws2[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="FF6A00")
        c.alignment = Alignment(horizontal="center")
    events = db.scalars(
        select(TrackEvent).where(TrackEvent.user_id == user.id).order_by(TrackEvent.id.desc()).limit(20000)
    ).all()
    for e in events:
        ws2.append([e.waybill, e.ev_time, e.context, e.created_at.strftime("%Y-%m-%d %H:%M:%S")])
    for i, w in enumerate([24, 20, 80, 20], 1):
        ws2.column_dimensions[chr(64 + i)].width = w

    bio = io.BytesIO()
    wb.save(bio)
    fname = f"kuaidi_export_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
    return Response(
        content=bio.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/{pkg_id}", response_model=PackageOut)
def get_package(pkg_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pkg = db.get(Package, pkg_id)
    if not pkg or pkg.user_id != user.id:
        raise HTTPException(status_code=404, detail="包裹不存在")
    return to_package_out(pkg)


@router.patch("/{pkg_id}", response_model=PackageOut)
def patch_package(
    pkg_id: int, body: PackagePatchIn,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    pkg = db.get(Package, pkg_id)
    if not pkg or pkg.user_id != user.id:
        raise HTTPException(status_code=404, detail="包裹不存在")
    pkg.note = body.note.strip()
    pkg.updated_at = utcnow()
    db.commit()
    db.refresh(pkg)
    return to_package_out(pkg)


@router.delete("/{pkg_id}")
def delete_package(pkg_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pkg = db.get(Package, pkg_id)
    if not pkg or pkg.user_id != user.id:
        raise HTTPException(status_code=404, detail="包裹不存在")
    db.delete(pkg)
    if pkg.waybill:
        db.execute(
            TrackEvent.__table__.delete().where(
                TrackEvent.user_id == user.id, TrackEvent.waybill == pkg.waybill
            )
        )
    db.commit()
    return {"ok": True}


@router.get("/{pkg_id}/events", response_model=list[EventOut])
def package_events(pkg_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pkg = db.get(Package, pkg_id)
    if not pkg or pkg.user_id != user.id:
        raise HTTPException(status_code=404, detail="包裹不存在")
    rows = db.scalars(
        select(TrackEvent)
        .where(TrackEvent.user_id == user.id, TrackEvent.waybill == pkg.waybill)
        .order_by(TrackEvent.ev_time.desc(), TrackEvent.id.desc())
    ).all()
    return [EventOut(context=r.context, ev_time=r.ev_time, created_at=r.created_at) for r in rows]


@router.post("/track", response_model=PackageOut)
def track_single(body: TrackIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.account_id is not None:
        from ..models import PlatformAccount

        acc = db.get(PlatformAccount, body.account_id)
        if not acc or acc.user_id != user.id:
            raise HTTPException(status_code=404, detail="来源账号不存在")
    ok, pkg, err = svc.sync_waybill(
        db, user.id, body.waybill, body.phone_tail, body.account_id, source="manual"
    )
    if not ok:
        raise HTTPException(status_code=422, detail=err or "查询不到该单号，请确认单号是否正确")
    return to_package_out(pkg)


@router.post("/report", response_model=ReportResult)
def report_package(body: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """统一上报接口：实物快递（已发货 / 未发货）和虚拟卡券共用一套字段，一次上报即可。

    去重规则（多字段联合判断）：
    - 实物已发货：快递公司 + 物流单号（公司没传时 `?|单号`，查到公司后自动规整并合并）
    - 实物未发货（无单号）：来源 App + 订单编号（PEND:app|order_no），发货后补单号自动合并升级
    - 虚拟卡券：来源 App + 订单编号（CARD:app|order_no）
    同一去重键重复上报 = 合并更新，空字段不覆盖已有值。
    """
    CARD = "虚拟卡券"
    PHYS = "实物快递"

    wb = body.waybill.strip().upper()
    order_no = body.order_no.strip()
    source_app = body.source_app.strip()
    otype_in = body.order_type.strip()
    # 公司名归一（圆通 -> 圆通速递），参与去重，避免简称/全称各存一条
    company_name = svc.canonical_company(body.company_name.strip())
    ck = svc.norm_company_key("", company_name)
    # 占位/无效单号（如客户端把物流信息写成「0000」）不能当真实单号，也不阻断整条上报：
    # 清空后按「未发货」路径继续更新订单状态、发货时间等字段，避免已发货状态永远更新不进来
    placeholder_wb = bool(
        wb and (len(wb) < 6 or re.fullmatch(r"0+", wb) or wb in {"无", "NONE", "NULL", "-", "—"})
    )
    if placeholder_wb:
        wb = ""
    has_wb = bool(wb)
    if not has_wb:
        if not order_no:
            raise HTTPException(status_code=422, detail="没有物流单号时，必须填订单编号 order_no（用于去重）")
        if not source_app:
            raise HTTPException(status_code=422, detail="没有物流单号时，必须填来源 App source_app（用于去重）")

    has_card_fields = any(
        (getattr(body, f) or "").strip()
        for f in ("card_brand", "card_face_value", "card_no", "card_pin", "card_validity")
    )
    if has_wb:
        is_card = False
        is_pending = False
        otype = PHYS
    elif otype_in == CARD or (otype_in != PHYS and has_card_fields):
        is_card, is_pending, otype = True, False, CARD
    else:
        # 实物快递但还没发货：没有单号，先按「来源 App + 订单编号」占位
        is_card, is_pending, otype = False, True, PHYS

    now = utcnow()

    if is_card:
        pkg = db.scalar(
            select(Package).where(Package.user_id == user.id, Package.dedupe_key == svc.card_dedupe_key(source_app, order_no))
        )
        if pkg is None:
            pkg = Package(
                user_id=user.id, dedupe_key=svc.card_dedupe_key(source_app, order_no), waybill="",
                source="report", first_seen_at=now,
            )
            db.add(pkg)
    elif is_pending:
        pkey = svc.pending_dedupe_key(source_app, order_no)
        pkg = db.scalar(select(Package).where(Package.user_id == user.id, Package.dedupe_key == pkey))
        if pkg is None:
            # 之前已经带单号报过同 App 同订单的实物：认领那条，不重复建
            cands = db.scalars(
                select(Package).where(
                    Package.user_id == user.id, Package.source_app == source_app, Package.order_no == order_no,
                    Package.dedupe_key.not_like(f"{svc.CARD_PREFIX}%"),
                )
            ).all()
            if len(cands) == 1:
                pkg = cands[0]
        if pkg is None:
            pkg = Package(
                user_id=user.id, dedupe_key=svc.unique_key(db, user.id, pkey), waybill="",
                source="report", first_seen_at=now,
            )
            db.add(pkg)
    else:
        pkg = None
        if ck:
            # 明确给了快递公司：按 公司|单号 精确匹配，再兜底匹配公司未知/未发货占位的记录
            pkg = db.scalar(
                select(Package).where(Package.user_id == user.id, Package.dedupe_key == f"{ck}|{wb}")
            )
            if pkg is None and company_name:
                pkg = db.scalar(
                    select(Package).where(
                        Package.user_id == user.id, Package.waybill == wb, Package.company_name == company_name
                    )
                )
            if pkg is None:
                pkg = db.scalar(
                    select(Package).where(
                        Package.user_id == user.id, Package.waybill == wb,
                        or_(Package.dedupe_key == f"{svc.UNKNOWN_COMPANY}|{wb}", Package.dedupe_key == wb),
                    )
                )
        else:
            # 没给公司（很多 App 不上报快递公司）：先认领未发货占位 / 同 App 同订单 / 同单号唯一记录，
            # 都不命中才新建 ?|单号；之后查到公司会自动规整成 公司|单号 并合并
            if order_no:
                cands = db.scalars(
                    select(Package).where(
                        Package.user_id == user.id, Package.order_no == order_no, Package.waybill == wb,
                        Package.dedupe_key.not_like(f"{svc.CARD_PREFIX}%"),
                    )
                ).all()
                if len(cands) == 1:
                    pkg = cands[0]
            if pkg is None:
                pkg = svc.find_waybill_package(db, user.id, wb)
        if pkg is None and order_no and source_app:
            # 先报过「未发货」，现在补单号：认领那条占位记录
            pkg = db.scalar(
                select(Package).where(
                    Package.user_id == user.id, Package.dedupe_key == svc.pending_dedupe_key(source_app, order_no)
                )
            )
        if pkg is None:
            key = svc.waybill_dedupe_key(wb, "", company_name)
            pkg = Package(
                user_id=user.id, dedupe_key=svc.unique_key(db, user.id, key), waybill=wb,
                source="report", first_seen_at=now,
            )
            db.add(pkg)
            db.flush()
        elif not pkg.waybill:
            # 占位记录补上单号：去重键在下面统一升级为 公司|单号（或 ?|单号）
            pkg.waybill = wb

    pkg.order_type = otype

    for f in (
        "source_app", "source_package", "source_account", "platform", "item_name", "order_no", "order_status",
        "order_source", "order_time", "cost", "delivery_method", "ship_time",
        "receiver_name", "receiver_phone", "receiver_address",
        "pickup_code",
        "device_id", "report_time",
        "card_brand", "card_face_value", "card_no", "card_pin", "card_validity",
    ):
        v = (getattr(body, f) or "").strip()
        if v:
            setattr(pkg, f, v)
    if body.amount_fen:
        pkg.amount_fen = int(body.amount_fen)
    if company_name:
        pkg.company_name = company_name
        # 用户明确填了公司：清掉可能过期的 code，后续 rekey 以公司名为准
        if pkg.company_code and svc.norm_company_key(pkg.company_code, "") != svc.norm_company_key("", company_name):
            pkg.company_code = ""
    if body.note.strip():
        pkg.note = body.note.strip()

    # 单号是占位/无效值（如 0000）时，客户端带来的快递公司名也是瞎猜的，一并清掉，
    # 否则会出现「无单号却显示顺丰速运」这种假信息
    if placeholder_wb and not is_card:
        pkg.company_name = ""
        pkg.company_code = ""
        pkg.delivery_method = pkg.delivery_method or "快递"

    if not is_card and not is_pending and pkg.waybill:
        # 去重键统一升级：有公司 -> 公司|单号；没公司 -> ?|单号（未发货占位、老记录都走这里）；撞键自动合并
        pkg = svc.rekey_waybill(
            db, pkg, pkg.company_code or "", company_name or pkg.company_name or svc.UNKNOWN_COMPANY
        )

    # 订单状态兜底：没查到轨迹时也能看出大致状态（已完成/已送达 → 已签收，派送中 → 待签收）
    os_raw = (pkg.order_status or "").strip()
    os_ = tracking.normalize_status(os_raw) if os_raw else ""
    if is_card:
        # 卡券状态跟随订单真实状态：待发货→待发货；已完成/已发放/有卡号卡密→已发放
        has_cred = bool((pkg.card_no or "").strip() or (pkg.card_pin or "").strip())
        pkg.status_text = tracking.card_status(os_raw, pkg.status_text or "", has_cred)
        pkg.state = 3
        if not pkg.delivery_method:
            pkg.delivery_method = "电子卡券"
    elif is_pending:
        # 没有有效单号 = 没有轨迹可佐证：不能凭「已完成/已送达」直接当已签收。
        # 按收货地址（驿站/快递柜）、发货时间、订单状态合理推断，重复上报可更新
        st_text, st_state = tracking.no_waybill_status(
            os_raw, pkg.receiver_address or "", pkg.ship_time or "", pkg.status_text or ""
        )
        pkg.status_text = st_text
        if st_state:
            pkg.state = st_state
    else:
        # 有单号但还没查过轨迹（query 失败/未查）时的兜底文案。
        # 关键：App 的「已完成/已送达」只代表它订单流程走完，不等于包裹已签收，
        # 不能因此把 state 强置成已签收（会被「全部」当已签收隐藏，也是误报）。
        if os_ and (not pkg.status_text or (pkg.status_text == "待发货" and os_ != "待发货")):
            if os_ == "已签收" and not any(k in os_raw for k in ("已签收", "签收人")):
                # 由「已完成」折算来的，降级为「已发货」（有单号即已发货，尚未确认签收）
                pkg.status_text = "已发货"
            else:
                pkg.status_text = os_[:32]
        # 只有订单状态本身就明确写「已签收」才置为已签收
        if any(k in os_raw for k in ("已签收", "签收人")):
            pkg.state = 3
    pkg.updated_at = now
    db.commit()

    if is_card:
        db.refresh(pkg)
        return ReportResult(ok=True, tracked=False, message="已上报（虚拟卡券，无需物流查询）", package=to_package_out(pkg))
    if is_pending:
        db.refresh(pkg)
        if (pkg.status_text or "") not in ("", "待发货"):
            msg = f"已上报（暂无有效物流单号，订单状态已更新为{pkg.status_text}；有真实单号后补报会自动合并到这条）"
        else:
            msg = "已上报（实物快递未发货，暂无单号；发货后补单号会自动合并到这条）"
        return ReportResult(ok=True, tracked=False, message=msg, package=to_package_out(pkg))

    # 尝试补全物流轨迹；失败不影响上报成功。sync 可能因合并重复记录返回另一条对象
    tail = (body.phone_tail or body.receiver_phone or "").strip()
    tail = tail[-4:] if len(tail) >= 4 else ""
    tracked = False
    message = "已上报，物流轨迹待查询"
    ttl_min = settings.track_ttl_min
    recent = (
        pkg.last_tracked_at is not None
        and (utcnow() - pkg.last_tracked_at).total_seconds() < ttl_min * 60
    )
    if not body.force_track and pkg.state in (3, 9) and pkg.latest_time:
        tracked = True
        message = "已上报（已签收/拒签，不再重复查询轨迹）"
    elif not body.force_track and recent and pkg.latest_time:
        # 节流：TTL 内重复上报同一单号，直接用已有轨迹，不再消耗上游额度
        tracked = True
        message = f"已上报（该单号 {ttl_min} 分钟内已查过轨迹，未重复消耗额度）"
    else:
        try:
            ok, synced, err = svc.sync_waybill(
                db, user.id, wb, tail, None, source="report", pkg=pkg
            )
            tracked = ok
            if synced is not None:
                pkg = synced
            if ok:
                message = "已上报并更新物流轨迹"
            else:
                message = f"已上报；物流查询未命中：{err or '暂无结果'}"
        except Exception as e:  # noqa: BLE001 - 查询异常不应让上报失败
            message = f"已上报；物流查询异常：{e}"

    db.refresh(pkg)
    return ReportResult(ok=True, tracked=tracked, message=message, package=to_package_out(pkg))


@router.post("/{pkg_id}/refresh", response_model=PackageOut)
def refresh_package(
    pkg_id: int,
    force: bool = Query(False, description="忽略节流/已签收，强制重新查询"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pkg = db.get(Package, pkg_id)
    if not pkg or pkg.user_id != user.id:
        raise HTTPException(status_code=404, detail="包裹不存在")
    if not pkg.waybill:
        if svc.is_card_key(pkg.dedupe_key) or pkg.order_type == "虚拟卡券":
            raise HTTPException(status_code=422, detail="虚拟卡券没有物流单号，无需刷新")
        raise HTTPException(status_code=422, detail="实物订单尚未发货（暂无物流单号），发货后补报单号即可")
    # 省额度：已签收/拒签不再查；TTL 内查过直接返回缓存（force=true 可强制刷新）
    if not force:
        if pkg.state in (3, 9) and pkg.latest_time:
            return to_package_out(pkg)
        if pkg.last_tracked_at is not None and (
            utcnow() - pkg.last_tracked_at
        ).total_seconds() < settings.track_ttl_min * 60:
            return to_package_out(pkg)
    tail = re.sub(r"\D", "", pkg.receiver_phone or "")[-4:]
    ok, new_pkg, err = svc.sync_waybill(
        db, user.id, pkg.waybill, tail, pkg.account_id, source=pkg.source, pkg=pkg
    )
    if not ok:
        raise HTTPException(status_code=502, detail=err or "查询失败，请稍后再试")
    return to_package_out(new_pkg)


@router.post("/import", response_model=ImportResult)
def import_text(body: ImportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    wbs = tracking.extract_waybills(body.text)[:50]
    if not wbs:
        return ImportResult(found=0, added=0, updated=0, invalid=0, invalid_waybills=[])

    # 网络查询并发跑在 4 线程内，数据库写回仍在当前请求线程顺序执行（SQLite 安全）
    def query(wb: str):
        try:
            ok, payload = tracking.resolve_waybill(wb, "")
            return wb, ok, payload
        except Exception as e:  # 单个单号失败不影响整批
            return wb, False, {"error": str(e)}

    results = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for wb, ok, payload in ex.map(query, wbs):
            results.append((wb, ok, payload))

    added = updated = 0
    invalid: list[str] = []
    for wb, ok, payload in results:
        if not ok:
            invalid.append(wb)
            continue
        code = payload.get("company_code") or tracking.guess_company(wb)
        name = payload.get("company_name") or tracking.COM_NAMES.get(code, code)
        pkg = svc.find_waybill_package(db, user.id, wb, code, name)
        now = utcnow()
        is_new = pkg is None
        if is_new:
            pkg = Package(
                user_id=user.id,
                dedupe_key=svc.unique_key(db, user.id, svc.waybill_dedupe_key(wb, code, name)),
                waybill=wb, source=body.source[:32], first_seen_at=now,
            )
            db.add(pkg)
        pkg.company_code = code
        pkg.company_name = name
        pkg.state = int(payload.get("state", 0))
        pkg.status_text = payload.get("status_text", "")
        pkg.latest_context = payload.get("latest_context", "")
        pkg.latest_time = payload.get("latest_time", "")
        pkg.pickup_code = payload.get("pickup_code", "")
        pkg.eta = payload.get("eta", "")
        pkg.updated_at = now
        db.flush()
        svc.add_events(db, user.id, wb, pkg.company_name, payload.get("events") or [])
        if is_new:
            added += 1
        else:
            updated += 1
    db.commit()
    return ImportResult(
        found=len(wbs), added=added, updated=updated,
        invalid=len(invalid), invalid_waybills=invalid[:10],
    )
