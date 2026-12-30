# -*- coding: utf-8 -*-
"""包裹落库：查询 + 多字段去重合并 + 轨迹历史累积。

去重规则（多字段联合）：
- 实物快递（已发货）：dedupe_key = `快递公司|单号`（公司未知时 `?|单号`），同单号不同公司视为不同包裹
- 实物快递（未发货）：dedupe_key = `PEND:来源App|订单编号`，发货后补单号会自动升级为 `公司|单号` 并合并
- 虚拟卡券 / 无单号订单：dedupe_key = `CARD:来源App|订单编号`
"""
import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..models import Package, TrackEvent, utcnow
from . import tracking

CARD_PREFIX = "CARD:"
PEND_PREFIX = "PEND:"
UNKNOWN_COMPANY = "?"

# 快递公司别名 -> 标准名（用户手填「圆通」和系统识别「圆通速递」要算同一家）
_COMPANY_ALIASES = {
    "圆通": "圆通速递", "中通": "中通快递", "申通": "申通快递", "韵达": "韵达快递",
    "顺丰": "顺丰速运", "顺丰速运": "顺丰速运", "sf": "顺丰速运",
    "极兔": "极兔速递", "极兔速递": "极兔速递", "j&t": "极兔速递",
    "京东": "京东物流", "京东快递": "京东物流", "京东物流": "京东物流",
    "邮政": "邮政快递包裹", "中国邮政": "邮政快递包裹", "邮政快递包裹": "邮政快递包裹",
    "ems": "EMS", "德邦": "德邦快递", "百世": "百世快递", "丹鸟": "丹鸟", "菜鸟": "菜鸟速递",
    "yuantong": "圆通速递", "zhongtong": "中通快递", "shentong": "申通快递", "yunda": "韵达快递",
    "shunfeng": "顺丰速运", "jtexpress": "极兔速递", "jd": "京东物流",
    "youzhengguonei": "邮政快递包裹", "debangwuliu": "德邦快递", "huitongkuaidi": "百世快递",
}

# 合并重复记录时，可补齐的文本字段（空值不覆盖已有值）
_MERGE_FIELDS = (
    "company_code", "company_name", "status_text", "latest_context", "latest_time",
    "pickup_code", "eta", "platform", "item_name", "order_no", "order_status", "order_source",
    "order_time", "cost", "delivery_method", "ship_time", "receiver_name", "receiver_phone",
    "receiver_address", "source_app", "source_package", "source_account", "order_type", "device_id", "report_time",
    "card_brand", "card_face_value", "card_no", "card_pin", "card_validity", "note",
)


def canonical_company(name: str) -> str:
    """快递公司名归一：去空格，常见简称/英文代码映射到标准名（圆通 -> 圆通速递）。"""
    n = re.sub(r"\s+", "", name or "")
    if not n:
        return ""
    low = n.lower()
    if low in tracking.COM_NAMES:
        return tracking.COM_NAMES[low]
    return _COMPANY_ALIASES.get(low, _COMPANY_ALIASES.get(n, n))


# 标准公司名 -> 快递100 公司代码（去重键统一用代码，如 圆通速递 -> yuantong）
_NAME_TO_CODE: dict[str, str] = {}
for _code, _name in tracking.COM_NAMES.items():
    _NAME_TO_CODE.setdefault(canonical_company(_name).upper(), _code)


def norm_company_key(company_code: str = "", company_name: str = "") -> str:
    """快递公司归一化标识：优先 company_code，其次公司名；统一成快递100 代码（未知公司保留大写名）。"""
    for raw in (company_code, company_name):
        name = canonical_company(raw or "")
        if not name:
            continue
        return _NAME_TO_CODE.get(name.upper(), name.upper())
    return ""


def waybill_dedupe_key(waybill: str, company_code: str = "", company_name: str = "") -> str:
    """实物快递去重键 = 快递公司|单号。"""
    wb = (waybill or "").strip().upper()
    ck = norm_company_key(company_code, company_name) or UNKNOWN_COMPANY
    return f"{ck}|{wb}"


def norm_app_key(source_app: str) -> str:
    """来源 App 归一（去空格小写），空值用 `_` 占位，保证去重键稳定。"""
    return re.sub(r"\s+", "", source_app or "").lower() or "_"


