"""插件配置解析。

AstrBot 的插件配置来自 WebUI，用户可能填出任何类型（字符串、数字、空值），
因此这里做统一的类型收敛与边界裁剪，保证运行时配置永远处于可用状态。
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

DEFAULT_REPLY_TEMPLATE = (
    "Bot 在线状态确认\n"
    "当前时间：{time}\n"
    "运行时长：{uptime}\n"
    "消息延迟：{latency}\n"
    "Bot 运行正常，未检测到掉线。\n"
    "发送 /测试状态 可查看详细诊断。"
)

DEFAULT_DETAIL_TEMPLATE = (
    "Bot 运行诊断\n"
    "──────────────\n"
    "版本信息\n"
    "  插件版本：{version}\n"
    "  AstrBot：{astrbot}\n"
    "  Python：{python}\n"
    "运行状态\n"
    "  插件运行时长：{uptime}\n"
    "  进程运行时长：{process_uptime}\n"
    "  消息延迟：{latency}\n"
    "  内存占用：{memory}\n"
    "  线程数：{threads}\n"
    "运行环境\n"
    "  消息平台：{platform}\n"
    "  适配器 ID：{platform_id}\n"
    "  会话类型：{chat_type}\n"
    "  操作系统：{os}\n"
    "  主机名：{host}\n"
    "使用统计\n"
    "  累计测试：{total} 次\n"
    "  今日测试：{today} 次\n"
    "  独立用户：{users}\n"
    "  最近一次：{last}"
)

DEFAULT_STATS_TEMPLATE = (
    "测试统计\n"
    "──────────────\n"
    "累计测试：{total} 次\n"
    "今日测试：{today} 次\n"
    "独立用户：{users}\n"
    "最近一次：{last}\n"
    "高频用户\n"
    "{top}"
)

DEFAULT_TIME_FORMAT = "%Y-%m-%d %H:%M:%S"

_MAX_TEMPLATE_LENGTH = 4000
_MAX_COOLDOWN_SECONDS = 3600.0
_MAX_TRACKED_USERS_LIMIT = 10000


def _as_text(value: Any, default: str) -> str:
    """把配置值收敛为非空字符串。"""
    if isinstance(value, str) and value.strip():
        return value[:_MAX_TEMPLATE_LENGTH]
    return default


def _as_bool(value: Any, default: bool) -> bool:
    """把配置值收敛为布尔值，兼容 "true"/"1" 之类的字符串写法。"""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on", "是", "开"}:
            return True
        if normalized in {"false", "0", "no", "off", "否", "关"}:
            return False
    return default


def _as_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    """把配置值收敛为区间内的浮点数。"""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return min(max(number, minimum), maximum)


def _as_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    """把配置值收敛为区间内的整数。"""
    return int(_as_float(value, float(default), float(minimum), float(maximum)))


def _as_id_set(value: Any) -> tuple[str, ...]:
    """把管理员 ID 配置解析为去重元组。

    支持逗号、中文逗号、分号、空白分隔；QQ 官方机器人场景常需要手动
    填写管理员 ID，因此这里尽量宽松。
    """
    if isinstance(value, (list, tuple, set)):
        raw_items = [str(item) for item in value]
    elif isinstance(value, str):
        normalized = value
        for separator in ("，", "；", ";", ",", "|", "\n", "\r", "\t", " "):
            normalized = normalized.replace(separator, " ")
        raw_items = normalized.split(" ")
    else:
        return ()

    seen: dict[str, None] = {}
    for item in raw_items:
        cleaned = item.strip()
        if cleaned:
            seen.setdefault(cleaned[:64], None)
    return tuple(seen)


@dataclass(slots=True)
class PluginSettings:
    """插件运行期配置快照。"""

    reply_template: str = DEFAULT_REPLY_TEMPLATE
    detail_template: str = DEFAULT_DETAIL_TEMPLATE
    stats_template: str = DEFAULT_STATS_TEMPLATE
    cooldown_seconds: float = 3.0
    show_latency: bool = True
    show_uptime: bool = True
    admin_only_detail: bool = False
    max_tracked_users: int = 200
    time_format: str = DEFAULT_TIME_FORMAT
    admin_user_ids: tuple[str, ...] = ()

    @classmethod
    def from_config(cls, config: Mapping[str, Any] | None) -> PluginSettings:
        """从 AstrBotConfig（dict 子类）构建配置快照，缺省值全部兜底。"""
        source: Mapping[str, Any] = config if isinstance(config, Mapping) else {}
        time_format = _as_text(source.get("time_format"), DEFAULT_TIME_FORMAT)
        if not _is_valid_time_format(time_format):
            time_format = DEFAULT_TIME_FORMAT
        return cls(
            reply_template=_as_text(
                source.get("reply_template"), DEFAULT_REPLY_TEMPLATE
            ),
            detail_template=_as_text(
                source.get("detail_template"), DEFAULT_DETAIL_TEMPLATE
            ),
            stats_template=_as_text(
                source.get("stats_template"), DEFAULT_STATS_TEMPLATE
            ),
            cooldown_seconds=_as_float(
                source.get("cooldown_seconds"), 3.0, 0.0, _MAX_COOLDOWN_SECONDS
            ),
            show_latency=_as_bool(source.get("show_latency"), True),
            show_uptime=_as_bool(source.get("show_uptime"), True),
            admin_only_detail=_as_bool(source.get("admin_only_detail"), False),
            max_tracked_users=_as_int(
                source.get("max_tracked_users"), 200, 10, _MAX_TRACKED_USERS_LIMIT
            ),
            time_format=time_format,
            admin_user_ids=_as_id_set(source.get("admin_user_ids")),
        )

    @property
    def dropped_placeholders(self) -> set[str]:
        """返回因开关关闭而需要整行隐藏的占位符。"""
        dropped: set[str] = set()
        if not self.show_latency:
            dropped.add("latency")
        if not self.show_uptime:
            dropped.update({"uptime", "process_uptime"})
        return dropped


def _is_valid_time_format(time_format: str) -> bool:
    """校验 strftime 格式串，非法时回退默认值。"""
    try:
        rendered = time.strftime(time_format, time.localtime())
    except (ValueError, OverflowError):
        return False
    return bool(rendered.strip())
