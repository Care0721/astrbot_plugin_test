"""在线测试插件的内部实现模块。

该包只包含纯 Python 逻辑（配置解析、模板渲染、运行诊断、统计存储），
不直接依赖 AstrBot 的运行时对象，便于单元测试与复用。
"""

from .config import PluginSettings
from .diagnostics import RuntimeInfo, collect_runtime_info, format_uptime
from .stats import StatsSnapshot, StatsStore
from .templates import render_template

__all__ = [
    "PluginSettings",
    "RuntimeInfo",
    "StatsSnapshot",
    "StatsStore",
    "collect_runtime_info",
    "format_uptime",
    "render_template",
]
