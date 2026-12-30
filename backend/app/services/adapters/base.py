# -*- coding: utf-8 -*-
"""数据源适配器契约：所有平台（淘宝/京东/拼多多/菜鸟/小米…）都实现同一接口。"""
from dataclasses import dataclass


class AdapterError(Exception):
    """适配器通用错误，message 可直接展示给用户。"""


class NotSupported(AdapterError):
    """该来源暂未接入自动同步。"""


class AuthRequired(AdapterError):
    """需要用户重新登录 / 授权。"""


@dataclass
class RawParcel:
    waybill: str
    company_code: str = ""
    company_name: str = ""
    note: str = ""


class SourceAdapter:
    platform: str = ""
    label: str = ""
    maturity: str = "planned"  # ready | experimental | planned
    needs_login: bool = False
    login_hint: str = ""
    note: str = ""

    def describe(self) -> dict:
        return {
            "platform": self.platform,
            "label": self.label,
            "maturity": self.maturity,
            "needs_login": self.needs_login,
            "login_hint": self.login_hint,
            "note": self.note,
            "can_sync": self.maturity == "ready" and self.platform != "manual",
        }

    def sync(self, account) -> list[RawParcel]:  # pragma: no cover - 接口定义
        raise NotSupported(f"「{self.label}」暂未接入自动同步")
