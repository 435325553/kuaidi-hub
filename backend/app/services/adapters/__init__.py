# -*- coding: utf-8 -*-
"""数据源注册表。

现状（诚实标注）：
- manual  —— 可用：粘贴短信/文本/单号批量导入，查轨迹走快递100（覆盖国内主流快递公司）
- taobao / cainiao / jd / pdd / xiaomi —— 自动同步尚未接入，仅预留同一套适配器接口。
  调研结论：这些平台都没有「按手机号查全部快递」的公开 API，只能靠登录态 + 私有接口
  （mtop / 页面解析），稳定性差；推荐优先级：小米智能助理「我的快递」（跨平台按手机号聚合）
  > 菜鸟/淘宝 > 京东/拼多多/丰巢。
"""
from .base import SourceAdapter
from .platforms import (
    CainiaoAdapter,
    JdAdapter,
    ManualAdapter,
    PddAdapter,
    TaobaoAdapter,
    XiaomiAdapter,
)

_ADAPTERS: dict[str, SourceAdapter] = {
    a.platform: a
    for a in (
        ManualAdapter(),
        XiaomiAdapter(),
        TaobaoAdapter(),
        CainiaoAdapter(),
        JdAdapter(),
        PddAdapter(),
    )
}


def get_adapter(platform: str) -> SourceAdapter | None:
    return _ADAPTERS.get(platform)


def catalog() -> list[dict]:
    return [a.describe() for a in _ADAPTERS.values()]
