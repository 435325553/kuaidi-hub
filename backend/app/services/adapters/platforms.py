# -*- coding: utf-8 -*-
from .base import NotSupported, RawParcel, SourceAdapter


class ManualAdapter(SourceAdapter):
    platform = "manual"
    label = "手动 / 短信导入"
    maturity = "ready"
    login_hint = "把取件短信或聊天记录粘贴到首页「导入单号」，自动提取单号并补全物流。"
    note = "不依赖任何平台账号，覆盖所有快递公司（查轨迹走快递100）。"

    def sync(self, account) -> list[RawParcel]:
        raise NotSupported("手动导入不需要同步，请使用「导入单号」")


class _PlannedAdapter(SourceAdapter):
    maturity = "planned"
    needs_login = True

    def sync(self, account) -> list[RawParcel]:
        raise NotSupported(f"「{self.label}」自动同步尚未接入，请先使用「导入单号」")


class XiaomiAdapter(_PlannedAdapter):
    platform = "xiaomi"
    label = "小米智能助理·我的快递"
    login_hint = "小米账号扫码登录后，按收件手机号聚合多平台包裹（参考开源项目 ExpressAssistant）。"
    note = "调研结论里跨平台覆盖最广、最省事的入口，建议作为第一个接入的自动数据源。"


class TaobaoAdapter(_PlannedAdapter):
    platform = "taobao"
    label = "淘宝 / 菜鸟"
    login_hint = "手机号 + 短信验证码登录淘宝 H5（含多账号选择）。"
    note = "登录链路已有验证；订单列表依赖 mtop 签名，浏览器渲染兜底慢且易被风控。"


class CainiaoAdapter(_PlannedAdapter):
    platform = "cainiao"
    label = "菜鸟裹裹"
    login_hint = "淘宝账号授权后读取菜鸟驿站包裹与取件码。"
    note = "与淘宝共用登录态，无独立网页入口。"


class JdAdapter(_PlannedAdapter):
    platform = "jd"
    label = "京东"
    login_hint = "京东网页扫码登录后读取订单与物流。"
    note = "需逐单查询物流详情，同步耗时较长。"


class PddAdapter(_PlannedAdapter):
    platform = "pdd"
    label = "拼多多"
    login_hint = "拼多多扫码登录后读取驿站包裹。"
    note = "非官方接口，存在风控与登录互踢风险。"
