# -*- coding: utf-8 -*-
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_serializer


class UtcModel(BaseModel):
    """库里存的是 UTC 无时区时间；出参统一补 Z，前端才能正确按本地时区渲染。"""

    @field_serializer("*", when_used="json", check_fields=False)
    def _serialize_utc(self, value):
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        return value


# ---------------- 认证 ----------------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    username: str = Field(default="", max_length=64)


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshIn(BaseModel):
    refresh_token: str = Field(min_length=10)


class LogoutIn(BaseModel):
    refresh_token: str | None = None


class PasswordChangeIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


class UserOut(UtcModel):
    id: int
    email: str
    username: str
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class PasswordLoginIn(BaseModel):
    """单密码登录：只输访问密码，不要邮箱。"""

    password: str = Field(min_length=1, max_length=128)


class PasswordLoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


# ---------------- 账号 / 数据源 ----------------
class AccountIn(BaseModel):
    platform: str = Field(min_length=2, max_length=32)
    alias: str = Field(default="", max_length=64)
    phone: str = Field(default="", max_length=32)


class AccountOut(UtcModel):
    id: int
    platform: str
    alias: str
    phone: str
    status: str
    message: str
    last_sync_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


# ---------------- 包裹 ----------------
class ImportIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    source: str = Field(default="sms", max_length=32)


class TrackIn(BaseModel):
    waybill: str = Field(min_length=6, max_length=40)
    phone_tail: str = Field(default="", max_length=8)
    account_id: int | None = None


class PackagePatchIn(BaseModel):
    note: str = Field(default="", max_length=255)


class ReportIn(BaseModel):
    """上报一条订单/兑换信息（实物快递或虚拟卡券）。字段对齐柴米助手等客户端。"""

    waybill: str = Field(default="", max_length=40)  # 实物必填；虚拟卡券留空
    source_app: str = Field(default="", max_length=64)      # 来源 App 名称：柴米油盐百科
    source_package: str = Field(default="", max_length=128)  # 来源 App 包名
    source_account: str = Field(default="", max_length=128)  # 来源 App 账号（手机号/昵称/用户名）
    order_type: str = Field(default="", max_length=16)       # 实物快递 / 虚拟卡券（留空按有无单号推断）
    platform: str = Field(default="", max_length=32)
    item_name: str = Field(default="", max_length=128)
    order_no: str = Field(default="", max_length=64)
    order_status: str = Field(default="", max_length=32)
    order_source: str = Field(default="", max_length=32)
    order_time: str = Field(default="", max_length=32)
    cost: str = Field(default="", max_length=64)
    delivery_method: str = Field(default="", max_length=32)
    ship_time: str = Field(default="", max_length=32)
    receiver_name: str = Field(default="", max_length=64)
    receiver_phone: str = Field(default="", max_length=32)
    receiver_address: str = Field(default="", max_length=255)
    company_name: str = Field(default="", max_length=64)
    pickup_code: str = Field(default="", max_length=32)  # 提货号/取件码（门店自提订单）
    note: str = Field(default="", max_length=255)
    phone_tail: str = Field(default="", max_length=8)
    device_id: str = Field(default="", max_length=64)
    report_time: str = Field(default="", max_length=32)
    amount_fen: int = Field(default=0, ge=0)
    # 虚拟卡券
    card_brand: str = Field(default="", max_length=64)
    card_face_value: str = Field(default="", max_length=32)
    card_no: str = Field(default="", max_length=128)
    card_pin: str = Field(default="", max_length=128)
    card_validity: str = Field(default="", max_length=32)
    force_track: bool = False  # true = 忽略节流，强制重新查物流（默认走缓存省额度）


class EventOut(UtcModel):
    context: str
    ev_time: str
    created_at: datetime | None = None


class PackageOut(UtcModel):
    id: int
    waybill: str
    company_code: str
    company_name: str
    state: int
    status_text: str
    group: Literal["moving", "pickup", "done"]
    latest_context: str
    latest_time: str
    pickup_code: str
    eta: str
    source: str
    note: str
    account_id: int | None
    platform: str = ""
    item_name: str = ""
    order_no: str = ""
    order_status: str = ""
    order_source: str = ""
    order_time: str = ""
    cost: str = ""
    delivery_method: str = ""
    ship_time: str = ""
    receiver_name: str = ""
    receiver_phone: str = ""
    receiver_address: str = ""
    source_app: str = ""
    source_package: str = ""
    source_account: str = ""
    order_type: str = ""
    device_id: str = ""
    report_time: str = ""
    amount_fen: int = 0
    card_brand: str = ""
    card_face_value: str = ""
    card_no: str = ""
    card_pin: str = ""
    card_validity: str = ""
    first_seen_at: datetime
    updated_at: datetime
    last_tracked_at: datetime | None = None


class PackageListOut(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[PackageOut]


class ImportResult(BaseModel):
    ok: bool = True
    found: int
    added: int
    updated: int
    invalid: int
    invalid_waybills: list[str] = []


class ReportResult(BaseModel):
    ok: bool = True
    tracked: bool = False
    message: str = ""
    package: PackageOut


# ---------------- 访问密码修改 / 上报 Key ----------------
class ChangeAccessPasswordIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=6, max_length=128)


class ApiKeyCreateIn(BaseModel):
    name: str = Field(default="", max_length=64)


class ApiKeyOut(UtcModel):
    id: int
    name: str
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None = None

    model_config = {"from_attributes": True}


class ApiKeyCreateOut(ApiKeyOut):
    key: str  # 明文只在创建时返回这一次


# ---------------- 查询设置（物流查询源） ----------------
class TrackingSettingsIn(BaseModel):
    user_key: str | None = Field(default=None, max_length=128)  # 快递100 个人版 Key；"" 表示清除
    open_key: str | None = Field(default=None, max_length=128)  # 快递100 开放平台 Key；"" 表示清除


class TrackTestIn(BaseModel):
    waybill: str = Field(min_length=4, max_length=40)
    phone_tail: str = Field(default="", max_length=8)
