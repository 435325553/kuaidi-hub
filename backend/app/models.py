# -*- coding: utf-8 -*-
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    """统一存 UTC 无时区时间，展示时由前端按本地时区渲染。"""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(64), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    accounts = relationship("PlatformAccount", back_populates="user", cascade="all, delete-orphan")


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    user_agent: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PlatformAccount(Base):
    """用户绑定的取件来源账号（淘宝/京东/拼多多/菜鸟/小米…），一个用户可绑多个。"""

    __tablename__ = "platform_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    platform: Mapped[str] = mapped_column(String(32))
    alias: Mapped[str] = mapped_column(String(64), default="")
    phone: Mapped[str] = mapped_column(String(32), default="")
    status: Mapped[str] = mapped_column(String(16), default="new")  # new / online / offline / error
    message: Mapped[str] = mapped_column(Text, default="")
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    user = relationship("User", back_populates="accounts")


class Package(Base):
    """包裹/订单主表：同一用户按 dedupe_key 唯一（实物=运单号，虚拟卡券=CARD:订单号）。"""

    __tablename__ = "packages"
    __table_args__ = (UniqueConstraint("user_id", "dedupe_key", name="uq_pkg_user_dedupe"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("platform_accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    dedupe_key: Mapped[str] = mapped_column(String(96), default="")  # 去重键
    waybill: Mapped[str] = mapped_column(String(40), default="")
    company_code: Mapped[str] = mapped_column(String(32), default="")
    company_name: Mapped[str] = mapped_column(String(64), default="")
    state: Mapped[int] = mapped_column(Integer, default=0)
    status_text: Mapped[str] = mapped_column(String(32), default="")
    latest_context: Mapped[str] = mapped_column(Text, default="")
    latest_time: Mapped[str] = mapped_column(String(32), default="")
    pickup_code: Mapped[str] = mapped_column(String(32), default="")
    eta: Mapped[str] = mapped_column(String(64), default="")
    source: Mapped[str] = mapped_column(String(32), default="manual")  # manual / sms / taobao / report
    note: Mapped[str] = mapped_column(String(255), default="")
    raw: Mapped[str] = mapped_column(Text, default="")  # 来源原始摘要（可选）

    # ---- 上报的订单信息（来自兑换页/订单详情页）----
    platform: Mapped[str] = mapped_column(String(32), default="")        # 平台：积分商城/淘宝/京东…
    item_name: Mapped[str] = mapped_column(String(128), default="")      # 商品名称
    order_no: Mapped[str] = mapped_column(String(64), default="")        # 订单编号
    order_status: Mapped[str] = mapped_column(String(32), default="")    # 订单状态：已发货/已签收…
    order_source: Mapped[str] = mapped_column(String(32), default="")    # 来源：兑换订单/自购…
    order_time: Mapped[str] = mapped_column(String(32), default="")      # 下单时间
    cost: Mapped[str] = mapped_column(String(64), default="")            # 消耗/金额，如 "80000积分"
    delivery_method: Mapped[str] = mapped_column(String(32), default="") # 配送方式：快递/自提…
    ship_time: Mapped[str] = mapped_column(String(32), default="")       # 发货时间
    receiver_name: Mapped[str] = mapped_column(String(64), default="")   # 收货人
    receiver_phone: Mapped[str] = mapped_column(String(32), default="")  # 收货电话
    receiver_address: Mapped[str] = mapped_column(String(255), default="")  # 收货地址

    # ---- 上报来源与订单类型（柴米助手等客户端上报）----
    source_app: Mapped[str] = mapped_column(String(64), default="")       # 来源 App 名称：柴米油盐百科…
    source_package: Mapped[str] = mapped_column(String(128), default="")  # 来源 App 包名
    source_account: Mapped[str] = mapped_column(String(128), default="")  # 来源 App 账号（手机号/昵称/用户名）
    order_type: Mapped[str] = mapped_column(String(16), default="")       # 实物快递 / 虚拟卡券
    device_id: Mapped[str] = mapped_column(String(64), default="")        # 上报设备标识
    report_time: Mapped[str] = mapped_column(String(32), default="")      # 客户端上报时间
    amount_fen: Mapped[int] = mapped_column(Integer, default=0)           # 金额（分）

    # ---- 虚拟卡券（京东E卡/天猫E卡等，无快递单号）----
    card_brand: Mapped[str] = mapped_column(String(64), default="")       # 卡券品牌：京东E卡
    card_face_value: Mapped[str] = mapped_column(String(32), default="")  # 面值：100元
    card_no: Mapped[str] = mapped_column(String(128), default="")         # 卡号
    card_pin: Mapped[str] = mapped_column(String(128), default="")        # 卡密
    card_validity: Mapped[str] = mapped_column(String(32), default="")    # 有效期

    # 最近一次调上游查轨迹的时间（节流省额度：TTL 内重复上报/刷新不再查询）
    last_tracked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class TrackEvent(Base):
    """轨迹历史，同一运单同一轨迹只留一条，永久累积。"""

    __tablename__ = "track_events"
    __table_args__ = (
        UniqueConstraint("user_id", "waybill", "context", "ev_time", name="uq_ev_user_wb"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    waybill: Mapped[str] = mapped_column(String(40), index=True)
    company: Mapped[str] = mapped_column(String(64), default="")
    context: Mapped[str] = mapped_column(Text)
    ev_time: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ApiKey(Base):
    """上报用 API Key：网页生成，明文只返回一次，库里只存 sha256 摘要。"""

    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(64), default="")
    key_prefix: Mapped[str] = mapped_column(String(24), default="")   # 展示用前缀，如 kd_a1b2c3d4
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AppSetting(Base):
    """运行时配置（key/value），目前用于保存网页修改后的访问密码哈希。"""

    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")
