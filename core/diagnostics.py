"""运行时诊断信息采集。

只使用标准库，``psutil`` 存在时作为增强（AstrBot 本体依赖 psutil，
但插件不做硬依赖，缺失时自动降级）。
"""

from __future__ import annotations

import os
import platform
import socket
import threading
import time
from dataclasses import dataclass

_UNKNOWN = "未知"


@dataclass(slots=True)
class RuntimeInfo:
    """一次诊断采集的结果。"""

    plugin_uptime: float
    """插件实例运行秒数。"""
    process_uptime: float | None = None
    """Bot 进程运行秒数，无法获取时为 None。"""
    memory_mb: float | None = None
    """进程常驻内存（MB）。"""
    threads: int | None = None
    """当前线程数。"""
    python_version: str = _UNKNOWN
    astrbot_version: str = _UNKNOWN
    os_name: str = _UNKNOWN
    hostname: str = _UNKNOWN


def collect_runtime_info(plugin_started_at: float) -> RuntimeInfo:
    """采集当前运行时信息，任何单项失败都不影响其它字段。"""
    info = RuntimeInfo(plugin_uptime=max(0.0, time.monotonic() - plugin_started_at))
    info.python_version = platform.python_version()
    info.astrbot_version = _astrbot_version()
    info.os_name = _os_name()
    info.hostname = _hostname()
    info.threads = threading.active_count()

    process = _psutil_process()
    if process is not None:
        info.process_uptime = _process_uptime(process)
        info.memory_mb = _psutil_memory(process)
        info.threads = _psutil_threads(process) or info.threads

    if info.memory_mb is None:
        info.memory_mb = _proc_memory()
    return info


def format_uptime(seconds: float | None) -> str:
    """把秒数格式化为「x 天 x 小时 x 分 x 秒」的紧凑中文。"""
    if seconds is None:
        return _UNKNOWN
    if seconds < 1:
        return "不足 1 秒"
    total = int(max(0.0, seconds))
    days, remainder = divmod(total, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes, secs = divmod(remainder, 60)
    if days:
        return f"{days} 天 {hours} 小时 {minutes} 分 {secs} 秒"
    if hours:
        return f"{hours} 小时 {minutes} 分 {secs} 秒"
    if minutes:
        return f"{minutes} 分 {secs} 秒"
    return f"{secs} 秒"


def format_memory(megabytes: float | None) -> str:
    """格式化内存占用。"""
    if megabytes is None:
        return _UNKNOWN
    if megabytes >= 1024:
        return f"{megabytes / 1024:.2f} GB"
    return f"{megabytes:.1f} MB"


def format_latency(milliseconds: float | None) -> str:
    """格式化消息延迟，异常值统一显示为未知。"""
    if milliseconds is None:
        return _UNKNOWN
    if milliseconds < 0 or milliseconds > 60_000:
        return _UNKNOWN
    if milliseconds < 1000:
        return f"{milliseconds:.0f} ms"
    return f"{milliseconds / 1000:.2f} s"


def message_latency_ms(event: object) -> float | None:
    """根据消息时间戳估算端到端延迟（毫秒）。"""
    message_obj = getattr(event, "message_obj", None)
    timestamp = getattr(message_obj, "timestamp", None)
    if not isinstance(timestamp, (int, float)) or timestamp <= 0:
        return None
    return (time.time() - float(timestamp)) * 1000


def _astrbot_version() -> str:
    try:
        import astrbot

        version = getattr(astrbot, "__version__", None)
        return str(version) if version else _UNKNOWN
    except Exception:  # pragma: no cover - 极端环境下 astrbot 不可导入
        return _UNKNOWN


def _os_name() -> str:
    try:
        return (
            f"{platform.system()} {platform.release()} ({platform.machine()})".strip()
        )
    except Exception:  # pragma: no cover - platform 极少失败
        return _UNKNOWN


def _hostname() -> str:
    try:
        return socket.gethostname() or _UNKNOWN
    except Exception:  # pragma: no cover - 无主机名权限时
        return _UNKNOWN


def _psutil_process() -> object | None:
    try:
        import psutil
    except Exception:
        return None
    try:
        return psutil.Process()
    except Exception:
        return None


def _process_uptime(process: object) -> float | None:
    try:
        return max(0.0, time.time() - float(process.create_time()))
    except Exception:
        return None


def _psutil_memory(process: object) -> float | None:
    try:
        return float(process.memory_info().rss) / (1024 * 1024)
    except Exception:
        return None


def _psutil_threads(process: object) -> int | None:
    try:
        return int(process.num_threads())
    except Exception:
        return None


def _proc_memory() -> float | None:
    """无 psutil 时从 /proc 读取 RSS（仅 Linux）。"""
    status_path = "/proc/self/status"
    if not os.path.exists(status_path):
        return None
    try:
        with open(status_path, encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("VmRSS:"):
                    kilobytes = float(line.split()[1])
                    return kilobytes / 1024
    except Exception:
        return None
    return None
