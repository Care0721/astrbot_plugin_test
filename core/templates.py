"""模板渲染工具。

设计目标：
1. 绝不因为用户写错模板而抛异常（旧版本使用 ``str.format``，一个未知占位符就会失败）。
2. 支持按开关隐藏整行，例如关闭延迟显示时 ``消息延迟：{latency}`` 整行消失。
3. 未知占位符原样保留，方便用户在聊天里直接看出拼写错误。
"""

from __future__ import annotations

import re
import time
from collections.abc import Iterable, Mapping

_PLACEHOLDER_PATTERN = re.compile(r"\{([a-zA-Z_][a-zA-Z0-9_]*)\}")
_MAX_BLANK_LINES = 1


def render_template(
    template: str,
    values: Mapping[str, object],
    drop: Iterable[str] = (),
) -> str:
    """渲染模板。

    Args:
        template: 含 ``{placeholder}`` 的模板文本。
        values: 占位符到文本的映射。
        drop: 需要整行隐藏的占位符名称集合。

    Returns:
        渲染后的文本；行尾空白被清理，首尾空行被裁剪。
    """
    if not isinstance(template, str):
        return ""
    dropped = {name for name in drop if isinstance(name, str)}
    rendered_lines: list[str] = []
    blank_run = 0

    for line in template.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if dropped and _line_uses_any(line, dropped):
            continue
        replaced = _PLACEHOLDER_PATTERN.sub(
            lambda match: _stringify(values.get(match.group(1)), match.group(0)),
            line,
        ).rstrip()
        if replaced:
            blank_run = 0
            rendered_lines.append(replaced)
            continue
        blank_run += 1
        if blank_run <= _MAX_BLANK_LINES:
            rendered_lines.append("")

    while rendered_lines and not rendered_lines[0]:
        rendered_lines.pop(0)
    while rendered_lines and not rendered_lines[-1]:
        rendered_lines.pop()
    return "\n".join(rendered_lines)


def safe_strftime(time_format: str, timestamp: float | None = None) -> str:
    """按格式串格式化本地时间，异常时退化为默认格式。"""
    moment = time.localtime(timestamp)
    try:
        return time.strftime(time_format, moment)
    except (ValueError, OverflowError):
        return time.strftime("%Y-%m-%d %H:%M:%S", moment)


def _line_uses_any(line: str, names: set[str]) -> bool:
    """判断一行是否引用了给定的占位符。"""
    return any(match.group(1) in names for match in _PLACEHOLDER_PATTERN.finditer(line))


def _stringify(value: object, fallback: str) -> str:
    """把占位符取值转换为文本，``None`` 视为未知并保留原样。"""
    if value is None:
        return fallback
    if isinstance(value, str):
        return value
    return str(value)