def card_dedupe_key(source_app: str, order_no: str) -> str:
    """虚拟卡券去重键 = CARD:来源App|订单编号（不同 App 的兑换单号可能重复）。"""
    return f"{CARD_PREFIX}{norm_app_key(source_app)}|{(order_no or '').strip()}"


def pending_dedupe_key(source_app: str, order_no: str) -> str:
    """实物未发货（无单号）去重键 = PEND:来源App|订单编号。"""
    return f"{PEND_PREFIX}{norm_app_key(source_app)}|{(order_no or '').strip()}"


def is_card_key(dedupe_key: str) -> bool:
    return (dedupe_key or "").startswith(CARD_PREFIX)


def is_pending_key(dedupe_key: str) -> bool:
    return (dedupe_key or "").startswith(PEND_PREFIX)


def key_company(dedupe_key: str) -> str:
    """取去重键里的公司标识；老格式（纯单号）或卡券返回空串。"""
    if not dedupe_key or is_card_key(dedupe_key) or "|" not in dedupe_key:
        return ""
    return dedupe_key.split("|", 1)[0]


def unique_key(db: Session, user_id: int, key: str) -> str:
    """去重键被占用时追加 #2/#3…，保证唯一约束不冲突。"""
    if not db.scalar(select(Package.id).where(Package.user_id == user_id, Package.dedupe_key == key)):
        return key
    i = 2
    while True:
        cand = f"{key}#{i}"
        if not db.scalar(select(Package.id).where(Package.user_id == user_id, Package.dedupe_key == cand)):
            return cand
        i += 1


def merge_fields(target: Package, src: Package) -> None:
    """把 src 的非空字段补进 target（target 已有值不覆盖）。"""
    for f in _MERGE_FIELDS:
        if not getattr(target, f, "") and getattr(src, f, ""):
            setattr(target, f, getattr(src, f))
    if not target.amount_fen and src.amount_fen:
        target.amount_fen = src.amount_fen
    if not target.state and src.state:
        target.state = src.state


def merge_package(db: Session, keep: Package, drop: Package) -> Package:
    """合并两条重复记录：保留较早入库的 keep，把 drop 信息补进去后删除 drop。"""
    if keep.id == drop.id:
        return keep
    merge_fields(keep, drop)
    keep.updated_at = utcnow()
    db.delete(drop)
    db.flush()
    return keep


def find_waybill_package(
    db: Session, user_id: int, waybill: str,
    company_code: str = "", company_name: str = "",
) -> Package | None:
    """按「单号 + 快递公司」查已有实物记录。

    - 公司已知：先精确匹配 公司|单号，再兜底匹配公司未知的记录（?|单号 / 老格式纯单号）
    - 公司未知：同单号只有唯一一条记录才合并；多条（同单号不同公司）返回 None，由调用方新建
    """
    wb = (waybill or "").strip().upper()
    ck = norm_company_key(company_code, company_name)
    if ck:
        pkg = db.scalar(select(Package).where(Package.user_id == user_id, Package.dedupe_key == f"{ck}|{wb}"))
        if pkg is not None:
            return pkg
        return db.scalar(
            select(Package).where(
                Package.user_id == user_id,
                Package.waybill == wb,
                or_(Package.dedupe_key == f"{UNKNOWN_COMPANY}|{wb}", Package.dedupe_key == wb),
            )
        )
    rows = db.scalars(
        select(Package).where(
            Package.user_id == user_id,
            Package.waybill == wb,
            Package.dedupe_key.not_like(f"{CARD_PREFIX}%"),
        )
    ).all()
    return rows[0] if len(rows) == 1 else None


def rekey_waybill(db: Session, pkg: Package, company_code: str = "", company_name: str = "") -> Package:
    """查到快递公司后把去重键规整为 公司|单号；与已有记录撞键时合并（保留较早那条）。"""
    if not pkg.waybill or is_card_key(pkg.dedupe_key):
        return pkg
    code = company_code or pkg.company_code
    name = company_name or pkg.company_name
    if not (code or name):
        return pkg
    new_key = waybill_dedupe_key(pkg.waybill, code, name)
    if pkg.dedupe_key == new_key:
        return pkg
    other = db.scalar(
        select(Package).where(
            Package.user_id == pkg.user_id,
            Package.dedupe_key == new_key,
            Package.id != pkg.id,
        )
    )
    if other is not None:
        keep, drop = (other, pkg) if other.id < pkg.id else (pkg, other)
        return merge_package(db, keep, drop)
    pkg.dedupe_key = new_key
    return pkg


def add_events(db: Session, user_id: int, waybill: str, company: str, events: list[dict]) -> int:
    """追加轨迹历史，已存在的跳过；返回新增条数。"""
    if not events:
        return 0
    rows = db.execute(
        select(TrackEvent.context, TrackEvent.ev_time).where(
            TrackEvent.user_id == user_id, TrackEvent.waybill == waybill
        )
    ).all()
    seen = {(r[0], r[1]) for r in rows}
    added = 0
    for e in events:
        ctx = (e.get("context") or "").strip()
        if not ctx:
            continue
        key = (ctx, e.get("time") or "")
        if key in seen:
            continue
        db.add(TrackEvent(user_id=user_id, waybill=waybill, company=company or "", context=ctx, ev_time=key[1]))
        seen.add(key)
        added += 1
    return added


def sync_waybill(
    db: Session,
    user_id: int,
    waybill: str,
    phone_tail: str = "",
    account_id: int | None = None,
    source: str = "manual",
    note: str = "",
    pkg: Package | None = None,
) -> tuple[bool, Package | None, str]:
    """查询一次并落库；返回 (是否成功, 包裹, 错误信息)。

    pkg 已存在（刷新/上报）时直接更新它；否则按「公司+单号」查找或新建。
    """
    wb = (waybill or "").strip().upper()
    ok, payload = tracking.resolve_waybill(
        wb, phone_tail, company_code=(pkg.company_code if pkg is not None else "")
    )
    if not ok:
        # 失败也记一次查询时间：节流窗口内不再反复打上游（省额度）
        if pkg is not None:
            pkg.last_tracked_at = utcnow()
            db.commit()
        return False, pkg, str(payload.get("error") or "查询不到该单号")

    # 公司归属：已上报/已入库的公司优先（用户填的或之前识别到的），查询结果只做兜底补齐
    if pkg is not None and (pkg.company_code or pkg.company_name):
        company_code = pkg.company_code or ""
        company_name = pkg.company_name or tracking.COM_NAMES.get(company_code, company_code)
    else:
        company_code = payload.get("company_code") or tracking.guess_company(wb)
        company_name = (
            payload.get("company_name") or tracking.COM_NAMES.get(company_code, company_code)
        )
    company_name = canonical_company(company_name) or company_name
    now = utcnow()
    if pkg is None:
        pkg = find_waybill_package(db, user_id, wb, company_code, company_name)
    if pkg is None:
        pkg = Package(
            user_id=user_id,
            waybill=wb,
            dedupe_key=unique_key(db, user_id, waybill_dedupe_key(wb, company_code, company_name)),
            account_id=account_id, source=source,
            first_seen_at=now, updated_at=now,
        )
        db.add(pkg)
        db.flush()
    elif account_id and pkg.account_id is None:
        pkg.account_id = account_id

    pkg.company_code = company_code
    pkg.company_name = company_name
    # 查到公司后把 ?|单号 规整成 公司|单号；撞键会合并并返回保留的那条
    pkg = rekey_waybill(db, pkg, company_code, company_name)

    pkg.state = int(payload.get("state", 0))
    pkg.status_text = payload.get("status_text") or tracking.STATE_TEXT.get(pkg.state, "")
    pkg.latest_context = payload.get("latest_context") or pkg.latest_context or ""
    pkg.latest_time = payload.get("latest_time") or pkg.latest_time or ""
    pkg.pickup_code = payload.get("pickup_code") or pkg.pickup_code or ""
    pkg.eta = payload.get("eta") or pkg.eta or ""
    if note:
        pkg.note = note
    pkg.last_tracked_at = now
    pkg.updated_at = now
    db.flush()

    add_events(db, user_id, wb, pkg.company_name, payload.get("events") or [])
    db.commit()
    db.refresh(pkg)
    return True, pkg, ""
